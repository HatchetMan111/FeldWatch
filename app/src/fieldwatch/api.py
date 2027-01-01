from __future__ import annotations

import base64
import json
import shutil
import threading
from datetime import date, timedelta
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .anomalies import ANOMALY_TEXT, detect_anomalies
from .config import Settings, load_settings
from .db import (
    VALID_LAND_USE,
    add_cut,
    connect,
    count_observations,
    create_field,
    delete_cut,
    delete_field,
    get_cut,
    get_demand,
    get_field,
    get_grassland,
    get_observations,
    init_db,
    list_cuts,
    list_fields,
    overview_fields,
    update_cut,
    update_field,
)
from .geo import area_m2, validate_polygon

REPO_ROOT = Path(__file__).resolve().parents[3]
APP_ROOT = Path(__file__).resolve().parents[2]


def _find_states_path() -> Path:
    # Im Repo liegt data/ neben app/, im installierten LXC unter /opt/fieldwatch/data.
    for candidate in (REPO_ROOT / "data" / "states.json", APP_ROOT / "data" / "states.json"):
        if candidate.exists():
            return candidate
    return REPO_ROOT / "data" / "states.json"


STATES_PATH = _find_states_path()
WEB_DIST = APP_ROOT / "web" / "dist"


class FieldIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    geometry: dict
    land_use: str = "acker"


class FieldPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    land_use: str | None = None


class CutIn(BaseModel):
    date: str


class CutPatch(BaseModel):
    date: str | None = None
    confirmed: bool | None = None


def _error(status: int, code: str, message: str, detail: str = "") -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "detail": detail}},
    )


def _load_states() -> list[dict]:
    if not STATES_PATH.exists():
        return []
    return json.loads(STATES_PATH.read_text(encoding="utf-8"))["states"]


def _frame_payload(rows: list[dict]) -> dict:
    frames = []
    for row in rows:
        frame = row.get("frame")
        if not frame:
            continue
        width = row.get("frame_width") or 256
        height = row.get("frame_height") or 256
        frames.append(
            {
                "date": row["date"],
                "width": int(width),
                "height": int(height),
                "data": base64.b64encode(frame).decode("ascii"),
            }
        )
    return {"frames": frames}


