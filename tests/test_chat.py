"""Chat pipeline tests with a scripted fake LLM (no network, no keys)."""

import json

import pytest

from api.chat.llm import LLMResult
from api.chat.places import NullGeocoder, resolve_place
from api.chat.service import LLM_DOWN_ANSWER, PARSE_FAILED_ANSWER, ChatLogger, ChatService
from api.chat.spec import SpecParseError, parse_spec


class FakeLLM:
    """Returns scripted replies in order; an Exception instance is raised instead."""

    def __init__(self, *replies, fallback_used=False):
        self.replies = list(replies)
        self.calls: list[list[dict]] = []
        self.fallback_used = fallback_used

    def complete(self, messages, *, max_tokens=800):
        self.calls.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return LLMResult(
            text=reply,
            model="fake/fallback" if self.fallback_used else "fake/primary",
            fallback_used=self.fallback_used,
            latency_ms=5,
            usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        )


class FakeGeocoder:
    def geocode(self, query):
        return (-117.15, 32.75, "1 Test St, San Diego") if "test st" in query.lower() else None


@pytest.fixture
def make_service(tmp_path):
    def make(*replies, geocoder=None, fallback_used=False):
        llm = FakeLLM(*replies, fallback_used=fallback_used)
        svc = ChatService(llm, geocoder or FakeGeocoder(), ChatLogger(tmp_path))
        return svc, llm

    return make


def read_log(tmp_path) -> list[dict]:
    files = list(tmp_path.glob("chat_*.jsonl"))
    assert len(files) == 1
    return [json.loads(line) for line in files[0].read_text().splitlines()]


# ---- spec parsing -------------------------------------------------------------


def test_parse_spec_tolerates_fences_and_drops_bbox():
    spec = parse_spec('```json\n{"is_adu": true, "bbox": "1,2,3,4", "intent": "compare"}\n```')
    assert spec.is_adu is True and spec.intent == "compare" and spec.bbox is None


@pytest.mark.parametrize(
    "text",
    ["no json here", '{"is_adu": "maybe"}', '{"status_group": ["denied"]}', '{"intent": "predict"}', '{"oops": 1}'],
)
def test_parse_spec_rejects_bad_output(text):
    with pytest.raises(SpecParseError):
        parse_spec(text)


def test_places_match_city_areas(con):
    p = resolve_place(con, "university city", NullGeocoder())
    assert (p.kind, p.areas) == ("neighborhood", ["University City"]) and len(p.bbox) == 4
    assert resolve_place(con, "Mid-City", NullGeocoder()).areas == ["City Heights (Mid-City)"]  # partial match
    assert resolve_place(con, "UTC", NullGeocoder()).areas == ["University City"]  # nickname
    assert resolve_place(con, "123 Nowhere Rd", NullGeocoder()).kind == "unresolved"


def test_neighborhood_place_filters_by_area(con, make_service):
    svc, llm = make_service('{"is_adu": true, "place": "Teralta West"}', "ok")
    out = svc.handle(con, "ADUs in Teralta West")
    assert out["filter_spec"]["neighborhood"] == ["Teralta West"]
    assert out["stats"]["projects"]["n"] == 2  # the RM-square ADU projects
    assert '"matched_as": "neighborhood"' in llm.calls[1][1]["content"]


# ---- full turns -----------------------------------------------------------------


def test_turn_runs_query_and_logs(con, make_service, tmp_path):
    svc, llm = make_service('{"is_adu": true}', "There were 4 ADU projects.")
    out = svc.handle(con, "how many ADUs?")
    assert out["filter_spec"]["is_adu"] is True
    assert out["stats"]["projects"]["n"] == 4  # PRJ-1, PRJ-2, PRJ-7, PRJ-14
    assert out["answer"] == "There were 4 ADU projects."
    assert out["model_used"] == "fake/primary" and out["fallback_used"] is False

    # the answer call sees the computed numbers, not the raw question alone
    answer_context = llm.calls[1][1]["content"]
    assert '"n": 4' in answer_context

    (rec,) = read_log(tmp_path)
    assert rec["message"] == "how many ADUs?"
    assert rec["validation_ok"] is True
    assert rec["prompt_versions"] == {"filter": "filter_v2", "answer": "answer_v3"}
    assert rec["stats_summary"]["projects"]["n"] == 4
    assert rec["tokens"] == {"prompt": 200, "completion": 40}
    assert rec["answer"] == out["answer"]


