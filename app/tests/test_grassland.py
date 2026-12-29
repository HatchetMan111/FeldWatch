from datetime import date, timedelta

import pytest

from fieldwatch.grassland import (
    biomass_tha,
    compute_grassland,
    cut_summary,
    detect_cut_dates,
    protein_pct,
)

TEMP_BY_MONTH = {1: 2, 2: 4, 3: 8, 4: 12, 5: 16, 6: 20, 7: 22, 8: 21, 9: 16, 10: 11, 11: 6, 12: 3}


def weather(start: date, end: date) -> list[dict]:
    rows = []
    day = start
    while day <= end:
        t = TEMP_BY_MONTH[day.month]
        rows.append(
            {
                "date": day.isoformat(),
                "t_min_c": t - 2,
                "t_max_c": t + 2,
                "precip_mm": 0.0,
                "eto_mm": 2.0,
            }
        )
        day += timedelta(days=1)
    return rows


def ndvi_on(day: date) -> float:
    m = day.month
    if m <= 2:
        return 0.56
    if m == 3:
        return round(min(0.66, 0.56 + 0.004 * day.day), 2)
    if m == 4:
        return round(min(0.78, 0.62 + 0.006 * day.day), 2)
    if m == 5:
        return 0.80 if day.day < 20 else (0.38 if day.day < 27 else 0.45)
    if m == 6:
        return round(min(0.78, 0.45 + 0.014 * day.day), 2)
    if m == 7:
        return 0.80 if day.day < 15 else (0.40 if day.day < 22 else 0.48)
    if m == 8:
        return round(min(0.78, 0.48 + 0.012 * day.day), 2)
    if m == 9:
        return 0.78 if day.day < 15 else (0.42 if day.day < 22 else 0.50)
    if m == 10:
        return round(min(0.65, 0.50 + 0.005 * day.day), 2)
    return 0.55


def season_observations(start: date, end: date) -> list[dict]:
    rows = []
    day = start
    while day <= end:
        rows.append({"date": day.isoformat(), "median_ndvi": ndvi_on(day)})
        day += timedelta(days=7)
    return rows


def test_biomass_is_monotonic_and_bounded():
    values = [biomass_tha(v) for v in (0.1, 0.2, 0.4, 0.6, 0.8, 0.95)]
    assert values[0] == 0.0
    assert values == sorted(values)
    assert values[-1] <= 7.5
    assert biomass_tha(None) is None


def test_protein_declines_with_gdd_and_clamps():
    young = protein_pct(0)
    mid = protein_pct(400)
    old = protein_pct(1200)
    assert young > mid > old
    assert young == 24.0
    assert old == 10.0


def test_detect_cuts_finds_strong_drops_only():
    obs = [
        {"date": "2026-05-10", "median_ndvi": 0.80},
        {"date": "2026-05-15", "median_ndvi": 0.40},
        {"date": "2026-05-20", "median_ndvi": 0.42},
        {"date": "2026-06-10", "median_ndvi": 0.75},
        {"date": "2026-06-15", "median_ndvi": 0.69},  # kleiner Abfall: keine Mahd
        {"date": "2026-07-20", "median_ndvi": 0.35},  # Luecke > 21 Tage: ignorieren
    ]
    cuts = detect_cut_dates(obs)
    assert len(cuts) == 1
    assert cuts[0]["date"] == date(2026, 5, 12)
    assert cuts[0]["drop"] == pytest.approx(0.40)


def test_compute_grassland_season_payload():
    obs = season_observations(date(2026, 1, 1), date(2026, 12, 20))
    detected = detect_cut_dates(obs)
    cuts = [
        {"id": i + 1, "date": c["date"].isoformat(), "source": "auto", "confirmed": False}
        for i, c in enumerate(detected)
    ]
    payload = compute_grassland(
        observations=obs,
        weather=weather(date(2025, 12, 1), date(2027, 1, 5)),
        cuts=cuts,
        today=date(2026, 10, 20),
        forecast_days=7,
    )
    assert payload["available"] is True
    assert payload["season_start"]["source"] == "ndvi"
    assert payload["season_start"]["date"].startswith("2026-03")
    assert len(payload["cuts"]) == 3
    for cut in payload["cuts"]:
        assert cut["yield_tha"] > 2
        assert 10 <= cut["protein_pct"] <= 24
    assert payload["year"]["cuts_count"] == 3
    assert payload["year"]["yield_total_tha"] > payload["year"]["harvested_tha"]
    assert payload["current"]["yield_tha"] > 0
    assert payload["current"]["aufwuchs_tha"] > 0
    assert payload["current"]["last_cut_date"].startswith("2026-09")
    assert payload["current"]["harvest_window"]["state"] in {"early", "optimal", "late"}
    # 7 Tage Fortschreibung am Ende der Reihe
    assert payload["series"][-1]["forecast"] is True
    assert sum(1 for p in payload["series"] if p["forecast"]) == 7
    assert payload["flags"] == []