def create_app(settings: Settings | None = None, *, conn=None, deps: dict | None = None) -> FastAPI:
    settings = settings or load_settings()
    deps = deps or {}
    own_conn = conn is None
    conn = conn or connect(settings.db_path)
    init_db(conn)

    api = FastAPI(
        title="FieldWatch",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    api.state.settings = settings
    api.state.conn = conn
    api.state.deps = deps
    jobs: dict[int, dict] = {}
    jobs_lock = threading.Lock()
    api.state.jobs = jobs

    @api.exception_handler(ValueError)
    async def _value_error(_request, exc: ValueError):
        return _error(422, "invalid_input", str(exc))

    @api.exception_handler(RequestValidationError)
    async def _validation_error(_request, exc: RequestValidationError):
        errors = exc.errors()
        first = errors[0] if errors else {}
        loc = ".".join(str(part) for part in first.get("loc", [])[1:])
        return _error(422, "validation_error", str(first.get("msg", "Ungültige Eingabe")), loc)

    @api.get("/healthz")
    def healthz():
        try:
            target = settings.data_dir
            if not target.exists():
                target = target.parent
            free = shutil.disk_usage(target).free
            disk_ok = free > 200 * 1024 * 1024
        except OSError:
            disk_ok = False
        try:
            conn.execute("SELECT 1")
            db_ok = True
        except Exception:
            db_ok = False
        return {
            "status": "ok" if disk_ok and db_ok else "degraded",
            "version": __version__,
            "state": settings.state,
            "disk_ok": disk_ok,
            "db_ok": db_ok,
        }

    @api.get("/api/states")
    def states():
        return {"states": _load_states()}

    @api.get("/api/resolve")
    def resolve(
        lat: float = Query(..., ge=-90, le=90),
        lon: float = Query(..., ge=-180, le=180),
    ):
        parcels = deps.get("parcels")
        if parcels is None:
            return {"found": False}
        hit = parcels.resolve(lon, lat, settings.state)
        if hit is None:
            return {"found": False}
        return {
            "found": True,
            "geometry": hit.geometry,
            "name": hit.name,
            "area_m2": hit.area_m2,
        }

    @api.get("/api/geocode")
    def geocode(q: str = Query(..., min_length=2)):
        resolver = deps.get("geocode")
        if resolver is None:
            from .geocode import search as geocode_search

            resolver = geocode_search
        hit = resolver(q)
        if hit is None:
            return {"found": False}
        return {"found": True, "label": hit.label, "lon": hit.lon, "lat": hit.lat}

    @api.post("/api/fields", status_code=201)
    def add_field(payload: FieldIn):
        if payload.land_use not in VALID_LAND_USE:
            raise ValueError("Nutzung muss 'acker' oder 'gruenland' sein")
        validate_polygon(payload.geometry)
        field_id = create_field(
            conn,
            payload.name,
            payload.geometry,
            area_m2(payload.geometry),
            settings.state,
            payload.land_use,
        )
        return {"id": field_id}

    @api.get("/api/fields")
    def fields():
        return {"fields": list_fields(conn)}

    @api.get("/api/overview")
    def overview():
        return {"fields": overview_fields(conn)}

    @api.get("/api/fields/{field_id}")
    def field_detail(field_id: int):
        row = get_field(conn, field_id)
        if row is None:
            return _error(404, "not_found", "Feld existiert nicht")
        return row

    @api.patch("/api/fields/{field_id}")
    def patch_field(field_id: int, payload: FieldPatch):
        if payload.name is None and payload.land_use is None:
            raise ValueError("Keine Änderung übergeben")
        if payload.land_use is not None and payload.land_use not in VALID_LAND_USE:
            raise ValueError("Nutzung muss 'acker' oder 'gruenland' sein")
        if not update_field(conn, field_id, name=payload.name, land_use=payload.land_use):
            return _error(404, "not_found", "Feld existiert nicht")
        row = get_field(conn, field_id)
        # Wechsel auf Gruenland: vorhandene Aufnahmen sofort auswerten,
        # damit die UI nicht auf die naechste Satellitenanalyse warten muss.
        if payload.land_use == "gruenland" and row is not None:
            from .runtime import recompute_grassland

            recompute_grassland(conn, field_id)
        return row

    @api.delete("/api/fields/{field_id}")
    def remove_field(field_id: int):
        if not delete_field(conn, field_id):
            return _error(404, "not_found", "Feld existiert nicht")
        return {"deleted": True}

    @api.get("/api/fields/{field_id}/series")
    def series(field_id: int, months: int = Query(12, ge=1, le=24)):
        if get_field(conn, field_id) is None:
            return _error(404, "not_found", "Feld existiert nicht")
        cutoff = (date.today() - timedelta(days=int(months * 30.44))).isoformat()
        rows = [
            r
            for r in get_observations(conn, field_id, include_frame=False)
            if r["date"] >= cutoff
        ]
        anomalies = detect_anomalies(rows)
        by_date: dict[str, list[dict]] = {}
        for anomaly in anomalies:
            by_date.setdefault(anomaly["date"], []).append(anomaly)
        return {
            "series": [
                {
                    "date": r["date"],
                    "median_ndvi": r["median_ndvi"],
                    "mean_ndvi": r["mean_ndvi"],
                    "clear_pct": r["clear_pct"],
                    "pixels": r["pixels"],
                    "anomalies": by_date.get(r["date"], []),
                }
                for r in rows
            ],
            "anomalies": [
                {**a, "text": ANOMALY_TEXT[a["type"]]} for a in anomalies
            ],
        }

    @api.get("/api/fields/{field_id}/grassland")
    def grassland(field_id: int):
        row = get_field(conn, field_id)
        if row is None:
            return _error(404, "not_found", "Feld existiert nicht")
        if row.get("land_use") != "gruenland":
            return {"available": False, "reason": "not_grassland"}
        payload = get_grassland(conn, field_id)
        if payload is None:
            from .runtime import recompute_grassland

            payload = recompute_grassland(conn, field_id)
        return payload

    @api.get("/api/fields/{field_id}/cuts")
    def cuts(field_id: int):
        if get_field(conn, field_id) is None:
            return _error(404, "not_found", "Feld existiert nicht")
        return {"cuts": list_cuts(conn, field_id)}

    @api.post("/api/fields/{field_id}/cuts", status_code=201)
    def create_cut(field_id: int, payload: CutIn):
        row = get_field(conn, field_id)
        if row is None:
            return _error(404, "not_found", "Feld existiert nicht")
        if row.get("land_use") != "gruenland":
            raise ValueError("Schnitte gibt es nur für Grünland-Felder")
        cut_day = date.fromisoformat(payload.date)
        if cut_day > date.today():
            raise ValueError("Schnittdatum darf nicht in der Zukunft liegen")
        cut_id = add_cut(conn, field_id, payload.date)
        from .runtime import recompute_grassland

        grassland = recompute_grassland(conn, field_id)
        return {"id": cut_id, "cut": get_cut(conn, field_id, cut_id), "grassland": grassland}

    @api.patch("/api/fields/{field_id}/cuts/{cut_id}")
    def patch_cut(field_id: int, cut_id: int, payload: CutPatch):
        row = get_field(conn, field_id)
        if row is None:
            return _error(404, "not_found", "Feld existiert nicht")
        if payload.date is None and payload.confirmed is None:
            raise ValueError("Keine Änderung übergeben")
        if payload.date is not None:
            cut_day = date.fromisoformat(payload.date)
            if cut_day > date.today():
                raise ValueError("Schnittdatum darf nicht in der Zukunft liegen")
        if not update_cut(conn, field_id, cut_id, day=payload.date, confirmed=payload.confirmed):
            return _error(404, "not_found", "Schnitt existiert nicht")
        from .runtime import recompute_grassland

        grassland = recompute_grassland(conn, field_id)
        return {"cut": get_cut(conn, field_id, cut_id), "grassland": grassland}

    @api.delete("/api/fields/{field_id}/cuts/{cut_id}")
    def remove_cut(field_id: int, cut_id: int):
        if get_field(conn, field_id) is None:
            return _error(404, "not_found", "Feld existiert nicht")
        if not delete_cut(conn, field_id, cut_id):
            return _error(404, "not_found", "Schnitt existiert nicht")
        from .runtime import recompute_grassland

        grassland = recompute_grassland(conn, field_id)
        return {"deleted": True, "grassland": grassland}

    @api.get("/api/fields/{field_id}/frames")
    def frames(field_id: int):
        if get_field(conn, field_id) is None:
            return _error(404, "not_found", "Feld existiert nicht")
        return _frame_payload(get_observations(conn, field_id))

    @api.get("/api/fields/{field_id}/demand")
    def demand(field_id: int):
        if get_field(conn, field_id) is None:
            return _error(404, "not_found", "Feld existiert nicht")
        return get_demand(conn, field_id) or {
            "status": "unavailable",
            "reason": "not_analysed",
            "kcb": None,
            "etc_mm": [],
            "week_mm": None,
            "week_m3": None,
            "complete": False,
            "missing_days": settings.forecast_days,
        }

    @api.post("/api/fields/{field_id}/refresh", status_code=202)
    def refresh(field_id: int):
        if get_field(conn, field_id) is None:
            return _error(404, "not_found", "Feld existiert nicht")
        runner = deps.get("analyse")
        if runner is None:
            return _error(503, "not_available", "Analyse ist nicht konfiguriert")
        with jobs_lock:
            if jobs.get(field_id, {}).get("running"):
                return {"status": "running"}
            jobs[field_id] = {"running": True, "error": None}

        def work():
            try:
                runner(field_id)
            except Exception as exc:  # noqa: BLE001 - Fehler wird an die UI gemeldet
                with jobs_lock:
                    jobs[field_id] = {"running": False, "error": str(exc)}
            else:
                with jobs_lock:
                    jobs[field_id] = {"running": False, "error": None}

        threading.Thread(target=work, daemon=True).start()
        return {"status": "started"}

    @api.get("/api/fields/{field_id}/status")
    def status(field_id: int):
        if get_field(conn, field_id) is None:
            return _error(404, "not_found", "Feld existiert nicht")
        from .runtime import progress_for

        with jobs_lock:
            job = jobs.get(field_id, {"running": False, "error": None})
        progress = progress_for(field_id)
        return {
            "running": bool(job.get("running")),
            "error": job.get("error"),
            "observations": count_observations(conn, field_id),
            "done": int(progress.get("done", 0)),
            "total": int(progress.get("total", 0)),
        }

    @api.get("/api/config")
    def config():
        return {
            "basemap": settings.basemap,
            "state": settings.state,
            "attribution": [
                "Contains modified Copernicus Sentinel data",
                "Weather data by Open-Meteo.com (CC BY 4.0)",
                "Luftbilder © Esri, Maxar, Earthstar Geographics",
            ],
        }

    if WEB_DIST.exists():
        @api.get("/", include_in_schema=False)
        @api.get("/index.html", include_in_schema=False)
        def index_html():
            return FileResponse(
                WEB_DIST / "index.html",
                media_type="text/html; charset=utf-8",
                headers={"Cache-Control": "no-cache"},
            )

        @api.get("/manifest.webmanifest", include_in_schema=False)
        def manifest():
            path = WEB_DIST / "manifest.webmanifest"
            if not path.exists():
                return _error(404, "not_found", "Manifest fehlt")
            return FileResponse(
                path,
                media_type="application/manifest+json",
                headers={"Cache-Control": "no-cache"},
            )

        @api.get("/sw.js", include_in_schema=False)
        def service_worker():
            path = WEB_DIST / "sw.js"
            if not path.exists():
                return _error(404, "not_found", "Service Worker fehlt")
            return FileResponse(
                path,
                media_type="text/javascript; charset=utf-8",
                headers={
                    "Cache-Control": "no-cache, no-store, must-revalidate",
                    "Service-Worker-Allowed": "/",
                },
            )

        api.mount("/", StaticFiles(directory=str(WEB_DIST), html=True), name="web")
    else:

        @api.get("/")
        def placeholder():
            return {"app": "fieldwatch", "ui": "not built"}

    return api


def app_factory() -> FastAPI:
    from .cog import CogCache
    from .runtime import analyse_field_by_id, build_deps
    from .scheduler import start_scheduler

    settings = load_settings()
    conn = connect(settings.db_path)
    cache = CogCache(settings.cache_dir, settings.cache_max_bytes)

    def analyse(field_id: int) -> dict:
        local = connect(settings.db_path)
        try:
            return analyse_field_by_id(field_id, settings=settings, conn=local, cache=cache)
        finally:
            local.close()

    deps = build_deps(settings, conn, cache)
    deps["analyse"] = analyse
    instance = create_app(settings, conn=conn, deps=deps)
    instance.state.scheduler = start_scheduler(settings, conn, cache)
    return instance
