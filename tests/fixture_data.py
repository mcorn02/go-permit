"""Tiny synthetic raw dataset with the real CSV header, one row per rule we
want to pin down. Latest date in the data (=> data_as_of) is 2026-12-01.

Zones (simple squares), with the same squares as named areas:
  RS-1-7  lng -117.20..-117.10, lat 32.70..32.80  University City (University)
  RM-1-1  lng -117.10..-117.00, lat 32.70..32.80  Teralta West (City Heights (Mid-City))
"""

import csv
import json
from pathlib import Path

HEADER = (
    "DEVELOPMENT_ID PROJECT_ID PROJECT_TYPE PROJECT_STATUS PROJECT_PROCESSING_CODE PROJECT_CREATE_DATE "
    "PROJECT_DEEMEDCOMPLETE_DATE PROJECT_TRUST_ACCOUNT_NO PROJECT_TITLE PROJECT_SCOPE JOB_ID "
    "JOB_DRAWING_NUMBER GIS_ADDRESS GIS_APN JOB_BC_CODE JOB_BC_CODE_DESCRIPTION GIS_LATITUDE GIS_LONGITUDE "
    "APPROVAL_ID APPROVAL_CATEGORY_CODE APPROVAL_PROCESSING_CODE APPROVAL_TYPE APPROVAL_STATUS APPROVAL_SCOPE "
    "APPROVAL_CREATE_DATE APPROVAL_ISSUE_DATE APPROVAL_CLOSE_DATE APPROVAL_EXPIRE_DATE APPROVAL_VALUATION "
    "APPROVAL_DU_NET_CHANGE APPROVAL_STORIES APPROVAL_FLOOR_AREA APPROVAL_DU_EXTREMELY_LOW APPROVAL_DU_VERY_LOW "
    "APPROVAL_DU_LOW APPROVAL_DU_MODERATE APPROVAL_DU_ABOVE_MODERATE APPROVAL_DU_FUTURE_DEMO APPROVAL_DU_BONUS "
    "APPROVAL_ADU_EXTREMELY_LOW APPROVAL_ADU_VERY_LOW APPROVAL_ADU_LOW APPROVAL_ADU_MODERATE "
    "APPROVAL_ADU_ABOVE_MODERATE APPROVAL_ADU_BONUS APPROVAL_ADU_TOTAL APPROVAL_JADU_EXTREMELY_LOW "
    "APPROVAL_JADU_VERY_LOW APPROVAL_JADU_LOW APPROVAL_JADU_MODERATE APPROVAL_JADU_ABOVE_MODERATE "
    "APPROVAL_JADU_BONUS APPROVAL_JADU_TOTAL APPROVAL_PERMIT_HOLDER"
).split()

RS = ("32.75", "-117.15")  # inside RS-1-7
RM = ("32.75", "-117.05")  # inside RM-1-1


def row(approval_id, project_id, *, loc=RS, **kw):
    """kw keys are lower-case short names for the columns we care about."""
    lat, lng = loc
    r = dict.fromkeys(HEADER, "")
    r.update(
        {
            "APPROVAL_ID": approval_id,
            "PROJECT_ID": project_id or "",
            "PROJECT_TYPE": kw.get("project_type", "Building Construction" if project_id else ""),
            "PROJECT_PROCESSING_CODE": kw.get("processing", "Standard" if project_id else ""),
            "PROJECT_CREATE_DATE": kw.get("project_create", "") if project_id else "",
            "PROJECT_SCOPE": kw.get("project_scope", ""),
            "APPROVAL_TYPE": kw.get("type", "Combination Building Permit"),
            "APPROVAL_STATUS": kw.get("status", "Opened"),
            "APPROVAL_SCOPE": kw.get("scope", ""),
            "APPROVAL_CREATE_DATE": kw.get("create", ""),
            "APPROVAL_ISSUE_DATE": kw.get("issue", ""),
            "APPROVAL_CLOSE_DATE": kw.get("close", ""),
            "APPROVAL_EXPIRE_DATE": kw.get("expire", ""),
            "APPROVAL_ADU_TOTAL": kw.get("adu", ""),
            "APPROVAL_JADU_TOTAL": kw.get("jadu", ""),
            "APPROVAL_VALUATION": kw.get("valuation", ""),
            "JOB_BC_CODE": kw.get("bc", ""),
            "GIS_LATITUDE": lat,
            "GIS_LONGITUDE": lng,
            "GIS_ADDRESS": kw.get("address", "1 TEST ST"),
        }
    )
    return r


