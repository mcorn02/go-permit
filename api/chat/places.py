"""Turn a place string into City areas or a point.

1. Neighborhood / community planning area names (and a few nicknames) are
   matched against the City's boundary polygons (`areas` table).
2. Otherwise treat it as an address and geocode it through a swappable
   `Geocoder` (default: OpenStreetMap Nominatim, free, 1 request/second).
"""

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Protocol

import duckdb
import httpx

from api.locations import match_area

CITY_BBOX = (-117.33, 32.52, -116.90, 33.12)


@dataclass
class Place:
    query: str
    kind: str  # "neighborhood" | "community" | "address" | "unresolved"
    name: str | None = None  # display name (area names joined, or the geocoder's label)
    areas: list[str] = field(default_factory=list)  # matched area names, for filtering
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


def resolve_place(cur: duckdb.DuckDBPyConnection, query: str, geocoder: Geocoder) -> Place:
    area = match_area(cur, query)
    if area:
        return Place(
            query=query,
            kind=area["kind"],
            name=", ".join(area["names"]),
            areas=area["names"],
            bbox=tuple(area["bbox"]),
        )
    hit = geocoder.geocode(query)
    if hit:
        lng, lat, label = hit
        return Place(query=query, kind="address", name=label, point=(lng, lat))
    return Place(query=query, kind="unresolved")
