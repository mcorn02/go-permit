"""Where things are: point -> zone and named areas, area names -> filters,
and plain-English zone labels. Uses the same join rule as the pipeline."""

import re

import duckdb

from api.db import rows
from pipeline.build import ZONE_NEAREST_MAX_DEG

# San Diego Municipal Code base zones, by family (the letters before the first dash).
ZONE_FAMILY_LABELS = {
    "RS": "single-family residential",
    "RM": "multi-family residential",
    "RX": "small-lot residential",
    "RT": "townhouse residential",
    "RE": "residential estate",
    "RMX": "residential mixed-use",
    "EMX": "employment mixed-use",
    "CC": "community commercial",
    "CN": "neighborhood commercial",
    "CO": "office commercial",
    "CR": "regional commercial",
    "CV": "visitor commercial",
    "CP": "commercial parking",
    "IL": "light industrial",
    "IH": "heavy industrial",
    "IP": "industrial park",
    "IS": "small-lot industrial",
    "IBT": "industrial",
    "AR": "agricultural-residential",
    "AG": "agricultural",
    "OP": "open space (park)",
    "OC": "open space (conservation)",
    "OR": "open space (residential)",
    "OF": "open space (floodplain)",
    "CCPD": "Downtown planned district",
    "CVPD": "Carmel Valley planned district",
    "CUPD": "Central Urbanized planned district",
    "LJPD": "La Jolla planned district",
    "LJSPD": "La Jolla Shores planned district",
    "GQPD": "Gaslamp Quarter planned district",
    "MBPD": "Mission Beach planned district",
    "MPD": "Marina planned district",
    "CSPD": "Cass Street planned district",
    "UNZONED": "unzoned",
}


def zone_label(zone_family: str | None) -> str | None:
    if not zone_family:
        return None
    if zone_family in ZONE_FAMILY_LABELS:
        return ZONE_FAMILY_LABELS[zone_family]
    if zone_family.startswith("OT"):
        return "Old Town planned district"
    if zone_family.endswith("PD"):
        return "planned district"
    return None


def find_zone(cur: duckdb.DuckDBPyConnection, lng: float, lat: float) -> dict | None:
    """Containing polygon (smallest wins), else nearest within ~50 m, else None."""
    recs = rows(
        cur,
        """SELECT zone_code, zone_family,
                  CASE WHEN ST_Intersects(geom, ST_Point(?, ?)) THEN 'contains' ELSE 'nearest' END AS match
           FROM zoning
           WHERE ST_DWithin(geom, ST_Point(?, ?), ?)
           ORDER BY ST_Intersects(geom, ST_Point(?, ?)) DESC, ST_Distance(geom, ST_Point(?, ?)), area_deg2
           LIMIT 1""",
        [lng, lat, lng, lat, ZONE_NEAREST_MAX_DEG, lng, lat, lng, lat],
    )
    if not recs:
        return None
    return {**recs[0], "zone_label": zone_label(recs[0]["zone_family"])}


def find_areas(cur: duckdb.DuckDBPyConnection, lng: float, lat: float) -> dict:
    """{'neighborhood': ..., 'community': ...} for a point (None where outside)."""
    recs = rows(
        cur,
        """SELECT kind, name FROM areas
           WHERE ST_DWithin(geom, ST_Point(?, ?), ?)
           QUALIFY row_number() OVER (
               PARTITION BY kind
               ORDER BY ST_Intersects(geom, ST_Point(?, ?)) DESC, ST_Distance(geom, ST_Point(?, ?)), area_deg2) = 1""",
        [lng, lat, ZONE_NEAREST_MAX_DEG, lng, lat, lng, lat],
    )
    found = {r["kind"]: r["name"] for r in recs}
    return {"neighborhood": found.get("neighborhood"), "community": found.get("community")}


# Local nicknames that don't match an official name. (kind, official name)
AREA_ALIASES = {
    "pb": ("neighborhood", "Pacific Beach"),
    "ob": ("neighborhood", "Ocean Beach"),
    "utc": ("neighborhood", "University City"),
    "point loma": ("community", "Peninsula"),
    "gaslamp quarter": ("neighborhood", "Gaslamp"),
}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", s.lower()).split(",")[0].strip()


def _squash(s: str) -> str:
    return re.sub(r"\s+", " ", s)


def match_area(cur: duckdb.DuckDBPyConnection, query: str) -> dict | None:
    """Match a place name to City areas. Exact neighborhood, then exact community,
    then every community / neighborhood whose name contains the query
    ("Clairemont" -> Clairemont Mesa, "Mid-City" -> its four communities).
    Returns {'kind', 'names', 'bbox'} or None (then it's treated as an address)."""
    q = _squash(_norm(query))
    if q in AREA_ALIASES:
        kind, name = AREA_ALIASES[q]
        return _with_bbox(cur, kind, [name])
    if len(q) < 3:
        return None
    names = rows(cur, "SELECT DISTINCT kind, name FROM areas ORDER BY kind, name")
    by_kind: dict[str, list[str]] = {"neighborhood": [], "community": []}
    for r in names:
        by_kind[r["kind"]].append(r["name"])

    def norm_name(n: str) -> str:
        return _squash(_norm(n.replace("(", " ").replace(")", " ")))

    for kind in ("neighborhood", "community"):
        exact = [n for n in by_kind[kind] if norm_name(n) == q or _squash(_norm(n.split(" (")[0])) == q]
        if exact:
            return _with_bbox(cur, kind, exact[:1])
    pattern = re.compile(rf"\b{re.escape(q)}\b")
    for kind in ("community", "neighborhood"):
        hits = [n for n in by_kind[kind] if pattern.search(norm_name(n))]
        if hits:
            return _with_bbox(cur, kind, hits)
    return None


def _with_bbox(cur: duckdb.DuckDBPyConnection, kind: str, names: list[str]) -> dict:
    marks = ", ".join("?" for _ in names)
    bbox = cur.execute(
        f"""SELECT min(ST_XMin(geom)), min(ST_YMin(geom)), max(ST_XMax(geom)), max(ST_YMax(geom))
            FROM areas WHERE kind = ? AND name IN ({marks})""",
        [kind, *names],
    ).fetchone()
    return {"kind": kind, "names": names, "bbox": list(bbox)}
