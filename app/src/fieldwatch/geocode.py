from __future__ import annotations

from dataclasses import dataclass
from functools import partial

from .http import get_json

PHOTON_URL = "https://photon.komoot.io/api/"
_search_get = partial(get_json, retries=2)


@dataclass(frozen=True)
class Place:
    label: str
    lon: float
    lat: float


def search(query: str, *, limit: int = 1, fetch=None) -> Place | None:
    q = query.strip()
    if not q:
        return None
    fetch = fetch or _search_get
    payload = fetch(PHOTON_URL, {"q": q, "limit": limit, "lang": "de"})
    features = payload.get("features") or []
    if not features:
        return None
    feature = features[0]
    lon, lat = feature["geometry"]["coordinates"][:2]
    props = feature.get("properties") or {}
    parts = [props.get("name"), props.get("street"), props.get("city"), props.get("postcode")]
    # Photon liefert oft name == city — Dubletten rausfiltern.
    seen: set[str] = set()
    unique = []
    for part in parts:
        text = str(part) if part else ""
        if text and text.lower() not in seen:
            seen.add(text.lower())
            unique.append(text)
    label = ", ".join(unique) or q
    return Place(label=label, lon=float(lon), lat=float(lat))