# file name -> rows
FILES: dict[str, list[dict]] = {
    "approvals_created_2025_datasd.csv": [
        # PMT-1: stale snapshot (Opened) -- dedup must prefer the issued-file copy
        row(
            "PMT-1",
            "PRJ-1",
            create="2025-01-15",
            project_create="2025-01-10",
            adu="1",
            bc="4333",
            scope="For a new detached ADU behind existing SDU",
            expire="2025-07-01",
        ),
        # PMT-3: data issue -- issue date before project create
        row(
            "PMT-3",
            "PRJ-3",
            create="2025-02-01",
            project_create="2025-03-01",
            issue="2025-02-15",
            status="Issued",
            type="Building Permit",
        ),
    ],
    "approvals_issued_2025_datasd.csv": [
        row(
            "PMT-1",
            "PRJ-1",
            create="2025-01-15",
            project_create="2025-01-10",
            adu="1",
            bc="4333",
            scope="For a new detached ADU behind existing SDU",
            status="Issued",
            issue="2025-06-10",
            expire="2026-12-10",
            valuation="150000",
        ),
        # PMT-2: plumbing sub-permit of the ADU project; mentions ADU but is not eligible
        row(
            "PMT-2",
            "PRJ-1",
            create="2025-01-15",
            project_create="2025-01-10",
            type="Plumbing Pmt",
            scope="Plumbing for new ADU",
            status="Issued",
            issue="2025-06-11",
        ),
        # PMT-4: positive longitude (lost minus sign) -> fixed, lands in RS-1-7
        row(
            "PMT-4",
            "PRJ-4",
            loc=("32.75", "117.15"),
            create="2025-03-01",
            project_create="2025-03-01",
            status="Issued",
            issue="2025-04-01",
        ),
    ],
    "approvals_created_2024_datasd.csv": [
        # PRJ-2: one big ADU project with three building permits, all still open after > 365 days
        *[
            row(f"PMT-2{i}", "PRJ-2", create="2024-03-05", project_create="2024-03-01", adu="1", scope="New ADU unit")
            for i in (1, 2, 3)
        ],
        # PMT-5: no project -> dropped (traffic control style permit)
        row("PMT-5", None, type="Traffic Control Permit", create="2024-05-01", status="Issued", issue="2024-05-01"),
    ],
    "approvals_issued_2024_datasd.csv": [
        # PMT-6: created before 2024 -> pre_2024_cohort; 641 days to issue
        row(
            "PMT-6",
            "PRJ-6",
            create="2023-01-01",
            project_create="2022-05-01",
            status="Issued",
            issue="2024-02-01",
            adu="1",
        ),
    ],
    "approvals_created_2026_datasd.csv": [
        # PMT-7: medium confidence: BC code 4333 + own-scope ADU text, no unit count. RM zone.
        row(
            "PMT-7",
            "PRJ-7",
            loc=RM,
            create="2025-11-05",
            project_create="2025-11-01",
            adu="0",
            bc="4333",
            scope="To convert existing garage to an ADU",
            status="Issued",
            issue="2026-02-01",
        ),
        # PMT-8: low confidence (mentions existing ADU) -> NOT counted; recent -> in_progress
        row(
            "PMT-8",
            "PRJ-8",
            loc=RM,
            create="2026-10-01",
            project_create="2026-10-01",
            bc="4341",
            scope="Remodel of existing SDU with attached ADU",
        ),
        # PMT-9: expired without issue -> stalled_or_expired
        row(
            "PMT-9",
            "PRJ-9",
            create="2026-06-01",
            project_create="2026-06-01",
            type="Building Permit",
            status="Cancelled Application Expired",
        ),
        # PMT-10: state-plane coordinates -> out_of_bounds, no geom
        row("PMT-10", "PRJ-10", loc=("6264363", "1900840"), create="2026-01-05", project_create="2026-01-05"),
        # PMT-11: on the street ~28 m west of RS-1-7 -> nearest zone
        row("PMT-11", "PRJ-11", loc=("32.75", "-117.2003"), create="2026-01-05", project_create="2026-01-05"),
        # PMT-12: far outside any zone -> unjoined
        row("PMT-12", "PRJ-12", loc=("32.75", "-117.30"), create="2026-01-05", project_create="2026-01-05"),
        # PMT-14: discretionary project with an ADU count, RM zone, latest date in the data
        row(
            "PMT-14",
            "PRJ-14",
            loc=RM,
            project_type="Discretionary Project",
            type="Coastal Development",
            create="2026-12-01",
            project_create="2026-11-20",
            adu="2",
            status="Open",
        ),
    ],
    "approvals_closed_2026_datasd.csv": [
        # PMT-13: duplicated within one file, project_id missing on one copy -> keep the PRJ copy
        row("PMT-13", None, create="2026-01-10", status="Closed", issue="2026-03-01", close="2026-09-01"),
        row(
            "PMT-13",
            "PRJ-13",
            create="2026-01-10",
            project_create="2026-01-08",
            status="Closed",
            issue="2026-03-01",
            close="2026-09-01",
        ),
    ],
}


