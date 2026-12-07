"""FilterSpec: what the filter LLM must return. Same fields as /permits filters
plus chat-only fields (intent, place, group_by, rank_by)."""

import json
from typing import Literal

from pydantic import ValidationError

from api.filters import PermitFilters

Intent = Literal["show_on_map", "compare", "explain_zone", "out_of_scope"]
GroupBy = Literal[
    "neighborhood", "community", "zone_family", "zone_code", "year", "approval_type", "processing_code", "project_kind"
]
RankBy = Literal["n", "n_stalled", "pct_stalled", "median_days_to_issue"]


class FilterSpec(PermitFilters):
    intent: Intent = "show_on_map"
    place: str | None = None
    group_by: GroupBy | None = None
    rank_by: RankBy = "n"

    def filters(self) -> PermitFilters:
        """Just the map/query filters (drops chat-only fields)."""
        return PermitFilters(**self.model_dump(include=set(PermitFilters.model_fields)))


class SpecParseError(ValueError):
    pass


def parse_spec(text: str) -> FilterSpec:
    """Parse the model's reply into a FilterSpec. Tolerates prose or ``` fences
    around the JSON object; anything else is a SpecParseError with a message
    suitable for sending back to the model."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise SpecParseError("Reply contained no JSON object.")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as e:
        raise SpecParseError(f"Invalid JSON: {e}") from e
    if not isinstance(data, dict):
        raise SpecParseError("Top-level JSON must be an object.")
    data.pop("bbox", None)  # areas come from `place`, never raw coordinates
    try:
        return FilterSpec.model_validate(data)
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors())
        raise SpecParseError(f"Schema validation failed: {problems}") from e
