import sqlite3
from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient

from fieldwatch.api import create_app
from fieldwatch.cog import SceneArrays, make_grid
from fieldwatch.config import Settings
from fieldwatch.db import (
    add_cut,
    connect,
    create_field,
    get_cut,
    get_field,
    get_grassland,
    get_weather_daily,
    init_db,
    list_cuts,
    save_grassland,
    save_observations,
    save_weather_daily,
    sync_auto_cuts,
    update_cut,
    update_field,
    upsert_weather_daily,
)
from fieldwatch.runtime import analyse_field_by_id
from fieldwatch.stac import SceneRef
from fieldwatch.weather import DailyEto

SQUARE = {
    "type": "Polygon",
    "coordinates": [[[7.0, 51.0], [7.01, 51.0], [7.01, 51.01], [7.0, 51.01], [7.0, 51.0]]],
}
GRID = make_grid((6.99, 50.99, 7.02, 51.02))


@pytest.fixture()
def conn(tmp_path):
    connection = connect(tmp_path / "test.sqlite")
    init_db(connection)
    yield connection
    connection.close()


@pytest.fixture()
def client(tmp_path):
    settings = Settings(data_dir=tmp_path)
    connection = connect(tmp_path / "api.sqlite")
    init_db(connection)
    app = create_app(settings, conn=connection, deps={})
    with TestClient(app) as c:
        yield c
    connection.close()


def test_migration_adds_land_use_column(tmp_path):
    path = tmp_path / "old.sqlite"
    raw = sqlite3.connect(path)
    raw.execute(
        "CREATE TABLE fields (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,"
        " geometry TEXT NOT NULL, area_m2 REAL NOT NULL, state TEXT NOT NULL DEFAULT 'none',"
        " created_at INTEGER NOT NULL)"
    )
    raw.execute(
        "INSERT INTO fields (name, geometry, area_m2, state, created_at) VALUES (?,?,?,?,?)",
        ("Alt", "{}", 1.0, "NW", 1),
    )
    raw.commit()
    raw.close()
    connection = connect(path)
    init_db(connection)
    row = connection.execute("SELECT land_use FROM fields WHERE name='Alt'").fetchone()
    assert row[0] == "acker"
    connection.close()


def test_field_land_use_roundtrip(conn):
    gt = create_field(conn, "Wiese", SQUARE, 1000.0, "NW", "gruenland")
    assert get_field(conn, gt)["land_use"] == "gruenland"
    assert update_field(conn, gt, land_use="acker") is True
    assert get_field(conn, gt)["land_use"] == "acker"
    with pytest.raises(ValueError):
        create_field(conn, "X", SQUARE, 1.0, "NW", "wald")
    with pytest.raises(ValueError):
        update_field(conn, gt, land_use="wald")


def test_auto_cuts_respect_manual_and_confirmed(conn):
    fid = create_field(conn, "Wiese", SQUARE, 1000.0, "NW", "gruenland")
    manual = add_cut(conn, fid, "2026-05-10")
    auto = add_cut(conn, fid, "2026-07-01", source="auto", confirmed=False)
    update_cut(conn, fid, auto, confirmed=True)
    sync_auto_cuts(conn, fid, ["2026-05-12", "2026-08-05"])
    rows = list_cuts(conn, fid)
    dates = [r["date"] for r in rows]
    # Manueller Schnitt 10.05. blockt den Auto-Schnitt 12.05.; bestaetigter 01.07. bleibt.
    assert dates == ["2026-05-10", "2026-07-01", "2026-08-05"]
    # Unbestaetigte Auto-Schnitte werden beim naechsten Lauf ersetzt.
    sync_auto_cuts(conn, fid, ["2026-09-01"])
    dates = [r["date"] for r in list_cuts(conn, fid)]
    assert dates == ["2026-05-10", "2026-07-01", "2026-09-01"]


def test_cut_update_and_delete_nearby_auto(conn):
    fid = create_field(conn, "Wiese", SQUARE, 1000.0, "NW", "gruenland")
    auto = add_cut(conn, fid, "2026-05-12", source="auto", confirmed=False)
    manual = add_cut(conn, fid, "2026-05-10")
    assert get_cut(conn, fid, auto) is None  # vom manuellen Schnitt verdraengt
    assert update_cut(conn, fid, manual, day="2026-05-11", confirmed=True) is True
    assert get_cut(conn, fid, manual)["date"] == "2026-05-11"


