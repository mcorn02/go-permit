"""Turn a place string into an area (bbox) or a point.

1. Known neighborhood/community names -> approximate bounding boxes (small
   lookup table; replace with community-plan polygons later).
2. Otherwise treat it as an address and geocode it through a swappable
   `Geocoder` (default: OpenStreetMap Nominatim, free, 1 request/second).
"""

import re
import threading
import time
from dataclasses import dataclass
from typing import Protocol

import httpx

# minLng, minLat, maxLng, maxLat; rough boxes, good enough to frame the map.
NEIGHBORHOODS: dict[str, tuple[float, float, float, float]] = {
    "downtown": (-117.175, 32.705, -117.145, 32.728),
    "north park": (-117.145, 32.735, -117.115, 32.765),
    "hillcrest": (-117.175, 32.740, -117.150, 32.760),
    "mission hills": (-117.190, 32.745, -117.170, 32.760),
    "university heights": (-117.155, 32.750, -117.130, 32.765),
    "normal heights": (-117.125, 32.755, -117.100, 32.770),
    "kensington": (-117.110, 32.755, -117.075, 32.775),
    "city heights": (-117.115, 32.730, -117.075, 32.765),
    "golden hill": (-117.145, 32.708, -117.125, 32.725),
    "barrio logan": (-117.150, 32.690, -117.130, 32.705),
    "southeastern san diego": (-117.125, 32.680, -117.060, 32.725),
    "encanto": (-117.090, 32.695, -117.040, 32.725),
    "college area": (-117.085, 32.755, -117.040, 32.785),
    "mission valley": (-117.190, 32.755, -117.100, 32.785),
    "linda vista": (-117.190, 32.765, -117.150, 32.800),
    "clairemont": (-117.215, 32.795, -117.160, 32.855),
    "pacific beach": (-117.260, 32.785, -117.220, 32.815),
    "mission beach": (-117.260, 32.765, -117.245, 32.795),
    "ocean beach": (-117.260, 32.735, -117.235, 32.760),
    "point loma": (-117.255, 32.680, -117.205, 32.760),
    "la jolla": (-117.285, 32.795, -117.230, 32.880),
    "mira mesa": (-117.175, 32.895, -117.110, 32.935),
    "rancho bernardo": (-117.100, 33.000, -117.040, 33.060),
    "san ysidro": (-117.060, 32.540, -117.020, 32.570),
}
CITY_BBOX = (-117.33, 32.52, -116.90, 33.12)


@dataclass
class Place:
    query: str
    kind: str  # "neighborhood" | "address" | "unresolved"
    name: str | None = None
    bbox: tuple[float, float, float, float] | None = None
    point: tuple[float, float] | None = None  # (lng, lat)


class Geocoder(Protocol):
    def geocode(self, query: str) -> tuple[float, float, str] | None:
        """Return (lng, lat, display_name) or None."""
        ...


class NullGeocoder:
    def geocode(self, query: str) -> tuple[float, float, str] | None:
        return None


class NominatimGeocoder:
    """OpenStreetMap Nominatim. Policy: identify the app, max 1 request/second, cache."""

    URL = "https://nominatim.openstreetmap.org/search"
    USER_AGENT = "go-permit-mvp/0.1 (local development)"

    def __init__(self, timeout: float = 8.0):
        self.timeout = timeout
        self._cache: dict[str, tuple[float, float, str] | None] = {}
        self._lock = threading.Lock()
        self._last = 0.0

    def geocode(self, query: str) -> tuple[float, float, str] | None:
        q = query if re.search(r"san diego", query, re.I) else f"{query}, San Diego, CA"
        with self._lock:
            if q in self._cache:
                return self._cache[q]
            wait = 1.0 - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                r = httpx.get(
                    self.URL,
                    params={
                        "q": q,
                        "format": "json",
                        "limit": 1,
                        "countrycodes": "us",
                        "viewbox": ",".join(str(v) for v in (CITY_BBOX[0], CITY_BBOX[3], CITY_BBOX[2], CITY_BBOX[1])),
                        "bounded": 1,
                    },
                    headers={"User-Agent": self.USER_AGENT},
                    timeout=self.timeout,
                )
                r.raise_for_status()
                hits = r.json()
                result = (
                    (float(hits[0]["lon"]), float(hits[0]["lat"]), hits[0].get("display_name", q)) if hits else None
                )
            except (httpx.HTTPError, ValueError, KeyError, IndexError):
                return None  # don't cache transient failures
            self._cache[q] = result
            return result


def make_geocoder(kind: str) -> Geocoder:
    return NominatimGeocoder() if kind == "nominatim" else NullGeocoder()


def _norm(s: str) -> str:
    return re.sub(r"[^a-z ]", "", s.lower()).strip()


def resolve_place(query: str, geocoder: Geocoder) -> Place:
    norm = _norm(query)
    for name, bbox in NEIGHBORHOODS.items():
        if norm == name or norm.startswith(name) or name in norm.split(",")[0]:
            return Place(query=query, kind="neighborhood", name=name.title(), bbox=bbox)
    hit = geocoder.geocode(query)
    if hit:
        lng, lat, label = hit
        return Place(query=query, kind="address", name=label, point=(lng, lat))
    return Place(query=query, kind="unresolved")
