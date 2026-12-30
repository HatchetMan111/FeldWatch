from __future__ import annotations

import inspect
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .cog import CogCache, SceneArrays, make_grid, read_scene
from .config import Settings
from .db import (
    count_observations,
    get_demand,
    get_field,
    get_grassland,
    get_observations,
    get_weather_daily,
    list_cuts,
    log_source,
    save_demand,
    save_grassland,
    save_observations,
    save_weather_daily,
    sync_auto_cuts,
    upsert_weather_daily,
)
from .geo import bbox_of, buffer_bbox, centroid
from .grassland import compute_grassland, detect_cut_dates
from .model import demand_from
from .parcels import ParcelIndex
from .pipeline import analyse_field
from .stac import search
from .weather import fetch_archive, fetch_forecast

CACHE_KEY = "{scene_id}:{asset}:{grid_crs}:{grid_x0:.3f}:{grid_y0:.3f}:{grid_w}x{grid_h}"
PROGRESS: dict[int, dict] = {}


def progress_for(field_id: int) -> dict:
    return dict(PROGRESS.get(field_id, {}))


def _default_clients(settings: Settings, cache: CogCache) -> dict:
    def _grid(geometry):
        return make_grid(buffer_bbox(bbox_of(geometry), 0.10))

    def _arrays(scene, geometry, grid):
        key = CACHE_KEY.format(
            scene_id=scene.id, asset="rgb", grid_crs=grid.crs,
            grid_x0=grid.transform.c, grid_y0=grid.transform.f,
            grid_w=grid.width, grid_h=grid.height,
        )
        hit = cache.get(key)
        if hit is not None and getattr(hit, "shape", (0,))[0] == 3:
            return SceneArrays(red=hit[0], nir=hit[1], scl=hit[2])
        arrays = read_scene(scene, geometry, grid)
        cache.put(key, np.stack([arrays.red, arrays.nir, arrays.scl]))
        return arrays

    def _search(geometry, months, max_cloud, max_scenes=36):
        return search(geometry, months=months, max_cloud=max_cloud, max_scenes=max_scenes)

    return {
        "search": _search,
        "grid": _grid,
        "arrays": _arrays,
        "forecast": lambda lat, lon, days: fetch_forecast(lat, lon, days=days),
        "archive": lambda lat, lon, start, end: fetch_archive(lat, lon, start, end),
    }


def _daily_rows(days) -> list[dict]:
    return [
        {
            "date": day.date,
            "t_min_c": day.t_min_c,
            "t_max_c": day.t_max_c,
            "precip_mm": day.precip_mm,
            "eto_mm": day.eto_mm,
        }
        for day in days
    ]


def _merge_weather(history, forecast) -> list[dict]:
    by_day = {row["date"]: row for row in _daily_rows(history)}
    by_day.update({row["date"]: row for row in _daily_rows(forecast)})
    return [by_day[key] for key in sorted(by_day)]


def analyse_field_by_id(
    field_id: int,
    *,
    settings: Settings,
    conn,
    cache,
    clients: dict | None = None,
    today: date | None = None,
) -> dict:
    field = get_field(conn, field_id)
    if field is None:
        raise KeyError(f"Feld {field_id} existiert nicht")

    clients = clients or _default_clients(settings, cache)
    today = today or date.today()
    geometry = field["geometry"]
    grid = clients["grid"](geometry)
    is_grassland = field.get("land_use") == "gruenland"
    max_scenes = settings.grassland_max_scenes if is_grassland else settings.max_scenes
    search_fn = clients["search"]
    try:
        accepts_max = "max_scenes" in inspect.signature(search_fn).parameters
    except (TypeError, ValueError):
        accepts_max = False
    if accepts_max:
        scenes = search_fn(
            geometry, settings.history_months, settings.max_cloud_cover, max_scenes=max_scenes
        )
    else:
        scenes = search_fn(geometry, settings.history_months, settings.max_cloud_cover)
    lon, lat = centroid(geometry)
    forecast = clients["forecast"](lat, lon, settings.forecast_days)

    # Wetterhistorie fuer Gradtage (Gruenland). Fehler duerfen die
    # Satellitenanalyse nicht abbrechen.
    history = []
    archive = clients.get("archive")
    if callable(archive):
        start = today - timedelta(days=int(settings.history_months * 30.44))
        try:
            history = archive(lat, lon, start.isoformat(), today.isoformat())
        except Exception:  # noqa: BLE001 - Schaetzung laeuft ohne Wetterhistorie weiter
            history = []
    weather_rows = _merge_weather(history, forecast)
    if weather_rows:
        save_weather_daily(conn, field_id, weather_rows)

    PROGRESS[field_id] = {"done": 0, "total": len(scenes)}

    def _progress(done: int, total: int) -> None:
        PROGRESS[field_id] = {"done": done, "total": total}

    result = analyse_field(
        geometry,
        scenes=scenes,
        arrays_for=lambda scene: clients["arrays"](scene, geometry, grid),
        forecast=forecast,
        grid=grid,
        min_clear_pct=settings.min_clear_pct,
        stale_days=settings.stale_days,
        today=today,
        workers=4,
        progress=_progress,
    )

    existing = count_observations(conn, field_id)
    if not result.observations and existing > 0:
        # Ein einzelner wolkenreicher Lauf darf vorhandene Aufnahmen nicht
        # loeschen; die UI zeigt den Fehler als Job-Fehlermeldung.
        raise RuntimeError(
            "Keine klaren Satelliten-Aufnahmen gefunden – bestehende Daten bleiben erhalten."
        )
    save_observations(conn, field_id, result.observations)
    save_demand(conn, field_id, {**result.demand, "flags": result.flags})
    grassland = None
    if is_grassland and result.observations:
        detected = [c["date"].isoformat() for c in detect_cut_dates(result.observations)]
        sync_auto_cuts(conn, field_id, detected)
        grassland = recompute_grassland(conn, field_id, today=today)
    log_source(
        conn,
        "stac",
        "https://earth-search.aws.element84.com/v1/search",
        200,
        len(scenes),
        0,
        "Copernicus",
    )
    return {
        "demand": result.demand,
        "flags": result.flags,
        "observations": len(result.observations),
        "grassland": grassland,
    }