def test_compute_grassland_without_weather_still_works():
    obs = season_observations(date(2026, 1, 1), date(2026, 10, 20))
    payload = compute_grassland(observations=obs, weather=[], cuts=[], today=date(2026, 10, 20))
    assert payload["available"] is True
    assert "weather_missing" in payload["flags"]
    assert payload["current"]["yield_tha"] > 0


def test_compute_grassland_no_observations():
    payload = compute_grassland(observations=[], weather=[], cuts=[], today=date(2026, 10, 20))
    assert payload["available"] is False
    assert payload["reason"] == "not_analysed"


def test_manual_cut_sets_protein_and_yield():
    obs = [
        {"date": "2026-05-01", "median_ndvi": 0.78},
        {"date": "2026-05-10", "median_ndvi": 0.79},
        {"date": "2026-05-15", "median_ndvi": 0.40},
        {"date": "2026-05-25", "median_ndvi": 0.60},
    ]
    payload = compute_grassland(
        observations=obs,
        weather=weather(date(2026, 3, 1), date(2026, 6, 5)),
        cuts=[{"id": 7, "date": "2026-05-11", "source": "manual", "confirmed": True}],
        today=date(2026, 5, 25),
    )
    assert len(payload["cuts"]) == 1
    cut = payload["cuts"][0]
    assert cut["date"] == "2026-05-11"
    assert cut["yield_tha"] == pytest.approx(4.2, abs=0.3)
    assert cut["estimated"] is False
    assert 10 <= cut["protein_pct"] <= 24
    assert payload["current"]["last_cut_date"] == "2026-05-11"


def test_cut_summary_extracts_overview_fields():
    payload = {
        "available": True,
        "current": {
            "yield_tha": 3.2,
            "aufwuchs_tha": 1.1,
            "protein_pct": 18.5,
            "harvest_window": {"state": "optimal", "label": "Schnittfenster"},
        },
        "year": {"yield_total_tha": 9.4, "cuts_count": 3},
    }
    summary = cut_summary(payload)
    assert summary["yield_tha"] == 3.2
    assert summary["year_total_tha"] == 9.4
    assert summary["cuts_count"] == 3
    assert summary["window_label"] == "Schnittfenster"
    assert cut_summary(None) is None
    assert cut_summary({"available": False}) is None


def test_manual_cut_after_latest_observation_not_double_counted():
    obs = [
        {"date": "2026-05-01", "median_ndvi": 0.74},
        {"date": "2026-05-10", "median_ndvi": 0.80},
    ]
    payload = compute_grassland(
        observations=obs,
        weather=weather(date(2026, 3, 1), date(2026, 6, 5)),
        cuts=[{"id": 1, "date": "2026-05-12", "source": "manual", "confirmed": True}],
        today=date(2026, 5, 13),
        forecast_days=3,
    )
    assert payload["current"]["aufwuchs_tha"] == 0.0
    assert payload["current"]["yield_tha"] < biomass_tha(0.80) - 0.5
    assert payload["year"]["harvested_tha"] == pytest.approx(payload["year"]["yield_total_tha"])
    today_point = next(p for p in payload["series"] if p["date"] == "2026-05-13")
    assert today_point["yield_tha"] == pytest.approx(payload["current"]["yield_tha"])


def test_future_cut_does_not_count_in_current_year():
    obs = [
        {"date": "2026-05-01", "median_ndvi": 0.60},
        {"date": "2026-05-10", "median_ndvi": 0.70},
    ]
    payload = compute_grassland(
        observations=obs,
        weather=weather(date(2026, 3, 1), date(2026, 6, 5)),
        cuts=[{"id": 1, "date": "2026-06-01", "source": "manual", "confirmed": True}],
        today=date(2026, 5, 13),
    )
    assert payload["year"]["cuts_count"] == 0
    assert payload["year"]["harvested_tha"] == 0
    assert payload["current"]["last_cut_date"] is None
