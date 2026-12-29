"""Gruenland-Monitoring aus Sentinel-2-NDVI und Wetter (Gradtagsummen).

Das Modell ist eine transparente Schaetzung, kein trainiertes Ertragsmodell:
- Trockenmasse (TM) je Hektar wird aus dem NDVI ueber eine gesaettigte
  Kennlinie geschaetzt.
- Mahd-Erkennung: deutlicher NDVI-Abfall zwischen zwei Aufnahmen.
- Rohprotein (%) sinkt mit der Waermesumme seit dem letzten Schnitt
  (Gradtage Basis 5 °C).
- Schnittfenster: Rohprotein-Band 16-20 % (Orientierung, wie SatGrass den
  Schnittpunkt aus Ertrag und Qualitaet als Indikator nennt).
"""

from __future__ import annotations

from datetime import date, timedelta
from statistics import median

# NDVI -> Trockenmasse (t/ha, stehend). Bei NDVI 0,8 etwa 5,9 t/ha.
BIOMASS_NDVI_MIN = 0.15
BIOMASS_NDVI_SPAN = 0.65
BIOMASS_FACTOR = 6.5
BIOMASS_EXP = 1.15
BIOMASS_MAX_THA = 7.5

# Mahd-Erkennung ueber NDVI-Abfall.
CUT_DROP_SHORT = 0.12
CUT_DROP_LONG = 0.16
CUT_SHORT_GAP_DAYS = 14
CUT_MAX_GAP_DAYS = 21
CUT_MIN_PRE_NDVI = 0.40
CUT_MERGE_DAYS = 10
CUT_SEASON_START = (4, 1)   # Mahd-Erkennung nur in der Vegetationszeit (kein Winter/Herbst)
CUT_SEASON_END = (11, 1)

# Gradtage und Rohprotein.
GDD_BASE = 5.0
PROTEIN_START = 26.0
PROTEIN_SLOPE = 0.015
PROTEIN_MIN = 10.0
PROTEIN_MAX = 24.0

# Schnittfenster (Rohprotein in %).
WINDOW_LOW = 16.0
WINDOW_HIGH = 20.0
TARGET_PROTEIN = 18.0

# Tageszuwachs fuer die 7-Tage-Fortschreibung (t/ha je Gradtag, voller Bestand).
GROWTH_PER_GDD = 0.012

WINDOW_TEXT = {
    "early": "Bestand noch jung: hoher Rohprotein, geringer Ertrag – Schnitt eher abwarten.",
    "optimal": "Schnittfenster offen: Rohprotein im Bereich 16–20 %, Ertrag steigt noch.",
    "late": "Überständig: Rohprotein unter 16 %, der Zuwachs lässt nach.",
    "winter": "Wintersaison: kein Schnittfenster, Bestand wächst kaum.",
    "unknown": "Noch zu wenig Daten für eine Einschätzung.",
}


def biomass_tha(ndvi: float | None) -> float | None:
    if ndvi is None:
        return None
    x = (float(ndvi) - BIOMASS_NDVI_MIN) / BIOMASS_NDVI_SPAN
    x = min(max(x, 0.0), 1.25)
    return round(min(BIOMASS_MAX_THA, BIOMASS_FACTOR * (x ** BIOMASS_EXP)), 2)


