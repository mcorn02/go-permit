"""FastAPI app: permits, zoning and stats over data/permits.duckdb (read-only)."""

import json
from functools import lru_cache
from typing import Annotated

import duckdb
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from api.chat.config import ChatConfig
from api.chat.places import make_geocoder
from api.chat.service import ChatLogger, ChatService
from api.db import get_cursor, rows
from api.filters import PermitFilters, where_clause
from api.locations import find_areas, find_zone
from api.stats import compute_stats

MAX_PERMITS = 5000

app = FastAPI(title="San Diego Permit Map API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",  # local only, any dev port
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

Cursor = Annotated[duckdb.DuckDBPyConnection, Depends(get_cursor)]
Filters = Annotated[PermitFilters, Query()]

# Properties sent with each map point (the popup fetches the full record).
POINT_PROPS = [
    "approval_id",
    "project_id",
    "approval_type",
    "status_group",
    "is_adu",
    "approval_create_date",
    "approval_issue_date",
    "days_to_issue",
    "zone_code",
    "zone_family",
]


def _parse_bbox(bbox: str) -> tuple[float, float, float, float]:
    try:
        bb = PermitFilters(bbox=bbox).bbox_tuple()
    except ValueError as e:
        raise HTTPException(422, f"invalid bbox: {e}") from e
    assert bb is not None
    return bb


@app.get("/health")
def health(cur: Cursor) -> dict:
    n = cur.execute("SELECT count(*) FROM permits").fetchone()[0]
    return {"ok": True, "permits": n}


@app.get("/permits")
def list_permits(
    cur: Cursor,
    filters: Filters,
) -> dict:
    where, params = where_clause(filters)
    where = f"{where} AND geom IS NOT NULL" if where else "WHERE geom IS NOT NULL"
    total = cur.execute(f"SELECT count(*) FROM permits {where}", params).fetchone()[0]
    recs = rows(
        cur,
        f"""SELECT {", ".join(POINT_PROPS)}, lng, lat FROM permits {where}
            ORDER BY hash(approval_id) LIMIT ?  -- stable pseudo-random sample, so a truncated view stays representative""",
        [*params, MAX_PERMITS],
    )
    features = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [r.pop("lng"), r.pop("lat")]},
            "properties": r,
        }
        for r in recs
    ]
    return {
        "type": "FeatureCollection",
        "features": features,
        "total": total,
        "truncated": total > len(features),
    }


@app.get("/permits/{approval_id}")
def get_permit(approval_id: str, cur: Cursor) -> dict:
    recs = rows(cur, "SELECT * EXCLUDE (geom) FROM permits WHERE approval_id = ?", [approval_id])
    if not recs:
        raise HTTPException(404, "permit not found")
    return recs[0]


@app.get("/zoning")
def zoning(cur: Cursor, bbox: Annotated[str, Query(description="minLng,minLat,maxLng,maxLat")]) -> dict:
    a, b, c, d = _parse_bbox(bbox)
    recs = rows(
        cur,
        """SELECT zone_id, zone_code, zone_family, ST_AsGeoJSON(geom_simple) AS g
           FROM zoning WHERE ST_Intersects(geom_simple, ST_MakeEnvelope(?, ?, ?, ?))""",
        [a, b, c, d],
    )
    return {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "geometry": json.loads(r.pop("g")), "properties": r} for r in recs],
    }


@app.get("/zone-at")
def zone_at(
    cur: Cursor,
    lat: Annotated[float, Query(ge=32.0, le=34.0)],
    lng: Annotated[float, Query(ge=-118.0, le=-116.0)],
) -> dict:
    zone = find_zone(cur, lng, lat)
    if zone is None:
        raise HTTPException(404, "no zoning at this location (outside City zoning, e.g. Port tidelands)")
    return {
        **zone,
        **find_areas(cur, lng, lat),
        "stats": compute_stats(cur, PermitFilters(zone_code=[zone["zone_code"]])),
        "adu_stats": compute_stats(cur, PermitFilters(zone_code=[zone["zone_code"]], is_adu=True)),
    }


@app.get("/stats")
def stats(cur: Cursor, filters: Filters) -> dict:
    return compute_stats(cur, filters)


@app.get("/filters/options")
def filter_options(cur: Cursor) -> dict:
    def distinct(col: str) -> list:
        return [
            r[0]
            for r in cur.execute(
                f"SELECT {col} FROM permits WHERE {col} IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC"
            ).fetchall()
        ]

    lo, hi, as_of = cur.execute(
        "SELECT min(approval_create_date), max(approval_create_date), any_value(data_as_of) FROM permits"
    ).fetchone()
    return {
        "approval_type": distinct("approval_type"),
        "project_kind": distinct("project_kind"),
        "processing_code": distinct("processing_code"),
        "status_group": ["issued", "in_progress", "stalled_or_expired"],
        "zone_family": distinct("zone_family"),
        "zone_code": sorted(distinct("zone_code")),
        "neighborhood": sorted(distinct("neighborhood")),
        "community": sorted(distinct("community")),
        "date_fields": ["approval_create_date", "approval_issue_date", "project_create_date"],
        "date_range": {"min": lo, "max": hi},
        "data_as_of": as_of,
    }


# ---- chat ------------------------------------------------------------------


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    current_filters: dict | None = None


@lru_cache(maxsize=1)
def get_chat_service() -> ChatService:
    """Built on first use (importing LiteLLM is slow). Tests override this."""
    from api.chat.llm import RouterClient

    cfg = ChatConfig()
    return ChatService(RouterClient(cfg), make_geocoder(cfg.geocoder), ChatLogger(cfg.log_dir))


@app.post("/chat")
def chat(req: ChatRequest, cur: Cursor, service: Annotated[ChatService, Depends(get_chat_service)]) -> dict:
    return service.handle(cur, req.message, req.current_filters)
