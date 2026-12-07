"""API tests against the fixture DB (see tests/fixture_data.py for the rows)."""

RS_BBOX = "-117.2,32.7,-117.1,32.8"


def ids(fc: dict) -> set[str]:
    return {f["properties"]["approval_id"] for f in fc["features"]}


def test_health(client):
    assert client.get("/health").json()["ok"] is True


def test_permits_default_excludes_pre_2024_and_unlocated(client):
    fc = client.get("/permits").json()
    assert fc["type"] == "FeatureCollection"
    got = ids(fc)
    assert "PMT-1" in got
    assert "PMT-6" not in got  # pre-2024 cohort
    assert "PMT-10" not in got  # no valid coordinates
    assert fc["truncated"] is False and fc["total"] == len(fc["features"])
    lng, lat = next(f for f in fc["features"] if f["properties"]["approval_id"] == "PMT-1")["geometry"]["coordinates"]
    assert (lng, lat) == (-117.15, 32.75)


def test_permits_include_pre_2024(client):
    assert "PMT-6" in ids(client.get("/permits", params={"include_pre_2024": True}).json())


def test_permits_filters(client):
    adu = ids(client.get("/permits", params={"is_adu": True}).json())
    assert adu == {"PMT-1", "PMT-21", "PMT-22", "PMT-23", "PMT-7", "PMT-14"}

    rm_adu = ids(client.get("/permits", params={"is_adu": True, "zone_family": "RM"}).json())
    assert rm_adu == {"PMT-7", "PMT-14"}

    multi = ids(
        client.get(
            "/permits", params=[("status_group", "issued"), ("status_group", "in_progress"), ("is_adu", "true")]
        ).json()
    )
    assert multi == {"PMT-1", "PMT-7", "PMT-14"}

    in_bbox = ids(client.get("/permits", params={"bbox": RS_BBOX, "is_adu": True}).json())
    assert in_bbox == {"PMT-1", "PMT-21", "PMT-22", "PMT-23"}

    dated = ids(
        client.get(
            "/permits", params={"date_field": "approval_issue_date", "date_from": "2025-06-01", "date_to": "2025-12-31"}
        ).json()
    )
    assert dated == {"PMT-1", "PMT-2"}

    assert ids(client.get("/permits", params={"valuation_min": 100000}).json()) == {"PMT-1"}
    assert ids(client.get("/permits", params={"project_kind": "discretionary"}).json()) == {"PMT-14"}


def test_permits_truncation(client, monkeypatch):
    import api.main

    monkeypatch.setattr(api.main, "MAX_PERMITS", 2)
    fc = client.get("/permits").json()
    assert len(fc["features"]) == 2 and fc["truncated"] is True and fc["total"] > 2
    # Hash-ordered sample: identical across requests, so points don't reshuffle on every pan.
    assert ids(client.get("/permits").json()) == ids(fc)


def test_permits_validation(client):
    assert client.get("/permits", params={"bbox": "1,2,3"}).status_code == 422
    assert client.get("/permits", params={"bbox": "32.7,-117.2,32.8,-117.1"}).status_code == 422  # lat/lng swapped
    assert client.get("/permits", params={"status_group": "denied"}).status_code == 422
    assert client.get("/permits", params={"bogus": "x"}).status_code == 422


def test_permit_detail(client):
    p = client.get("/permits/PMT-1").json()
    assert p["approval_id"] == "PMT-1" and p["zone_code"] == "RS-1-7" and p["adu_total"] == 1
    assert "geom" not in p
    assert client.get("/permits/NOPE").status_code == 404


def test_zoning(client):
    fc = client.get("/zoning", params={"bbox": RS_BBOX}).json()
    codes = {f["properties"]["zone_code"] for f in fc["features"]}
    assert "RS-1-7" in codes
    assert fc["features"][0]["geometry"]["type"] in {"Polygon", "MultiPolygon"}
    assert client.get("/zoning", params={"bbox": "nope"}).status_code == 422
    assert client.get("/zoning").status_code == 422


def test_zone_at(client):
    z = client.get("/zone-at", params={"lat": 32.75, "lng": -117.15}).json()
    assert z["zone_code"] == "RS-1-7" and z["match"] == "contains"
    assert z["adu_stats"]["projects"]["n"] == 2
    assert z["adu_stats"]["approvals"]["n"] == 4

    street = client.get("/zone-at", params={"lat": 32.75, "lng": -117.2003}).json()
    assert street["zone_code"] == "RS-1-7" and street["match"] == "nearest"

    assert client.get("/zone-at", params={"lat": 32.75, "lng": -117.30}).status_code == 404


def test_stats_counts_projects_once(client):
    s = client.get("/stats", params={"is_adu": True, "zone_code": "RS-1-7"}).json()
    # PRJ-2 has three open ADU permits; PRJ-1 has one issued permit
    assert s["approvals"]["n"] == 4 and s["approvals"]["pct_stalled"] == 75.0
    assert s["projects"]["n"] == 2 and s["projects"]["pct_stalled"] == 50.0
    assert s["projects"]["median_days_to_issue"] == 151
    assert s["small_sample"] is True
    years = {y["year"]: y for y in s["by_year"]}
    assert years[2024]["approvals"]["n"] == 3 and years[2024]["projects"]["n"] == 1


def test_stats_all_adu(client):
    s = client.get("/stats", params={"is_adu": True}).json()
    assert s["approvals"]["n"] == 6 and s["projects"]["n"] == 4
    assert s["data_as_of"] == "2026-12-01"


def test_filter_options(client):
    o = client.get("/filters/options").json()
    assert {"RS", "RM"} <= set(o["zone_family"])
    assert "Combination Building Permit" in o["approval_type"]
    assert o["status_group"] == ["issued", "in_progress", "stalled_or_expired"]


def test_area_filters_and_zone_at_names_the_place(client):
    assert ids(client.get("/permits", params={"neighborhood": "Teralta West"}).json()) >= {"PMT-7"}
    assert "PMT-1" not in ids(client.get("/permits", params={"community": "City Heights (Mid-City)"}).json())
    z = client.get("/zone-at", params={"lat": 32.75, "lng": -117.15}).json()
    assert (z["zone_code"], z["zone_label"], z["neighborhood"], z["community"]) == (
        "RS-1-7",
        "single-family residential",
        "University City",
        "University",
    )
    opts = client.get("/filters/options").json()
    assert opts["neighborhood"] == ["Teralta West", "University City"]