def test_invalid_json_is_retried_once_with_the_error(con, make_service, tmp_path):
    svc, llm = make_service('{"status_group": ["denied"]}', '{"is_adu": true}', "ok")
    out = svc.handle(con, "denied ADUs")
    assert out["filter_spec"]["is_adu"] is True
    retry_msg = llm.calls[1][-1]["content"]
    assert "status_group" in retry_msg and "corrected JSON" in retry_msg
    rec = read_log(tmp_path)[0]
    assert [c["valid"] for c in rec["filter_calls"]] == [False, True]


def test_two_invalid_replies_give_polite_fallback(con, make_service, tmp_path):
    svc, llm = make_service("nope", "still nope")
    out = svc.handle(con, "???")
    assert out["answer"] == PARSE_FAILED_ANSWER
    assert out["stats"] is None and len(llm.calls) == 2
    assert read_log(tmp_path)[0]["validation_ok"] is False


def test_all_models_down(con, make_service, tmp_path):
    svc, _ = make_service(RuntimeError("all providers failed"))
    out = svc.handle(con, "anything")
    assert out["answer"] == LLM_DOWN_ANSWER
    assert "filter LLM failed" in read_log(tmp_path)[0]["error"]


def test_answer_failure_falls_back_to_plain_numbers(con, make_service):
    svc, _ = make_service('{"is_adu": true}', RuntimeError("boom"))
    out = svc.handle(con, "ADUs")
    assert "4 matching projects" in out["answer"]


def test_address_resolves_to_zone(con, make_service):
    svc, _ = make_service('{"intent": "explain_zone", "place": "1 Test St"}', "It's RS-1-7.")
    out = svc.handle(con, "what zone is 1 Test St in?")
    assert out["zone"]["zone_code"] == "RS-1-7"
    assert out["zone"]["zone_label"] == "single-family residential"
    assert (out["zone"]["neighborhood"], out["zone"]["community"]) == ("University City", "University")
    assert out["filter_spec"]["zone_code"] == ["RS-1-7"]
    assert out["place"]["kind"] == "address" and len(out["map_focus"]) == 4


def test_unresolved_place_is_reported_not_guessed(con, make_service):
    svc, _ = make_service('{"place": "123 Nowhere Rd"}', "I couldn't find that address.")
    out = svc.handle(con, "permits at 123 Nowhere Rd")
    assert out["place"]["kind"] == "unresolved" and out["zone"] is None and out["map_focus"] is None


def test_compare_groups_per_project(con, make_service):
    svc, _ = make_service(
        '{"intent": "compare", "is_adu": true, "zone_family": ["RS", "RM"], "group_by": "zone_family"}', "ok"
    )
    out = svc.handle(con, "ADUs RS vs RM")
    groups = {g["group"]: g for g in out["groups"]["groups"]}
    assert groups["RS"]["n"] == 2 and groups["RS"]["n_stalled"] == 1  # PRJ-1 issued, PRJ-2 stalled
    assert groups["RM"]["n"] == 2 and groups["RS"]["small_sample"] is True


def test_rate_ranking_skips_small_groups(con, make_service):
    svc, _ = make_service('{"is_adu": true, "group_by": "zone_code", "rank_by": "pct_stalled"}', "ok")
    out = svc.handle(con, "worst zones")
    assert out["groups"]["groups"] == []  # every fixture zone has < 20 projects


def test_fallback_flag_propagates(con, make_service, tmp_path):
    svc, _ = make_service('{"is_adu": true}', "ok", fallback_used=True)
    out = svc.handle(con, "ADUs")
    assert out["fallback_used"] is True and out["model_used"] == "fake/fallback"
    assert read_log(tmp_path)[0]["fallback_used"] is True


# ---- endpoint + router config -----------------------------------------------------


