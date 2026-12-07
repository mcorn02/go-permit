"""Pins the pipeline rules against the synthetic fixture (tests/fixture_data.py)."""

from datetime import date


def test_one_row_per_approval(con):
    dupes = con.execute("SELECT count(*) - count(DISTINCT approval_id) FROM permits").fetchone()[0]
    assert dupes == 0


def test_dedup_prefers_latest_state(permit):
    p = permit("PMT-1")
    assert p["approval_status"] == "Issued"
    assert p["approval_issue_date"] == date(2025, 6, 10)


def test_dedup_prefers_copy_with_project(permit):
    assert permit("PMT-13")["project_id"] == "PRJ-13"


def test_approvals_without_project_are_dropped(permit):
    assert permit("PMT-5") is None


def test_is_adu_never_null(con):
    assert con.execute("SELECT count(*) FROM permits WHERE is_adu IS NULL").fetchone()[0] == 0


def test_adu_confidence(permit):
    assert (permit("PMT-1")["adu_confidence"], permit("PMT-1")["is_adu"]) == ("high", True)
    assert (permit("PMT-7")["adu_confidence"], permit("PMT-7")["is_adu"]) == ("medium", True)
    assert (permit("PMT-8")["adu_confidence"], permit("PMT-8")["is_adu"]) == ("low", False)
    # sub-permits share ADU wording but are not ADU approvals
    assert permit("PMT-2")["is_adu"] is False
    assert permit("PMT-2")["adu_confidence"] is None
    assert "adu_count" in permit("PMT-1")["adu_match_reason"]


def test_detached_heuristic(permit):
    assert permit("PMT-1")["scope_mentions_detached"] is True
    assert permit("PMT-7")["scope_mentions_detached"] is False


def test_status_groups(permit):
    assert permit("PMT-1")["status_group"] == "issued"
    assert permit("PMT-21")["status_group"] == "stalled_or_expired"  # open > 365 days
    assert permit("PMT-9")["status_group"] == "stalled_or_expired"  # expired, never issued
    assert permit("PMT-8")["status_group"] == "in_progress"


def test_days_to_issue(permit):
    assert permit("PMT-1")["days_to_issue"] == 151
    assert permit("PMT-6")["days_to_issue"] == 641
    p = permit("PMT-3")
    assert p["days_to_issue"] is None and p["issue_before_create"] is True


def test_data_as_of_is_latest_date(permit):
    assert permit("PMT-1")["data_as_of"] == date(2026, 12, 1)


def test_cohort_flag(permit):
    assert permit("PMT-6")["pre_2024_cohort"] is True
    assert permit("PMT-1")["pre_2024_cohort"] is False


def test_project_kind(permit):
    assert permit("PMT-14")["project_kind"] == "discretionary"
    assert permit("PMT-1")["project_kind"] == "ministerial"


def test_coordinates(permit):
    fixed = permit("PMT-4")
    assert fixed["coord_status"] == "fixed_sign" and fixed["lng"] == -117.15 and fixed["has_geom"]
    bad = permit("PMT-10")
    assert bad["coord_status"] == "out_of_bounds" and not bad["has_geom"]


def test_zone_join(permit):
    assert (permit("PMT-1")["zone_code"], permit("PMT-1")["zone_join_method"]) == ("RS-1-7", "contains")
    assert (permit("PMT-7")["zone_code"], permit("PMT-7")["zone_family"]) == ("RM-1-1", "RM")
    assert (permit("PMT-11")["zone_code"], permit("PMT-11")["zone_join_method"]) == ("RS-1-7", "nearest")
    assert permit("PMT-12")["zone_code"] is None
    assert permit("PMT-4")["zone_code"] == "RS-1-7"


def test_area_join(permit):
    # Same rule as zones: inside, else nearest within ~50 m, else NULL.
    assert (permit("PMT-1")["neighborhood"], permit("PMT-1")["community"]) == ("University City", "University")
    assert permit("PMT-7")["community"] == "City Heights (Mid-City)"  # "MID-CITY:CITY HEIGHTS" display name
    assert permit("PMT-11")["neighborhood"] == "University City"  # 30 m outside the square -> nearest
    assert permit("PMT-12")["neighborhood"] is None and permit("PMT-10")["community"] is None


def test_area_display_names():
    from pipeline.build import area_display_name

    assert area_display_name("MID-CITY:KENSINGTON-TALMADGE") == "Kensington-Talmadge (Mid-City)"
    assert area_display_name("ROSEVILLE / FLEET RIDGE") == "Roseville / Fleet Ridge"
    assert area_display_name("RESERVE AREA-Not a community plan") == "Reserve Area"


def test_aggregate_views_count_projects_once(con):
    row = con.execute(
        "SELECT n_adu_approvals, n_adu_projects, appr_n, proj_n FROM agg_by_zone_code WHERE zone_code = 'RS-1-7'"
    ).fetchone()
    # RS-1-7 2024+: PMT-1, PMT-2, PMT-21..23, PMT-4, PMT-11, PMT-13, PMT-3, PMT-9
    n_adu_approvals, n_adu_projects, appr_n, proj_n = row
    assert (n_adu_approvals, n_adu_projects) == (4, 2)
    assert appr_n > proj_n
