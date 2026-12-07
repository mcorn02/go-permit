"""Filter model shared by /permits, /stats and (later) the chat FilterSpec.

`where_clause` turns filters into a parameterized SQL WHERE over `permits`.
Column names come from fixed code below, never from user input.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

StatusGroup = Literal["issued", "in_progress", "stalled_or_expired"]
ProjectKind = Literal["ministerial", "discretionary"]
DateField = Literal["approval_create_date", "approval_issue_date", "project_create_date"]

# San Diego-ish bounds; a bbox entirely outside this is almost certainly a lat/lng swap.
_LNG_RANGE = (-118.0, -116.0)
_LAT_RANGE = (32.0, 34.0)


class PermitFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bbox: str | None = Field(None, description="minLng,minLat,maxLng,maxLat")
    approval_type: list[str] = []
    is_adu: bool | None = None
    detached: bool | None = Field(None, description="scope text mentions 'detached' (heuristic)")
    project_kind: list[ProjectKind] = []
    processing_code: list[str] = []
    status_group: list[StatusGroup] = []
    zone_code: list[str] = []
    zone_family: list[str] = []
    neighborhood: list[str] = []
    community: list[str] = Field([], description="community planning area")
    date_field: DateField = "approval_create_date"
    date_from: date | None = None
    date_to: date | None = None
    valuation_min: float | None = None
    valuation_max: float | None = None
    include_pre_2024: bool = Field(False, description="include approvals created before 2024")

    @field_validator("bbox")
    @classmethod
    def _check_bbox(cls, v: str | None) -> str | None:
        if v is None:
            return v
        parts = v.split(",")
        if len(parts) != 4:
            raise ValueError("bbox must be minLng,minLat,maxLng,maxLat")
        try:
            min_lng, min_lat, max_lng, max_lat = (float(p) for p in parts)
        except ValueError as e:
            raise ValueError("bbox values must be numbers") from e
        if min_lng >= max_lng or min_lat >= max_lat:
            raise ValueError("bbox min must be less than max")
        if max_lng < _LNG_RANGE[0] or min_lng > _LNG_RANGE[1] or max_lat < _LAT_RANGE[0] or min_lat > _LAT_RANGE[1]:
            raise ValueError("bbox is outside San Diego (lng,lat order?)")
        return v

    def bbox_tuple(self) -> tuple[float, float, float, float] | None:
        if self.bbox is None:
            return None
        a, b, c, d = (float(p) for p in self.bbox.split(","))
        return a, b, c, d


def where_clause(f: PermitFilters, alias: str = "") -> tuple[str, list]:
    """Return ('WHERE ...', params). `alias` prefixes columns, e.g. 'p.'."""
    c = alias
    conds: list[str] = []
    params: list = []

    def in_list(col: str, values: list) -> None:
        if values:
            conds.append(f"{c}{col} IN ({', '.join('?' for _ in values)})")
            params.extend(values)

    if not f.include_pre_2024:
        conds.append(f"NOT {c}pre_2024_cohort")
    if (bb := f.bbox_tuple()) is not None:
        conds.append(f"{c}lng BETWEEN ? AND ? AND {c}lat BETWEEN ? AND ?")
        params.extend([bb[0], bb[2], bb[1], bb[3]])
    in_list("approval_type", f.approval_type)
    in_list("project_kind", f.project_kind)
    in_list("processing_code", f.processing_code)
    in_list("status_group", f.status_group)
    in_list("zone_code", f.zone_code)
    in_list("zone_family", f.zone_family)
    in_list("neighborhood", f.neighborhood)
    in_list("community", f.community)
    if f.is_adu is not None:
        conds.append(f"{c}is_adu = ?")
        params.append(f.is_adu)
    if f.detached is not None:
        conds.append(f"{c}scope_mentions_detached = ?")
        params.append(f.detached)
    # date_field is a Literal, so it is safe to interpolate
    if f.date_from is not None:
        conds.append(f"{c}{f.date_field} >= ?")
        params.append(f.date_from)
    if f.date_to is not None:
        conds.append(f"{c}{f.date_field} <= ?")
        params.append(f.date_to)
    if f.valuation_min is not None:
        conds.append(f"{c}valuation >= ?")
        params.append(f.valuation_min)
    if f.valuation_max is not None:
        conds.append(f"{c}valuation <= ?")
        params.append(f.valuation_max)

    return ("WHERE " + " AND ".join(conds)) if conds else "", params