def test_manual_cut_same_date_upgrades_instead_of_duplicating(conn):
    fid = create_field(conn, "Wiese", SQUARE, 1000.0, "NW", "gruenland")
    auto = add_cut(conn, fid, "2026-05-12", source="auto", confirmed=False)
    again = add_cut(conn, fid, "2026-05-12")
    assert again == auto
    rows = list_cuts(conn, fid)
    assert len(rows) == 1
    assert rows[0]["source"] == "manual" and rows[0]["confirmed"] is True


def test_weather_daily_upsert(conn):
    fid = create_field(conn, "Wiese", SQUARE, 1000.0, "NW", "gruenland")
    save_weather_daily(
        conn,
        fid,
        [
            {"date": "2026-05-01", "t_min_c": 5, "t_max_c": 15, "precip_mm": 0, "eto_mm": 2},
            {"date": "2026-05-02", "t_min_c": 6, "t_max_c": 16, "precip_mm": 1, "eto_mm": 2},
        ],
    )
    upsert_weather_daily(
        conn,
        fid,
        [{"date": "2026-05-02", "t_min_c": 7, "t_max_c": 18, "precip_mm": 3, "eto_mm": 1}],
    )
    rows = get_weather_daily(conn, fid)
    assert [r["date"] for r in rows] == ["2026-05-01", "2026-05-02"]
    assert rows[1]["t_max_c"] == 18
    assert rows[1]["precip_mm"] == 3


def test_grassland_storage_roundtrip(conn):
    fid = create_field(conn, "Wiese", SQUARE, 1000.0, "NW", "gruenland")
    save_grassland(conn, fid, {"available": True, "current": {"yield_tha": 2.5}})
    assert get_grassland(conn, fid)["current"]["yield_tha"] == 2.5


def test_api_grassland_field_and_cuts(client):
    resp = client.post(
        "/api/fields",
        json={"name": "Wiese", "geometry": SQUARE, "land_use": "gruenland"},
    )
    assert resp.status_code == 201
    fid = resp.json()["id"]
    assert client.get(f"/api/fields/{fid}").json()["land_use"] == "gruenland"

    # Ohne Aufnahmen: klare Antwort statt Fehler.
    body = client.get(f"/api/fields/{fid}/grassland").json()
    assert body["available"] is False
    assert body["reason"] == "not_analysed"

    save_observations(
        client.app.state.conn,
        fid,
        [
            {"date": "2026-05-01", "median_ndvi": 0.78, "mean_ndvi": 0.78, "clear_pct": 0.9, "pixels": 100},
            {"date": "2026-05-15", "median_ndvi": 0.40, "mean_ndvi": 0.40, "clear_pct": 0.9, "pixels": 100},
            {"date": "2026-05-25", "median_ndvi": 0.60, "mean_ndvi": 0.60, "clear_pct": 0.9, "pixels": 100},
        ],
    )
    body = client.get(f"/api/fields/{fid}/grassland").json()
    assert body["available"] is True
    assert body["current"]["yield_tha"] > 0

    created = client.post(f"/api/fields/{fid}/cuts", json={"date": "2026-05-12"})
    assert created.status_code == 201
    cut_id = created.json()["id"]
    assert created.json()["grassland"]["cuts"][-1]["source"] == "manual"

    patched = client.patch(f"/api/fields/{fid}/cuts/{cut_id}", json={"date": "2026-05-13"})
    assert patched.status_code == 200
    assert patched.json()["cut"]["date"] == "2026-05-13"

    listed = client.get(f"/api/fields/{fid}/cuts").json()["cuts"]
    assert any(c["id"] == cut_id for c in listed)

    deleted = client.delete(f"/api/fields/{fid}/cuts/{cut_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/fields/{fid}/cuts").json()["cuts"] == []

    # Ungueltiges Datum und unbekannte IDs
    assert client.post(f"/api/fields/{fid}/cuts", json={"date": "13.05.2026"}).status_code == 422
    assert client.post("/api/fields/999/cuts", json={"date": "2026-05-12"}).status_code == 404
    assert client.patch(f"/api/fields/{fid}/cuts/999", json={"confirmed": True}).status_code == 404
    assert client.delete(f"/api/fields/{fid}/cuts/999").status_code == 404


