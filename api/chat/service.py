"""Chat turn: question -> FilterSpec (LLM) -> query -> answer (LLM, numbers only).

The LLM never answers from memory: call 1 only produces filters, call 2 only
phrases the numbers we computed. Every turn is appended to chat_logs/*.jsonl.
"""

import json
import re
import threading
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from api.chat.llm import LLMClient, LLMResult
from api.chat.places import Geocoder, Place, resolve_place
from api.chat.prompts import ANSWER_PROMPT_VERSION, FILTER_PROMPT_VERSION, load
from api.chat.spec import FilterSpec, SpecParseError, parse_spec
from api.locations import find_areas, find_zone
from api.stats import compute_grouped_stats, compute_stats, top_neighborhoods
from pipeline.rollup import SMALL_SAMPLE

PARSE_FAILED_ANSWER = (
    "Sorry, I couldn't turn that into a search. Try something like "
    "“ADUs issued in 2025 in RS zones” or “how long do ADUs take in North Park?”"
)
LLM_DOWN_ANSWER = "Sorry, the assistant is unavailable right now. The map and filters still work."
POINT_BOX_DEG = 0.004  # ~400 m box to frame a geocoded address on the map


def _numbers_in(obj) -> set[float]:
    found: set[float] = set()
    if isinstance(obj, bool) or obj is None:
        return found
    if isinstance(obj, int | float):
        found |= {float(obj), float(round(obj)), float(round(obj, 1))}
    elif isinstance(obj, str):
        found |= {float(m.replace(",", "")) for m in re.findall(r"\d[\d,]*\.?\d*", obj)}
    elif isinstance(obj, dict):
        for v in obj.values():
            found |= _numbers_in(v)
    elif isinstance(obj, list | tuple):
        for v in obj:
            found |= _numbers_in(v)
    return found


def unverified_numbers(answer: str, context: dict) -> list[float]:
    """Numbers in the answer that appear nowhere in the context it was given.
    Small integers (<= 31) are skipped: they are mostly dates or counts of things
    named in the question. A cheap eval signal, logged rather than enforced."""
    known = _numbers_in(context)
    out = []
    for m in re.findall(r"\d[\d,]*\.?\d*(?!\d|st|nd|rd|th)", answer):  # skip ordinals like 75th
        n = float(m.replace(",", "").rstrip("."))
        if n > 31 and n not in known:
            out.append(n)
    return out


def _scope_text(f) -> str:
    if f.include_pre_2024 and f.date_field == "approval_issue_date" and (f.date_from or f.date_to):
        return "Every project with a permit issued in the date range, no matter when the project was created."
    if f.include_pre_2024:
        return "All projects in the data, including ones created before 2024."
    return "Only projects created in 2024 or later (the app's default scope)."


_SHARE_KEYS = ("pct_issued", "pct_stalled")


def _without_shares(d: dict) -> dict:
    return {k: v for k, v in d.items() if k not in _SHARE_KEYS}


def build_answer_context(cur, spec, filters, place, zone, stats, groups) -> dict:
    """Everything the answer model may use, shaped so it is hard to misread."""
    status_filtered = bool(filters.status_group)
    shares = _without_shares if status_filtered else (lambda d: d)
    context: dict = {
        "intent": spec.intent,
        "filters": filters.model_dump(exclude_defaults=True, exclude={"bbox", "include_pre_2024"}),
        "scope": _scope_text(filters),
        "totals": {
            "projects": shares(stats["projects"]),
            "approvals": shares(stats["approvals"]),
            "small_sample": stats["small_sample"],
        },
        "by_creation_year": [{"created_year": y["year"], "projects": shares(y["projects"])} for y in stats["by_year"]],
        "data_as_of": stats["data_as_of"],
    }
    if status_filtered:
        context["status_note"] = (
            f"Every match already has status {', '.join(filters.status_group)}, so issued/stalled shares "
            "are left out: they would be 100% or 0% by definition."
        )
    if place:
        context["place"] = {"asked": place.query, "matched_as": place.kind, "name": place.name}
    if zone:
        context["location"] = zone  # zone code + plain label + neighborhood + community
    if groups:
        context["groups"] = {**groups, "groups": [shares(g) for g in groups["groups"]]}
    if not place and stats["projects"]["n"]:
        context["top_neighborhoods"] = top_neighborhoods(cur, filters)
    return context