def _parse(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _mean_temp(row: dict | None) -> float | None:
    if row is None:
        return None
    tmin = row.get("t_min_c")
    tmax = row.get("t_max_c")
    if tmin is None and tmax is None:
        return None
    if tmin is None:
        return float(tmax)
    if tmax is None:
        return float(tmin)
    return (float(tmin) + float(tmax)) / 2.0


def _gdd_for_temp(mean_temp: float | None) -> float:
    if mean_temp is None:
        return 0.0
    return max(0.0, mean_temp - GDD_BASE)


def protein_pct(gdd_since_reset: float) -> float:
    value = PROTEIN_START - PROTEIN_SLOPE * max(0.0, float(gdd_since_reset))
    return round(min(PROTEIN_MAX, max(PROTEIN_MIN, value)), 1)


def detect_cut_dates(observations: list[dict]) -> list[dict]:
    """Findet Mahd-Ereignisse als deutlichen NDVI-Abfall zwischen Aufnahmen."""
    pts = sorted(
        (day, float(obs["median_ndvi"]))
        for obs in observations
        if (day := _parse(obs.get("date"))) is not None and obs.get("median_ndvi") is not None
    )
    found: list[dict] = []
    for (prev_day, prev_ndvi), (day, ndvi) in zip(pts, pts[1:]):
        gap = (day - prev_day).days
        if gap <= 0 or gap > CUT_MAX_GAP_DAYS:
            continue
        if prev_day.year != day.year:
            continue
        if prev_day < date(prev_day.year, *CUT_SEASON_START) or day > date(day.year, *CUT_SEASON_END):
            continue
        threshold = CUT_DROP_SHORT if gap <= CUT_SHORT_GAP_DAYS else CUT_DROP_LONG
        drop = prev_ndvi - ndvi
        if prev_ndvi < CUT_MIN_PRE_NDVI or drop < threshold:
            continue
        mid = prev_day + timedelta(days=gap // 2)
        if found and (mid - found[-1]["date"]).days < CUT_MERGE_DAYS:
            if drop > found[-1]["drop"]:
                found[-1] = {"date": mid, "from": prev_day, "to": day, "drop": round(drop, 3)}
            continue
        found.append({"date": mid, "from": prev_day, "to": day, "drop": round(drop, 3)})
    return found


def _season_start(
    obs: list[tuple[date, float]],
    year: int,
    weather_temps: dict[date, float | None],
) -> dict | None:
    """Vegetationsbeginn: NDVI-Anstieg ueber Winterbasis, sonst 7-Tage-Mittel >= 6 °C."""
    winter = [
        value
        for day, value in obs
        if (day.year == year and day.month <= 2)
        or (day.year == year - 1 and day.month == 12)
    ]
    if not winter:
        winter = [value for day, value in obs if day.year == year - 1 and day.month in (11, 12)]
    year_pts = [
        (day, value)
        for day, value in obs
        if day.year == year and day >= date(year, 2, 15) and day <= date(year, 7, 31)
    ]
    if year_pts:
        baseline = median(winter) if winter else min(value for _, value in year_pts)
        threshold = max(baseline + 0.07, 0.35)
        for i, (day, value) in enumerate(year_pts):
            if value < threshold:
                continue
            # Bestaetigung durch die naechste Aufnahme (kein einzelner Ausreisser).
            if i + 1 < len(year_pts):
                next_day, next_value = year_pts[i + 1]
                if (next_day - day).days <= 28 and next_value < threshold:
                    continue
            return {"date": day.isoformat(), "source": "ndvi"}

    # Thermischer Fallback: 7-Tage-Mittel der Lufttemperatur erstmals >= 6 °C.
    start = date(year, 2, 15)
    end = date(year, 7, 31)
    temps: list[float | None] = []
    day = start
    while day <= end:
        temps.append(weather_temps.get(day))
        if len(temps) >= 7:
            window = [v for v in temps[-7:] if v is not None]
            if len(window) >= 5 and sum(window) / len(window) >= 6.0:
                return {"date": day.isoformat(), "source": "weather"}
        day += timedelta(days=1)
    return None


class _Weather:
    """Tages-Temperaturen inkl. Lueckenfuellung und kumulierter Gradtage."""

    def __init__(self, rows: list[dict], start: date, end: date):
        raw: dict[date, float | None] = {}
        for row in rows:
            day = _parse(row.get("date"))
            if day is None:
                continue
            raw[day] = _mean_temp(row)
        self.days: list[date] = []
        self.temps: dict[date, float | None] = {}
        self.cumulative: dict[date, float] = {}
        self.has_data = any(v is not None for v in raw.values())
        last: float | None = None
        first_known = next((v for v in raw.values() if v is not None), None)
        total = 0.0
        day = start
        while day <= end:
            value = raw.get(day)
            if value is None:
                value = last if last is not None else first_known
            else:
                last = value
            self.days.append(day)
            self.temps[day] = value
            total += _gdd_for_temp(value)
            self.cumulative[day] = total
            day += timedelta(days=1)

    def gdd_since(self, reset: date, day: date) -> float:
        if day < reset:
            return 0.0
        before = reset - timedelta(days=1)
        start_val = self.cumulative.get(before)
        if start_val is None:
            start_val = 0.0
            # reset liegt vor dem Datenbeginn: ab Datenbeginn zaehlen
            first_day = self.days[0] if self.days else None
            if first_day is not None and reset <= first_day:
                return self.cumulative.get(day, 0.0)
        return max(0.0, self.cumulative.get(day, start_val) - start_val)

    def avg_gdd_last(self, day: date, window: int = 7) -> float:
        values = [
            _gdd_for_temp(self.temps.get(day - timedelta(days=i)))
            for i in range(window)
        ]
        return sum(values) / max(1, len(values))


def compute_grassland(
    *,
    observations: list[dict],
    weather: list[dict],
    cuts: list[dict],
    today: date | None = None,
    forecast_days: int = 7,
) -> dict:
    """Berechnet das Gruenland-Payload aus Aufnahmen, Wetter und Schnitten."""
    today = today or date.today()
    obs_pts = sorted(
        (day, float(obs["median_ndvi"]))
        for obs in observations
        if (day := _parse(obs.get("date"))) is not None
        and obs.get("median_ndvi") is not None
        and day <= today
    )
    cut_list = sorted(
        (
            {
                "id": c.get("id"),
                "date": day,
                "source": c.get("source") or "manual",
                "confirmed": bool(c.get("confirmed")),
                "is_auto": (c.get("source") or "manual") == "auto",
            }
            for c in cuts
            if (day := _parse(c.get("date"))) is not None
        ),
        key=lambda c: c["date"],
    )
    if not obs_pts:
        return {
            "available": False,
            "reason": "not_analysed",
            "today": today.isoformat(),
            "flags": ["no_clear_observation"],
        }

    first_day = min(obs_pts[0][0], cut_list[0]["date"] if cut_list else obs_pts[0][0])
    last_day = max(obs_pts[-1][0], today) + timedelta(days=forecast_days)
    first_day = min(first_day, date(obs_pts[0][0].year, 1, 1))
    wx = _Weather(weather, first_day, last_day)
    flags: list[str] = []
    history_days = len(
        {
            day
            for row in weather
            if (day := _parse(row.get("date"))) is not None
            and day <= today
            and (_mean_temp(row) is not None)
        }
    )
    if not wx.has_data or history_days < 30:
        flags.append("weather_missing")

    years = sorted({day.year for day, _ in obs_pts} | {today.year})
    seasons: dict[int, dict | None] = {
        year: _season_start(obs_pts, year, wx.temps) for year in years
    }

    def season_start_of(year: int) -> date | None:
        info = seasons.get(year)
        return _parse(info["date"]) if info else None

    def reset_before(day: date, *, inclusive: bool) -> date:
        """Letzter Schnitt (oder Saisonbeginn) vor dem Tag."""
        candidates = [
            c["date"]
            for c in cut_list
            if (c["date"] < day if not inclusive else c["date"] <= day)
        ]
        reset = max([date(day.year, 1, 1)] + candidates)
        start = season_start_of(day.year)
        if start is not None and start > reset:
            reset = start
        return reset

    def protein_on(day: date) -> float:
        reset = reset_before(day, inclusive=False)
        return protein_pct(wx.gdd_since(reset, day))

    # NDVI-Beobachtungen in Trockenmasse umrechnen.
    dm_pts = [(day, biomass_tha(ndvi)) for day, ndvi in obs_pts]

    def dm_on(day: date) -> float | None:
        if not dm_pts:
            return None
        if day <= dm_pts[0][0]:
            return dm_pts[0][1]
        if day >= dm_pts[-1][0]:
            return dm_pts[-1][1]
        for (d0, v0), (d1, v1) in zip(dm_pts, dm_pts[1:]):
            if d0 <= day <= d1:
                if d1 == d0:
                    return v1
                f = (day - d0).days / (d1 - d0).days
                return round(v0 + (v1 - v0) * f, 2)
        return dm_pts[-1][1]

    def pre_post_obs(cut_day: date) -> tuple[tuple[date, float] | None, tuple[date, float] | None]:
        pre = None
        post = None
        for day, value in dm_pts:
            if day <= cut_day and (cut_day - day).days <= CUT_MAX_GAP_DAYS:
                pre = (day, value)
            elif day > cut_day and (day - cut_day).days <= CUT_MAX_GAP_DAYS and post is None:
                post = (day, value)
                break
        if pre is None:
            earlier = [(d, v) for d, v in dm_pts if d <= cut_day]
            if earlier and (cut_day - earlier[-1][0]).days <= 45:
                pre = earlier[-1]
        return pre, post

    def cut_metrics(cut: dict) -> dict:
        cut_day: date = cut["date"]
        pre, post = pre_post_obs(cut_day)
        yield_tha: float | None = None
        estimated = True
        residual = None
        if pre is not None:
            pre_dm = pre[1]
            if post is not None:
                residual = post[1]
                estimated = False
            else:
                residual = round(min(1.5, pre_dm * 0.35), 2)
                estimated = True
            yield_tha = round(max(0.0, pre_dm - residual), 1)
        return {
            **cut,
            "date": cut_day,
            "year": cut_day.year,
            "yield_tha": yield_tha,
            "protein_pct": protein_on(cut_day),
            "estimated": estimated,
        }

    cut_rows = [cut_metrics(c) for c in cut_list]

    year = today.year
    prev_year = year - 1
    season_start_day = season_start_of(year)
    year_cuts = [c for c in cut_rows if c["year"] == year and c["date"] <= today]
    prev_cuts = [c for c in cut_rows if c["year"] == prev_year and c["date"] <= today]
    last_cut = max((c for c in cut_rows if c["date"] <= today), key=lambda c: c["date"], default=None)
    last_cut_day = last_cut["date"] if last_cut else None

    # Ertrag seit Saisonbeginn bzw. seit dem letzten Schnitt.
    def baseline_dm(for_year: int) -> float | None:
        prev = [c for c in cut_rows if c["year"] == for_year and c["date"] <= today]
        if prev:
            last = prev[-1]
            _, post = pre_post_obs(last["date"])
            if post is not None:
                return post[1]
            pre, _ = pre_post_obs(last["date"])
            if pre is not None:
                return round(min(1.5, pre[1] * 0.35), 2)
            return None
        start_day = season_start_of(for_year)
        year_obs = [(d, v) for d, v in dm_pts if d.year == for_year]
        if not year_obs:
            return None
        if start_day is not None:
            after = [(d, v) for d, v in year_obs if d >= start_day]
            if after:
                return after[0][1]
        return year_obs[0][1]

    latest_obs_day, latest_ndvi = obs_pts[-1]
    latest_dm = dm_pts[-1][1]
    base = baseline_dm(year)
    # Liegt der letzte Schnitt nach der letzten Satellitenaufnahme, ist der
    # aktuelle Bestand der geschätzte Restbestand statt der Alt-Biomasse von
    # vor dem Schnitt (sonst würde der Schnitt im Jahresertrag doppelt zählen).
    cut_after_obs = last_cut_day is not None and last_cut_day > latest_obs_day
    current_dm = base if (cut_after_obs and base is not None) else latest_dm

    # Tagesreihe fuer das laufende Jahr inkl. 7-Tage-Fortschreibung.
    start = season_start_day
    series_start = (start - timedelta(days=7)) if start else date(year, 1, 1)
    activity = 0.35 + 0.65 * min(max(latest_ndvi / 0.75, 0.0), 1.0)
    series: list[dict] = []
    dm_forecast = current_dm
    for offset in range((last_day - series_start).days + 1):
        day = series_start + timedelta(days=offset)
        is_forecast = day > today
        if day <= latest_obs_day:
            value = dm_on(day)
        elif is_forecast:
            dm_forecast = round(
                min(
                    BIOMASS_MAX_THA,
                    (dm_forecast or 0.0)
                    + GROWTH_PER_GDD * _gdd_for_temp(wx.temps.get(day)) * activity,
                ),
                2,
            )
            value = dm_forecast
        elif cut_after_obs and last_cut_day is not None and day >= last_cut_day:
            value = current_dm
        else:
            value = latest_dm
        series.append(
            {
                "date": day.isoformat(),
                "yield_tha": value,
                "protein_pct": protein_on(day),
                "forecast": is_forecast,
            }
        )

    year_obs_dm = (
        current_dm
        if latest_obs_day.year == year
        or (last_cut_day is not None and last_cut_day.year == year)
        else None
    )
    aufwuchs = (
        round(max(0.0, year_obs_dm - base), 1)
        if year_obs_dm is not None and base is not None
        else None
    )
    harvested = round(sum(c["yield_tha"] for c in year_cuts if c["yield_tha"] is not None), 1)
    year_total = round(harvested + (aufwuchs or 0.0), 1) if (aufwuchs is not None or harvested) else None

    yields = [c["yield_tha"] for c in year_cuts if c["yield_tha"] is not None]
    proteins = [c["protein_pct"] for c in year_cuts]
    prev_yields = [c["yield_tha"] for c in prev_cuts if c["yield_tha"] is not None]
    prev_proteins = [c["protein_pct"] for c in prev_cuts]

    def summary(cuts: list[dict], total: float | None, average_yield: float | None, average_protein: float | None) -> dict:
        return {
            "cuts_count": len(cuts),
            "yield_total_tha": round(total, 1) if total is not None else None,
            "harvested_tha": round(sum(c["yield_tha"] for c in cuts if c["yield_tha"] is not None), 1),
            "avg_yield_tha": round(average_yield, 1) if average_yield is not None else None,
            "avg_protein_pct": round(average_protein, 1) if average_protein is not None else None,
        }

    current_protein = protein_on(today)
    in_growing_season = bool(
        season_start_day is not None
        and season_start_day <= today
        and today <= date(year, 11, 1)
        and today >= date(year, 2, 15)
    )
    if not in_growing_season:
        state = "winter"
    elif current_protein > WINDOW_HIGH:
        state = "early"
    elif current_protein < WINDOW_LOW:
        state = "late"
    else:
        state = "optimal"
    days_to_window: int | None = None
    if state == "early":
        gdd_needed = (current_protein - WINDOW_HIGH) / PROTEIN_SLOPE
        daily = wx.avg_gdd_last(today)
        days_to_window = max(1, int(round(gdd_needed / daily))) if daily > 0.5 else None

    age = (today - latest_obs_day).days
    if age > 21:
        flags.append("stale_grassland")
    if season_start_day is None and in_growing_season:
        flags.append("season_start_unknown")

    current = {
        "date": latest_obs_day.isoformat(),
        "age_days": age,
        "yield_tha": current_dm,
        "aufwuchs_tha": aufwuchs,
        "protein_pct": current_protein,
        "last_cut_date": last_cut_day.isoformat() if last_cut_day else None,
        "days_since_cut": (today - last_cut_day).days if last_cut_day else None,
        "gdd_since_cut": round(wx.gdd_since(reset_before(today, inclusive=True), today), 1),
        "harvest_window": {
            "state": state,
            "label": {
                "early": "Noch jung – Schnitt abwarten",
                "optimal": "Schnittfenster offen",
                "late": "Überständig",
                "winter": "Wintersaison",
                "unknown": "Unbekannt",
            }[state],
            "text": WINDOW_TEXT[state],
            "protein_pct": current_protein,
            "low_pct": WINDOW_LOW,
            "high_pct": WINDOW_HIGH,
            "target_pct": TARGET_PROTEIN,
            "days_to_window": days_to_window,
        },
    }

    return {
        "available": True,
        "today": today.isoformat(),
        "season_start": seasons.get(year),
        "seasons": [
            {"year": y, **(seasons[y] or {"date": None, "source": None})}
            for y in sorted(seasons)
            if seasons[y]
        ],
        "current": current,
        "year": {
            "year": year,
            "yield_total_tha": year_total,
            "harvested_tha": harvested,
            "current_growth_tha": aufwuchs,
            "cuts_count": len(year_cuts),
            "avg_yield_tha": round(sum(yields) / len(yields), 1) if yields else None,
            "avg_protein_pct": round(sum(proteins) / len(proteins), 1) if proteins else None,
        },
        "previous_year": summary(
            prev_cuts,
            sum(prev_yields) if prev_yields else None,
            sum(prev_yields) / len(prev_yields) if prev_yields else None,
            sum(prev_proteins) / len(prev_proteins) if prev_proteins else None,
        ),
        "cuts": [{**c, "date": c["date"].isoformat()} for c in cut_rows],
        "series": series,
        "flags": flags,
        "model": "ndvi_gdd_heuristic",
    }


def cut_summary(payload: dict | None) -> dict | None:
    """Kurzfassung fuer die Felder-Uebersicht."""
    if not payload or not payload.get("available"):
        return None
    current = payload.get("current") or {}
    year = payload.get("year") or {}
    return {
        "yield_tha": current.get("yield_tha"),
        "aufwuchs_tha": current.get("aufwuchs_tha"),
        "protein_pct": current.get("protein_pct"),
        "year_total_tha": year.get("yield_total_tha"),
        "cuts_count": year.get("cuts_count"),
        "window_state": (current.get("harvest_window") or {}).get("state"),
        "window_label": (current.get("harvest_window") or {}).get("label"),
    }