def test_api_patch_land_use_recomputes_and_overview(client):
    fid = client.post("/api/fields", json={"name": "Fläche", "geometry": SQUARE}).json()["id"]
    assert client.get(f"/api/fields/{fid}/grassland").json()["reason"] == "not_grassland"
    save_observations(
        client.app.state.conn,
        fid,
        [
            {"date": "2026-05-01", "median_ndvi": 0.78, "mean_ndvi": 0.78, "clear_pct": 0.9, "pixels": 100},
            {"date": "2026-05-25", "median_ndvi": 0.60, "mean_ndvi": 0.60, "clear_pct": 0.9, "pixels": 100},
        ],
    )
    resp = client.patch(f"/api/fields/{fid}", json={"land_use": "gruenland"})
    assert resp.status_code == 200
    assert resp.json()["land_use"] == "gruenland"
    body = client.get(f"/api/fields/{fid}/grassland").json()
    assert body["available"] is True
    overview = client.get("/api/overview").json()["fields"][0]
    assert overview["land_use"] == "gruenland"
    assert overview["grassland"]["yield_tha"] > 0
    assert "demand_payload" not in overview
    assert "grassland_payload" not in overview
    # Patch ohne Aenderung und mit ungueltiger Nutzung
    assert client.patch(f"/api/fields/{fid}", json={}).status_code == 422
    assert client.patch(f"/api/fields/{fid}", json={"land_use": "wald"}).status_code == 422


class _Cache:
    def get(self, key):
        return None

    def put(self, key, value):
        pass


def test_runtime_grassland_analysis_detects_cut_and_stores_payload(tmp_path):
    connection = connect(tmp_path / "rt.sqlite")
    init_db(connection)
    fid = create_field(connection, "Wiese", SQUARE, 1000.0, "NW", "gruenland")
    shape = (GRID.height, GRID.width)

    def arrays(scene, geometry, grid):
        red = 0.1
        nir = 0.8 if scene.id == "high" else 0.35
        return SceneArrays(
            red=np.full(shape, red, dtype=np.float32),
            nir=np.full(shape, nir, dtype=np.float32),
            scl=np.full(shape, 4, dtype=np.float32),
        )

    clients = {
        "search": lambda geometry, months, max_cloud: [
            SceneRef("high", "2026-05-08T10:00:00Z", 0.0, {"red": "r", "nir": "n", "scl": "s"}),
            SceneRef("low", "2026-05-15T10:00:00Z", 0.0, {"red": "r", "nir": "n", "scl": "s"}),
        ],
        "grid": lambda geometry: GRID,
        "arrays": arrays,
        "forecast": lambda lat, lon, days: [
            DailyEto(f"2026-05-{20 + i:02d}", 2.0, 0.0, t_min_c=8.0, t_max_c=18.0)
            for i in range(days)
        ],
        "archive": lambda lat, lon, start, end: [
            DailyEto("2026-05-01", 2.0, 0.0, t_min_c=6.0, t_max_c=16.0),
            DailyEto("2026-05-08", 2.0, 0.0, t_min_c=8.0, t_max_c=18.0),
        ],
    }
    result = analyse_field_by_id(
        fid,
        settings=Settings(data_dir=tmp_path),
        conn=connection,
        cache=_Cache(),
        clients=clients,
        today=date(2026, 5, 19),
    )
    assert result["grassland"]["available"] is True
    assert len(list_cuts(connection, fid)) == 1
    assert list_cuts(connection, fid)[0]["source"] == "auto"
    assert get_weather_daily(connection, fid)
    assert get_grassland(connection, fid)["current"]["yield_tha"] > 0
    connection.close()


def test_api_rejects_future_cut_and_cuts_on_acker(client):
    fid = client.post(
        "/api/fields",
        json={"name": "Wiese", "geometry": SQUARE, "land_use": "gruenland"},
    ).json()["id"]
    save_observations(
        client.app.state.conn,
        fid,
        [{"date": "2026-05-01", "median_ndvi": 0.7, "mean_ndvi": 0.7, "clear_pct": 0.9, "pixels": 100}],
    )
    future = client.post(f"/api/fields/{fid}/cuts", json={"date": "2099-05-01"})
    assert future.status_code == 422
    assert "Zukunft" in future.json()["error"]["message"]

    acker = client.post("/api/fields", json={"name": "Acker", "geometry": SQUARE}).json()["id"]
    r = client.post(f"/api/fields/{acker}/cuts", json={"date": "2026-05-01"})
    assert r.status_code == 422
    assert "Grünland" in r.json()["error"]["message"]