class ChatLogger:
    def __init__(self, log_dir: Path):
        self.log_dir = log_dir
        self._lock = threading.Lock()

    def write(self, record: dict) -> None:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        path = self.log_dir / f"chat_{datetime.now(UTC):%Y-%m-%d}.jsonl"
        line = json.dumps(record, default=str)
        with self._lock, open(path, "a") as fh:
            fh.write(line + "\n")


def _call_meta(r: LLMResult) -> dict:
    return {"model": r.model, "fallback_used": r.fallback_used, "latency_ms": r.latency_ms, "usage": r.usage}


def _stats_summary(stats: dict | None) -> dict | None:
    if not stats:
        return None
    return {
        "projects": stats["projects"],
        "approvals_n": stats["approvals"]["n"],
        "small_sample": stats["small_sample"],
    }


class ChatService:
    def __init__(self, llm: LLMClient, geocoder: Geocoder, logger: ChatLogger):
        self.llm = llm
        self.geocoder = geocoder
        self.logger = logger

    # ---- step 1: question -> FilterSpec ------------------------------------

    def _filter_prompt(self, cur: duckdb.DuckDBPyConnection, current: dict | None) -> str:
        def distinct(col: str, limit: int = 60) -> list[str]:
            q = f"SELECT {col} FROM permits WHERE {col} IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC LIMIT {limit}"
            return [r[0] for r in cur.execute(q).fetchall()]

        as_of = cur.execute("SELECT any_value(data_as_of) FROM permits").fetchone()[0]
        return load(
            FILTER_PROMPT_VERSION,
            PROCESSING_CODES=json.dumps(distinct("processing_code")),
            ZONE_FAMILIES=json.dumps(distinct("zone_family")),
            APPROVAL_TYPES=json.dumps(distinct("approval_type", 40)),
            CURRENT_FILTERS=json.dumps(current or {}),
            DATA_AS_OF=str(as_of),
        )

    def _extract_spec(self, cur, message: str, current: dict | None, log: dict) -> FilterSpec | None:
        messages = [
            {"role": "system", "content": self._filter_prompt(cur, current)},
            {"role": "user", "content": message},
        ]
        attempts = []
        for attempt in range(2):  # first try + one retry with the validation error
            result = self.llm.complete(messages, max_tokens=400)
            entry = {"raw": result.text, **_call_meta(result)}
            try:
                spec = parse_spec(result.text)
                entry["valid"] = True
                attempts.append(entry)
                log["filter_calls"] = attempts
                return spec
            except SpecParseError as e:
                entry.update(valid=False, error=str(e))
                attempts.append(entry)
                if attempt == 0:
                    messages += [
                        {"role": "assistant", "content": result.text},
                        {
                            "role": "user",
                            "content": f"That was not valid. {e} Reply with only the corrected JSON object.",
                        },
                    ]
        log["filter_calls"] = attempts
        return None

    # ---- step 2: place + query ---------------------------------------------

    def _apply_place(self, cur, spec: FilterSpec) -> tuple[Place | None, dict | None, list[float] | None]:
        """Returns (place, zone, map_focus_bbox) and narrows the spec's filters."""
        if not spec.place:
            return None, None, None
        place = resolve_place(cur, spec.place, self.geocoder)
        if place.kind == "neighborhood":
            spec.neighborhood = place.areas
            return place, None, list(place.bbox)
        if place.kind == "community":
            spec.community = place.areas
            return place, None, list(place.bbox)
        if place.kind == "address":
            lng, lat = place.point
            focus = [lng - POINT_BOX_DEG, lat - POINT_BOX_DEG, lng + POINT_BOX_DEG, lat + POINT_BOX_DEG]
            zone = find_zone(cur, lng, lat)
            if zone:  # an address means "permits in this zone", not "permits on this lot"
                spec.zone_code = [zone["zone_code"]]
                zone = {**zone, **find_areas(cur, lng, lat)}
            return place, zone, focus
        return place, None, None

    # ---- step 3: numbers -> answer -------------------------------------------

    def _answer(self, message: str, context: dict) -> LLMResult:
        return self.llm.complete(
            [
                {"role": "system", "content": load(ANSWER_PROMPT_VERSION, SMALL_SAMPLE=str(SMALL_SAMPLE))},
                {
                    "role": "user",
                    "content": f"Question: {message}\n\nResults:\n{json.dumps(context, default=str)}",
                },
            ],
            max_tokens=350,
        )

    # ---- the turn ------------------------------------------------------------

    def handle(self, cur: duckdb.DuckDBPyConnection, message: str, current_filters: dict | None = None) -> dict:
        t0 = time.perf_counter()
        log: dict = {
            "ts": datetime.now(UTC).isoformat(),
            "prompt_versions": {"filter": FILTER_PROMPT_VERSION, "answer": ANSWER_PROMPT_VERSION},
            "message": message,
            "current_filters": current_filters,
        }
        response: dict = {
            "answer": "",
            "filter_spec": None,
            "stats": None,
            "groups": None,
            "place": None,
            "zone": None,
            "map_focus": None,
            "model_used": None,
            "fallback_used": False,
            "latency_ms": 0,
        }
        try:
            spec = self._extract_spec(cur, message, current_filters, log)
        except Exception as e:  # every model failed (after retries + fallback)
            log["error"] = f"filter LLM failed: {type(e).__name__}: {e}"
            spec = None
            response["answer"] = LLM_DOWN_ANSWER
        log["validation_ok"] = spec is not None

        if spec is None:
            response["answer"] = response["answer"] or PARSE_FAILED_ANSWER
            return self._finish(response, log, t0)

        place, zone, focus = self._apply_place(cur, spec)
        if spec.date_field == "approval_issue_date" and (spec.date_from or spec.date_to):
            # "Issued in 2025" means every project issued then, not only those created since 2024.
            spec.include_pre_2024 = True
        filters = spec.filters()
        stats = compute_stats(cur, filters)
        groups = compute_grouped_stats(cur, filters, spec.group_by, spec.rank_by) if spec.group_by else None
        context = build_answer_context(cur, spec, filters, place, zone, stats, groups)
        try:
            answer = self._answer(message, context)
            response["answer"] = answer.text.strip()
            log["answer_call"] = _call_meta(answer)
            log["unverified_numbers"] = unverified_numbers(response["answer"], context)
        except Exception as e:
            log["error"] = f"answer LLM failed: {type(e).__name__}: {e}"
            p = stats["projects"]
            response["answer"] = (
                f"I found {p['n']} matching projects; "
                f"median {p['median_days_to_issue'] or 'n/a'} days to issue, {p['pct_issued']}% issued, "
                f"{p['pct_stalled']}% stalled or expired. (The assistant couldn't write a fuller answer.)"
            )

        spec_out = spec.model_dump(mode="json")
        spec_out.pop("bbox", None)  # the frontend frames the map via map_focus instead
        response.update(
            filter_spec=spec_out,
            stats=stats,
            groups=groups,
            place=asdict(place) if place else None,
            zone=zone,
            map_focus=focus,
        )
        log.update(
            filter_spec=spec_out,
            place=response["place"],
            zone=zone,
            stats_summary=_stats_summary(stats),
            groups_top=(groups["groups"][:5] if groups else None),
        )
        return self._finish(response, log, t0)

    def _finish(self, response: dict, log: dict, t0: float) -> dict:
        calls = [*log.get("filter_calls", []), *([log["answer_call"]] if "answer_call" in log else [])]
        response["latency_ms"] = int((time.perf_counter() - t0) * 1000)
        response["model_used"] = calls[-1]["model"] if calls else None
        response["fallback_used"] = any(c.get("fallback_used") for c in calls)
        log.update(
            answer=response["answer"],
            model_used=response["model_used"],
            fallback_used=response["fallback_used"],
            latency_ms=response["latency_ms"],
            tokens={
                "prompt": sum((c.get("usage") or {}).get("prompt_tokens") or 0 for c in calls),
                "completion": sum((c.get("usage") or {}).get("completion_tokens") or 0 for c in calls),
            },
        )
        self.logger.write(log)
        return response
