"""Point -> zone, using the same rule as the pipeline's zone join."""

import duckdb

from api.db import rows
from pipeline.build import ZONE_NEAREST_MAX_DEG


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
    return recs[0] if recs else None