def refresh_demand_by_id(
    field_id: int,
    *,
    settings: Settings,
    conn,
    clients: dict | None = None,
    today: date | None = None,
) -> dict:
    """Aktualisiert nur die Wetterprognose eines Felds.

    Kcb/Bedeckung kommen aus der letzten Satelliten-Analyse, es wird kein
    Szenen-Datenverkehr erzeugt. Fuer Felder ohne Analyse passiert nichts.
    """
    field = get_field(conn, field_id)
    if field is None:
        raise KeyError(f"Feld {field_id} existiert nicht")
    stored = get_demand(conn, field_id) or {}
    kcb = stored.get("kcb")
    if kcb is None:
        return {"status": "skipped", "reason": "not_analysed"}

    clients = clients or {"forecast": lambda lat, lon, days: fetch_forecast(lat, lon, days=days)}
    lon, lat = centroid(field["geometry"])
    forecast = clients["forecast"](lat, lon, settings.forecast_days)
    demand = demand_from(float(kcb), forecast, field["area_m2"])
    for key in ("cover", "canopy_date"):
        if key in stored:
            demand[key] = stored[key]

    # Alter des Bewuchs-Stands und stale_canopy altern mit der Zeit. Ohne
    # Neuberechnung wuerde der stuendliche Wetter-Refresh die beim
    # Analyse-Lauf eingefrorenen Werte ewig mitschleppen.
    today = today or date.today()
    age = stored.get("canopy_age_days")
    canopy_date = stored.get("canopy_date")
    if canopy_date:
        try:
            age = max(0, (today - date.fromisoformat(str(canopy_date))).days)
        except ValueError:
            pass
    if age is not None:
        demand["canopy_age_days"] = age
    if "flags" in stored:
        flags = [flag for flag in stored.get("flags") or [] if flag != "stale_canopy"]
        if age is not None and age > settings.stale_days:
            flags.append("stale_canopy")
        demand["flags"] = flags
    # Status analog zur Analyse ableiten — ohne ihn zeigt die UI trotz
    # frischer Daten "Keine belastbare Berechnung" an.
    missing = demand["missing_days"]
    if missing == 0 and len(demand["etc_mm"]) > 0:
        demand["status"] = "ok"
    elif missing < len(demand["etc_mm"]):
        demand["status"] = "partial"
    else:
        demand["status"] = "unavailable"
    save_demand(conn, field_id, demand)
    if field.get("land_use") == "gruenland" and get_grassland(conn, field_id) is not None:
        # Nur aktualisieren, wenn bereits eine Wetterhistorie vorliegt; sonst
        # wuerde der Stunden-Refresh die fehlende Historie mit 7 Tagen fuellen.
        if forecast and len(get_weather_daily(conn, field_id)) >= 30:
            upsert_weather_daily(conn, field_id, _daily_rows(forecast))
            recompute_grassland(conn, field_id)
    return demand


def recompute_grassland(conn, field_id: int, *, today: date | None = None) -> dict:
    """Berechnet das Gruenland-Payload aus gespeicherten Daten neu."""
    field = get_field(conn, field_id)
    if field is None:
        raise KeyError(f"Feld {field_id} existiert nicht")
    if field.get("land_use") != "gruenland":
        return {"available": False, "reason": "not_grassland"}
    observations = get_observations(conn, field_id, include_frame=False)
    if not observations:
        return {"available": False, "reason": "not_analysed"}
    payload = compute_grassland(
        observations=observations,
        weather=get_weather_daily(conn, field_id),
        cuts=list_cuts(conn, field_id),
        today=today,
    )
    save_grassland(conn, field_id, payload)
    return payload


def build_deps(settings: Settings, conn, cache=None) -> dict:
    cache = cache or CogCache(settings.cache_dir, settings.cache_max_bytes)
    return {
        "parcels": ParcelIndex(settings.parcel_dir),
        "analyse": lambda field_id: analyse_field_by_id(
            field_id, settings=settings, conn=conn, cache=cache
        ),
    }
