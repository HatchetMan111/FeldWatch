from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import date
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS fields (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    geometry TEXT NOT NULL,
    area_m2 REAL NOT NULL,
    state TEXT NOT NULL DEFAULT 'none',
    land_use TEXT NOT NULL DEFAULT 'acker',
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
    field_id INTEGER NOT NULL REFERENCES fields(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    median_ndvi REAL,
    mean_ndvi REAL,
    clear_pct REAL NOT NULL,
    pixels INTEGER NOT NULL,
    frame BLOB,
    frame_width INTEGER,
    frame_height INTEGER,
    PRIMARY KEY (field_id, date)
);
CREATE TABLE IF NOT EXISTS demand (
    field_id INTEGER PRIMARY KEY REFERENCES fields(id) ON DELETE CASCADE,
    payload TEXT NOT NULL,
    computed_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS source_log (
    ts INTEGER NOT NULL,
    source TEXT NOT NULL,
    url TEXT NOT NULL,
    status INTEGER NOT NULL,
    bytes INTEGER NOT NULL,
    duration_ms INTEGER NOT NULL,
    license TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cuts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    field_id INTEGER NOT NULL REFERENCES fields(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    confirmed INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS grassland (
    field_id INTEGER PRIMARY KEY REFERENCES fields(id) ON DELETE CASCADE,
    payload TEXT NOT NULL,
    computed_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS weather_daily (
    field_id INTEGER NOT NULL REFERENCES fields(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    t_min_c REAL,
    t_max_c REAL,
    precip_mm REAL,
    eto_mm REAL,
    PRIMARY KEY (field_id, date)
);
"""

VALID_LAND_USE = ("acker", "gruenland")


class _LockedConnection:
    """Serialisiert Zugriffe auf eine SQLite-Verbindung ueber Threads.

    FastAPI-Requests laufen im Threadpool, waehrend der Scheduler und
    Analyse-Jobs dieselbe Verbindung nutzen koennen. SQLite-Verbindungen sind
    nicht fuer gleichzeitige Transaktionen aus mehreren Threads gedacht.
    """

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn
        self._lock = threading.RLock()

    def execute(self, *args, **kwargs):
        with self._lock:
            return self._conn.execute(*args, **kwargs)

    def executemany(self, *args, **kwargs):
        with self._lock:
            return self._conn.executemany(*args, **kwargs)

    def executescript(self, *args, **kwargs):
        with self._lock:
            return self._conn.executescript(*args, **kwargs)

    def commit(self):
        with self._lock:
            self._conn.commit()

    def close(self):
        with self._lock:
            self._conn.close()

    def __getattr__(self, name):
        return getattr(self._conn, name)


def connect(path: Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return _LockedConnection(conn)


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    # Migration fuer bestehende Datenbanken aus v0.3.0 und aelter.
    columns = {row[1] for row in conn.execute("PRAGMA table_info(fields)").fetchall()}
    if "land_use" not in columns:
        conn.execute("ALTER TABLE fields ADD COLUMN land_use TEXT NOT NULL DEFAULT 'acker'")
    conn.commit()


def create_field(
    conn, name: str, geometry: dict, area: float, state: str, land_use: str = "acker"
) -> int:
    if land_use not in VALID_LAND_USE:
        raise ValueError(f"Unbekannte Nutzung: {land_use!r}")
    cur = conn.execute(
        "INSERT INTO fields (name, geometry, area_m2, state, land_use, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (name, json.dumps(geometry), float(area), state, land_use, int(time.time())),
    )
    conn.commit()
    return int(cur.lastrowid)


def _field_row(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    data = dict(row)
    data["geometry"] = json.loads(data["geometry"])
    return data


def list_fields(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT f.*, MAX(o.date) AS last_obs, COUNT(o.date) AS obs_count"
        " FROM fields f LEFT JOIN observations o ON o.field_id = f.id"
        " GROUP BY f.id ORDER BY f.id"
    ).fetchall()
    return [_field_row(r) for r in rows]


DEMAND_SUMMARY_KEYS = (
    "status",
    "reason",
    "week_mm",
    "balance_mm",
    "cover",
    "canopy_date",
    "canopy_age_days",
    "missing_days",
)


def overview_fields(conn) -> list[dict]:
    """Felder mit letzter Aufnahme (inkl. NDVI) und Demand-Kurzfassung."""
    from .grassland import cut_summary

    rows = conn.execute(
        "SELECT f.*, o.date AS last_obs, o.median_ndvi AS last_ndvi,"
        " (SELECT COUNT(*) FROM observations c WHERE c.field_id = f.id) AS obs_count,"
        " d.payload AS demand_payload, g.payload AS grassland_payload"
        " FROM fields f"
        " LEFT JOIN observations o ON o.date ="
        "   (SELECT MAX(m.date) FROM observations m WHERE m.field_id = f.id)"
        " LEFT JOIN demand d ON d.field_id = f.id"
        " LEFT JOIN grassland g ON g.field_id = f.id"
        " ORDER BY f.id"
    ).fetchall()
    out = []
    for row in rows:
        data = _field_row(row)
        demand_payload = row["demand_payload"]
        if demand_payload:
            demand = json.loads(demand_payload)
            canopy_date = demand.get("canopy_date")
            if canopy_date:
                try:
                    demand["canopy_age_days"] = max(
                        0, (date.today() - date.fromisoformat(canopy_date)).days
                    )
                except (TypeError, ValueError):
                    pass
            data["demand"] = {key: demand.get(key) for key in DEMAND_SUMMARY_KEYS}
        else:
            data["demand"] = None
        grass_payload = row["grassland_payload"]
        data["grassland"] = (
            cut_summary(json.loads(grass_payload))
            if grass_payload and data.get("land_use") == "gruenland"
            else None
        )
        data.pop("demand_payload", None)
        data.pop("grassland_payload", None)
        out.append(data)
    return out


def get_field(conn, field_id: int) -> dict | None:
    return _field_row(conn.execute("SELECT * FROM fields WHERE id=?", (field_id,)).fetchone())


def delete_field(conn, field_id: int) -> bool:
    cur = conn.execute("DELETE FROM fields WHERE id=?", (field_id,))
    conn.commit()
    return cur.rowcount > 0


def update_field_name(conn, field_id: int, name: str) -> bool:
    return update_field(conn, field_id, name=name)


def update_field(conn, field_id: int, *, name: str | None = None, land_use: str | None = None) -> bool:
    sets: list[str] = []
    params: list[object] = []
    if name is not None:
        sets.append("name=?")
        params.append(name)
    if land_use is not None:
        if land_use not in VALID_LAND_USE:
            raise ValueError(f"Unbekannte Nutzung: {land_use!r}")
        sets.append("land_use=?")
        params.append(land_use)
    if not sets:
        return get_field(conn, field_id) is not None
    params.append(field_id)
    cur = conn.execute(f"UPDATE fields SET {', '.join(sets)} WHERE id=?", params)
    conn.commit()
    return cur.rowcount > 0


def save_observations(conn, field_id: int, rows: list[dict]) -> None:
    conn.execute("DELETE FROM observations WHERE field_id=?", (field_id,))
    conn.executemany(
        "INSERT INTO observations (field_id, date, median_ndvi, mean_ndvi, clear_pct, pixels, frame,"
        " frame_width, frame_height)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        [
            (
                field_id,
                row["date"],
                row.get("median_ndvi"),
                row.get("mean_ndvi"),
                float(row["clear_pct"]),
                int(row["pixels"]),
                row.get("frame"),
                row.get("frame_width"),
                row.get("frame_height"),
            )
            for row in rows
        ],
    )
    conn.commit()


def get_observations(conn, field_id: int, *, include_frame: bool = True) -> list[dict]:
    columns = (
        "*"
        if include_frame
        else "field_id, date, median_ndvi, mean_ndvi, clear_pct, pixels"
    )
    rows = conn.execute(
        f"SELECT {columns} FROM observations WHERE field_id=? ORDER BY date", (field_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def count_observations(conn, field_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM observations WHERE field_id=?", (field_id,)
    ).fetchone()
    return int(row[0]) if row is not None else 0


def save_demand(conn, field_id: int, payload: dict) -> None:
    conn.execute(
        "INSERT INTO demand (field_id, payload, computed_at) VALUES (?,?,?)"
        " ON CONFLICT(field_id) DO UPDATE SET payload=excluded.payload, computed_at=excluded.computed_at",
        (field_id, json.dumps(payload), int(time.time())),
    )
    conn.commit()


def get_demand(conn, field_id: int) -> dict | None:
    row = conn.execute("SELECT payload FROM demand WHERE field_id=?", (field_id,)).fetchone()
    return None if row is None else json.loads(row["payload"])


def log_source(conn, source: str, url: str, status: int, bytes_: int, duration_ms: int, license_: str) -> None:
    conn.execute(
        "INSERT INTO source_log (ts, source, url, status, bytes, duration_ms, license)"
        " VALUES (?,?,?,?,?,?,?)",
        (int(time.time()), source, url, status, bytes_, duration_ms, license_),
    )
    conn.commit()


# ---------- Gruenland: Schnitte, Wetter, Payload ----------

def _cut_row(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    data = dict(row)
    data["confirmed"] = bool(data["confirmed"])
    return data


def list_cuts(conn, field_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM cuts WHERE field_id=? ORDER BY date, id", (field_id,)
    ).fetchall()
    return [_cut_row(r) for r in rows]


def get_cut(conn, field_id: int, cut_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM cuts WHERE field_id=? AND id=?", (field_id, cut_id)
    ).fetchone()
    return _cut_row(row)


def _delete_auto_near(conn, field_id: int, day: str, exclude_id: int | None = None) -> None:
    from datetime import date

    target = date.fromisoformat(day)
    rows = conn.execute(
        "SELECT id, date FROM cuts WHERE field_id=? AND source='auto' AND confirmed=0",
        (field_id,),
    ).fetchall()
    for row in rows:
        if exclude_id is not None and row["id"] == exclude_id:
            continue
        if abs((date.fromisoformat(row["date"]) - target).days) <= 5:
            conn.execute("DELETE FROM cuts WHERE id=?", (row["id"],))


def add_cut(conn, field_id: int, day: str, *, source: str = "manual", confirmed: bool = True) -> int:
    from datetime import date

    date.fromisoformat(day)  # validiert das Datum
    existing = conn.execute(
        "SELECT id FROM cuts WHERE field_id=? AND date=?", (field_id, day)
    ).fetchone()
    if existing is not None:
        # Kein doppelter Schnitt am selben Tag: vorhandenen Eintrag aufwerten.
        if source == "manual":
            conn.execute(
                "UPDATE cuts SET source='manual', confirmed=1 WHERE id=?", (existing["id"],)
            )
            conn.commit()
        return int(existing["id"])
    if source == "manual":
        _delete_auto_near(conn, field_id, day)
    cur = conn.execute(
        "INSERT INTO cuts (field_id, date, source, confirmed, created_at) VALUES (?,?,?,?,?)",
        (field_id, day, source, 1 if confirmed else 0, int(time.time())),
    )
    conn.commit()
    return int(cur.lastrowid)


def update_cut(
    conn,
    field_id: int,
    cut_id: int,
    *,
    day: str | None = None,
    confirmed: bool | None = None,
) -> bool:
    from datetime import date

    sets: list[str] = []
    params: list[object] = []
    if day is not None:
        date.fromisoformat(day)
        sets.append("date=?")
        params.append(day)
    if confirmed is not None:
        sets.append("confirmed=?")
        params.append(1 if confirmed else 0)
    if not sets:
        return get_cut(conn, field_id, cut_id) is not None
    params.extend([field_id, cut_id])
    cur = conn.execute(
        f"UPDATE cuts SET {', '.join(sets)} WHERE field_id=? AND id=?", params
    )
    if day is not None:
        _delete_auto_near(conn, field_id, day, exclude_id=cut_id)
    conn.commit()
    return cur.rowcount > 0


def delete_cut(conn, field_id: int, cut_id: int) -> bool:
    cur = conn.execute("DELETE FROM cuts WHERE field_id=? AND id=?", (field_id, cut_id))
    conn.commit()
    return cur.rowcount > 0


def sync_auto_cuts(conn, field_id: int, detected_dates: list[str]) -> None:
    """Ersetzt unbetaetigte Auto-Schnitte, laesst manuelle/bestaetigte stehen."""
    from datetime import date

    user_rows = conn.execute(
        "SELECT date FROM cuts WHERE field_id=? AND NOT (source='auto' AND confirmed=0)",
        (field_id,),
    ).fetchall()
    user_days = [date.fromisoformat(r["date"]) for r in user_rows]
    conn.execute(
        "DELETE FROM cuts WHERE field_id=? AND source='auto' AND confirmed=0", (field_id,)
    )
    for iso in detected_dates:
        day = date.fromisoformat(iso)
        if any(abs((day - u).days) <= 5 for u in user_days):
            continue
        conn.execute(
            "INSERT INTO cuts (field_id, date, source, confirmed, created_at) VALUES (?,?,?,?,?)",
            (field_id, iso, "auto", 0, int(time.time())),
        )
    conn.commit()


def save_grassland(conn, field_id: int, payload: dict) -> None:
    conn.execute(
        "INSERT INTO grassland (field_id, payload, computed_at) VALUES (?,?,?)"
        " ON CONFLICT(field_id) DO UPDATE SET payload=excluded.payload, computed_at=excluded.computed_at",
        (field_id, json.dumps(payload), int(time.time())),
    )
    conn.commit()


def get_grassland(conn, field_id: int) -> dict | None:
    row = conn.execute("SELECT payload FROM grassland WHERE field_id=?", (field_id,)).fetchone()
    return None if row is None else json.loads(row["payload"])


def _weather_params(rows: list[dict]) -> list[tuple]:
    # Pro Datum nur eine Zeile (spaeterer Eintrag gewinnt, z. B. Prognose vor Historie).
    by_date: dict[str, dict] = {}
    for row in rows:
        if row.get("date"):
            by_date[str(row["date"])] = row
    return [
        (
            day,
            row.get("t_min_c"),
            row.get("t_max_c"),
            row.get("precip_mm"),
            row.get("eto_mm"),
        )
        for day, row in sorted(by_date.items())
    ]


def save_weather_daily(conn, field_id: int, rows: list[dict]) -> None:
    conn.execute("DELETE FROM weather_daily WHERE field_id=?", (field_id,))
    conn.executemany(
        "INSERT INTO weather_daily (field_id, date, t_min_c, t_max_c, precip_mm, eto_mm)"
        " VALUES (?,?,?,?,?,?)",
        [(field_id, *params) for params in _weather_params(rows)],
    )
    conn.commit()


def upsert_weather_daily(conn, field_id: int, rows: list[dict]) -> None:
    conn.executemany(
        "INSERT INTO weather_daily (field_id, date, t_min_c, t_max_c, precip_mm, eto_mm)"
        " VALUES (?,?,?,?,?,?)"
        " ON CONFLICT(field_id, date) DO UPDATE SET"
        " t_min_c=excluded.t_min_c, t_max_c=excluded.t_max_c,"
        " precip_mm=excluded.precip_mm, eto_mm=excluded.eto_mm",
        [(field_id, *params) for params in _weather_params(rows)],
    )
    conn.commit()


def get_weather_daily(conn, field_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT date, t_min_c, t_max_c, precip_mm, eto_mm FROM weather_daily"
        " WHERE field_id=? ORDER BY date",
        (field_id,),
    ).fetchall()
    return [dict(r) for r in rows]