def test_chat_endpoint(client, tmp_path):
    from api.main import app, get_chat_service

    svc = ChatService(FakeLLM('{"is_adu": true}', "Four ADU projects."), NullGeocoder(), ChatLogger(tmp_path))
    app.dependency_overrides[get_chat_service] = lambda: svc
    try:
        r = client.post("/chat", json={"message": "ADUs?", "current_filters": {"is_adu": True}})
        assert r.status_code == 200
        body = r.json()
        assert body["answer"] == "Four ADU projects." and body["stats"]["projects"]["n"] == 4
        assert set(body) >= {"answer", "filter_spec", "stats", "model_used", "latency_ms", "fallback_used"}
        assert client.post("/chat", json={"message": ""}).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_router_has_fallback_and_no_retries_on_auth_errors():
    from api.chat.config import ChatConfig
    from api.chat.llm import FALLBACK, PRIMARY, build_router

    router = build_router(ChatConfig(primary_model="anthropic/x", fallback_model="gemini/y"))
    assert router.settings().fallbacks == [{PRIMARY: [FALLBACK]}]
    assert router.retry_policy.AuthenticationErrorRetries == 0
    assert {m["model_name"]: m["litellm_params"]["model"] for m in router.registry().all()} == {
        PRIMARY: "anthropic/x",
        FALLBACK: "gemini/y",
    }


def test_unverified_numbers_flags_made_up_figures():
    from api.chat.service import unverified_numbers

    ctx = {"totals": {"projects": {"n": 1099, "median_days_to_issue": 221.0, "pct_issued": 56.4}}, "y": "2025-01-01"}
    assert unverified_numbers("1,099 projects, median 221 days, 56% issued in 2025", ctx) == []
    assert unverified_numbers("468 projects with a median of 148 days", ctx) == [468.0, 148.0]
    assert unverified_numbers("the 75th percentile was 221 days", ctx) == []


def test_answer_context_separates_totals_from_creation_years(con, make_service):
    svc, llm = make_service('{"is_adu": true}', "ok")
    svc.handle(con, "ADUs")
    ctx = llm.calls[1][1]["content"]
    assert '"totals"' in ctx and '"by_creation_year"' in ctx and '"created_year"' in ctx


def test_issue_date_questions_count_older_projects(con, make_service):
    svc, llm = make_service(
        '{"is_adu": true, "status_group": ["issued"], "date_field": "approval_issue_date",'
        ' "date_from": "2025-01-01", "date_to": "2025-12-31"}',
        "ok",
    )
    out = svc.handle(con, "ADUs issued in 2025")
    assert out["filter_spec"]["include_pre_2024"] is True
    ctx = json.loads(llm.calls[1][1]["content"].split("Results:\n", 1)[1])
    assert ctx["scope"].startswith("Every project with a permit issued in the date range")


def test_status_filter_drops_meaningless_shares(con, make_service):
    svc, llm = make_service('{"is_adu": true, "status_group": ["stalled_or_expired"]}', "ok")
    svc.handle(con, "stalled ADUs")
    ctx = json.loads(llm.calls[1][1]["content"].split("Results:\n", 1)[1])
    assert "pct_stalled" not in ctx["totals"]["projects"] and "pct_issued" not in ctx["totals"]["projects"]
    assert "status_note" in ctx
    assert ctx["top_neighborhoods"][0]["name"] in {"University City", "Teralta West"}


def test_zone_groups_name_their_neighborhoods(con, make_service):
    svc, _ = make_service('{"is_adu": true, "group_by": "zone_code"}', "ok")
    groups = {g["group"]: g for g in svc.handle(con, "ADUs by zone")["groups"]["groups"]}
    assert groups["RS-1-7"]["zone_label"] == "single-family residential"
    assert groups["RS-1-7"]["top_neighborhoods"] == ["University City"]


def test_neighborhood_groups_carry_community(con, make_service):
    svc, _ = make_service('{"is_adu": true, "group_by": "neighborhood", "rank_by": "n_stalled"}', "ok")
    groups = {g["group"]: g for g in svc.handle(con, "where are stalled ADUs")["groups"]["groups"]}
    assert groups["Teralta West"]["community"] == "City Heights (Mid-City)"
    assert groups["University City"]["n_stalled"] == 1  # PRJ-2