def _square(zone_id, name, lng0, lat0, lng1, lat1):
    return {
        "type": "Feature",
        "properties": {"OBJECTID": zone_id, "ZONE_NAME": name, "IMP_DATE": 0, "ORDNUM": "TEST"},
        "geometry": {
            "type": "Polygon",
            "coordinates": [[[lng0, lat0], [lng1, lat0], [lng1, lat1], [lng0, lat1], [lng0, lat0]]],
        },
    }


ZONING = {
    "type": "FeatureCollection",
    "features": [
        _square(1, "RS-1-7", -117.20, 32.70, -117.10, 32.80),
        _square(2, "RM-1-1", -117.10, 32.70, -117.00, 32.80),
    ],
}


def write_raw(raw_dir: Path) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    for name, recs in FILES.items():
        with open(raw_dir / name, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=HEADER, quoting=csv.QUOTE_ALL)
            w.writeheader()
            w.writerows(recs)
    (raw_dir / "Zoning_Base_SD.geojson").write_text(json.dumps(ZONING))
    write_areas(raw_dir)


def _area(props: dict, lng0, lat0, lng1, lat1):
    return {
        "type": "Feature",
        "properties": props,
        "geometry": {
            "type": "Polygon",
            "coordinates": [[[lng0, lat0], [lng1, lat0], [lng1, lat1], [lng0, lat1], [lng0, lat0]]],
        },
    }


# Areas cover the same squares as the zones, with the real upper-case names
# (display names are title-cased by the pipeline; "MID-CITY:" becomes a suffix).
COMMUNITIES = {
    "type": "FeatureCollection",
    "features": [
        _area({"CPCODE": 1, "CPNAME": "UNIVERSITY"}, -117.20, 32.70, -117.10, 32.80),
        _area({"CPCODE": 2, "CPNAME": "MID-CITY:CITY HEIGHTS"}, -117.10, 32.70, -117.00, 32.80),
    ],
}
NEIGHBORHOODS = {
    "type": "FeatureCollection",
    "features": [
        _area({"objectid": 1, "name": "UNIVERSITY CITY"}, -117.20, 32.70, -117.10, 32.80),
        _area({"objectid": 2, "name": "TERALTA WEST"}, -117.10, 32.70, -117.00, 32.80),
    ],
}


def write_areas(raw_dir: Path) -> None:
    (raw_dir / "Community_Plan_SD.geojson").write_text(json.dumps(COMMUNITIES))
    (raw_dir / "pd_neighborhoods_datasd.geojson").write_text(json.dumps(NEIGHBORHOODS))
