"""Build data/permits.duckdb from the raw files in data/raw/.

Steps: load raw CSVs -> dedupe approvals -> clean permits table with derived
fields -> zoning polygons -> spatial join -> aggregate views -> quality report.

Run:  python pipeline/build.py   (or `make data`, which downloads first)
"""

import argparse
import re
import sys
from pathlib import Path

import duckdb
from duckdb.sqltypes import VARCHAR

from pipeline.rollup import metrics, project_rollup
from pipeline.sources import DB_PATH, RAW_DIR

# ---------------------------------------------------------------------------
# Tunable constants
# ---------------------------------------------------------------------------
STALLED_DAYS = 365  # not issued after this many days => stalled
COHORT_START_YEAR = 2024  # approvals created before this are flagged pre-cohort
SIMPLIFY_TOLERANCE = 0.00005  # degrees (~5 m) for display geometry

# San Diego city bounding box used to validate coordinates
LAT_MIN, LAT_MAX = 32.5, 33.15
LNG_MIN, LNG_MAX = -117.35, -116.85

# Approval types on which ADU text / building-code signals are trusted.
# (Plumbing/electrical/fire sub-permits share the project's scope text, so
# matching text on them would count one ADU several times.)
ADU_ELIGIBLE_TYPES = [
    "Combination Building Permit",
    "Building Permit",
    "Coastal Development",
    "Site Development Permit",
    "Neighborhood Development Permit",
    "Neighborhood Use Permit",
    "Conditional Use Permit",
]
ADU_BC_CODE = "4333"  # "Add/Alt Companion Unit/Acc Apt"
ADU_TEXT_RE = r"(?i)\b(j?adus?)\b|accessory dwelling|companion unit|granny flat"
DETACHED_TEXT_RE = r"(?i)\bdetached\b"
# Confidence levels counted as ADU. 'low' = text-only or BC-code-only matches,
# which audit as mostly false positives ("existing SDU and attached ADU").
ADU_COUNTED_CONFIDENCE = ["high", "medium"]
ZONE_NEAREST_MAX_DEG = 0.0005  # ~50 m: snap street-centerline points to nearest zone (also used for areas)

# Named areas joined onto each permit: kind -> (raw file, name column).
# Neighborhoods are the everyday names ("University City"); community planning
# areas are the City's planning units ("University"). Both come from City data.
AREA_SOURCES = {
    "community": ("Community_Plan_SD.geojson", "CPNAME"),
    "neighborhood": ("pd_neighborhoods_datasd.geojson", "name"),
}
AREA_NAME_FIXES = {"RESERVE AREA-Not a community plan": "Reserve Area", "NCFUA SUBAREA II": "NCFUA Subarea II"}

# Approval statuses meaning the approval died without being issued.
EXPIRED_STATUSES = ["Cancelled Application Expired", "Cancelled Utilization Not Met"]
DEAD_STATUSES = EXPIRED_STATUSES + ["Cancelled", "Canceled", "Withdrawn", "Closed", "Final Closed"]


def sql_list(values: list[str]) -> str:
    return ", ".join("'" + v.replace("'", "''") + "'" for v in values)


def load_raw(con: duckdb.DuckDBPyConnection, raw_dir: Path) -> None:
    con.execute(f"""
        CREATE OR REPLACE TABLE raw_approvals AS
        SELECT *,
               regexp_extract(filename, 'approvals_([a-z]+)_\\d{{4}}', 1) AS source_kind,
               regexp_extract(filename, '_(\\d{{4}})_datasd', 1)::INT     AS source_year
        FROM read_csv('{raw_dir}/approvals_*_datasd.csv',
                      all_varchar = true, header = true, filename = true)
    """)


def dedupe(con: duckdb.DuckDBPyConnection) -> None:
    """One row per approval_id. The files are snapshots taken at different
    times, so keep the most complete / most recent state."""
    con.execute("""
        CREATE OR REPLACE TABLE approvals_dedup AS
        SELECT * FROM raw_approvals
        QUALIFY row_number() OVER (
            PARTITION BY APPROVAL_ID
            ORDER BY PROJECT_ID IS NULL,
                     try_cast(APPROVAL_CLOSE_DATE AS DATE)  DESC NULLS LAST,
                     try_cast(APPROVAL_EXPIRE_DATE AS DATE) DESC NULLS LAST,
                     CASE source_kind WHEN 'closed' THEN 0 WHEN 'issued' THEN 1 ELSE 2 END,
                     source_year DESC
        ) = 1
    """)


def build_permits(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(f"""
        CREATE OR REPLACE TABLE permits_base AS
        WITH typed AS (
            SELECT
                APPROVAL_ID                                   AS approval_id,
                PROJECT_ID                                    AS project_id,
                DEVELOPMENT_ID                                AS development_id,
                JOB_ID                                        AS job_id,
                PROJECT_TYPE                                  AS project_type,
                CASE WHEN PROJECT_TYPE = 'Discretionary Project'
                     THEN 'discretionary' ELSE 'ministerial' END AS project_kind,
                PROJECT_STATUS                                AS project_status,
                nullif(PROJECT_PROCESSING_CODE, 'undefined')  AS processing_code,
                PROJECT_TITLE                                 AS project_title,
                PROJECT_SCOPE                                 AS project_scope,
                APPROVAL_SCOPE                                AS approval_scope,
                regexp_replace(trim(APPROVAL_TYPE), '\\s+', ' ', 'g') AS approval_type,
                APPROVAL_STATUS                               AS approval_status,
                nullif(APPROVAL_PROCESSING_CODE, 'undefined') AS approval_processing_code,
                APPROVAL_CATEGORY_CODE                        AS approval_category_code,
                GIS_ADDRESS                                   AS address,
                GIS_APN                                       AS apn,
                JOB_BC_CODE                                   AS bc_code,
                JOB_BC_CODE_DESCRIPTION                       AS bc_code_description,
                try_cast(PROJECT_CREATE_DATE AS DATE)         AS project_create_date,
                try_cast(PROJECT_DEEMEDCOMPLETE_DATE AS DATE) AS project_deemed_complete_date,
                try_cast(APPROVAL_CREATE_DATE AS DATE)        AS approval_create_date,
                try_cast(APPROVAL_ISSUE_DATE AS DATE)         AS approval_issue_date,
                try_cast(APPROVAL_CLOSE_DATE AS DATE)         AS approval_close_date,
                try_cast(APPROVAL_EXPIRE_DATE AS DATE)        AS approval_expire_date,
                try_cast(APPROVAL_VALUATION AS DOUBLE)        AS valuation,
                try_cast(APPROVAL_STORIES AS DOUBLE)          AS stories,
                try_cast(APPROVAL_FLOOR_AREA AS DOUBLE)       AS floor_area,
                try_cast(APPROVAL_DU_NET_CHANGE AS INT)       AS du_net_change,
                try_cast(APPROVAL_ADU_TOTAL AS INT)           AS adu_total,
                try_cast(APPROVAL_JADU_TOTAL AS INT)          AS jadu_total,
                try_cast(APPROVAL_ADU_EXTREMELY_LOW AS INT)   AS adu_extremely_low,
                try_cast(APPROVAL_ADU_VERY_LOW AS INT)        AS adu_very_low,
                try_cast(APPROVAL_ADU_LOW AS INT)             AS adu_low,
                try_cast(APPROVAL_ADU_MODERATE AS INT)        AS adu_moderate,
                try_cast(APPROVAL_ADU_ABOVE_MODERATE AS INT)  AS adu_above_moderate,
                try_cast(GIS_LATITUDE AS DOUBLE)              AS raw_lat,
                try_cast(GIS_LONGITUDE AS DOUBLE)             AS raw_lng,
                source_kind,
                source_year
            FROM approvals_dedup
            WHERE PROJECT_ID IS NOT NULL      -- decision B: plan-reviewed work only
        ),
        coords AS (
            SELECT *,
                -- decision E: flip longitudes that lost their minus sign
                (raw_lng BETWEEN {-LNG_MAX} AND {-LNG_MIN}
                 AND raw_lat BETWEEN {LAT_MIN} AND {LAT_MAX})          AS coord_fixed,
                CASE WHEN raw_lng BETWEEN {-LNG_MAX} AND {-LNG_MIN} THEN -raw_lng
                     ELSE raw_lng END                                   AS lng_candidate
            FROM typed
        ),
        located AS (
            SELECT * EXCLUDE (lng_candidate),
                CASE WHEN raw_lat BETWEEN {LAT_MIN} AND {LAT_MAX}
                      AND lng_candidate BETWEEN {LNG_MIN} AND {LNG_MAX}
                     THEN raw_lat END AS lat,
                CASE WHEN raw_lat BETWEEN {LAT_MIN} AND {LAT_MAX}
                      AND lng_candidate BETWEEN {LNG_MIN} AND {LNG_MAX}
                     THEN lng_candidate END AS lng,
                CASE WHEN raw_lat IS NULL OR raw_lng IS NULL THEN 'missing'
                     WHEN NOT (raw_lat BETWEEN {LAT_MIN} AND {LAT_MAX}
                               AND lng_candidate BETWEEN {LNG_MIN} AND {LNG_MAX}) THEN 'out_of_bounds'
                     WHEN coord_fixed THEN 'fixed_sign'
                     ELSE 'ok' END AS coord_status
            FROM coords
        ),
        adu AS (
            SELECT *,
                -- the approval's own scope; project scope is shared by every sub-permit
                coalesce(approval_scope, project_scope, '') AS _text,
                approval_type IN ({sql_list(ADU_ELIGIBLE_TYPES)}) AS _eligible
            FROM located
        )
        SELECT * EXCLUDE (_text, _eligible),
            ST_Point(lng, lat) AS geom,
            -- ADU flags (decision C) + audit trail
            coalesce(adu_total, 0) > 0                         AS _by_adu_count,
            coalesce(jadu_total, 0) > 0                        AS _by_jadu_count,
            _eligible AND bc_code = '{ADU_BC_CODE}'            AS _by_bc_code,
            _eligible AND regexp_matches(_text, '{ADU_TEXT_RE}') AS _by_text,
            concat_ws(',',
                CASE WHEN coalesce(adu_total, 0) > 0 THEN 'adu_count' END,
                CASE WHEN coalesce(jadu_total, 0) > 0 THEN 'jadu_count' END,
                CASE WHEN _eligible AND bc_code = '{ADU_BC_CODE}' THEN 'bc_code_4333' END,
                CASE WHEN _eligible AND regexp_matches(_text, '{ADU_TEXT_RE}') THEN 'scope_text' END
            ) AS adu_match_reason,
            regexp_matches(_text, '{DETACHED_TEXT_RE}') AS scope_mentions_detached,
            -- timing
            CASE WHEN approval_issue_date >= project_create_date
                 THEN datediff('day', project_create_date, approval_issue_date) END AS days_to_issue,
            approval_issue_date < project_create_date AS issue_before_create,
            year(approval_create_date)                AS create_year,
            year(approval_issue_date)                 AS issue_year,
            year(approval_create_date) < {COHORT_START_YEAR} AS pre_2024_cohort
        FROM adu
    """)

    # status_group needs the data's "as of" date (latest date anywhere in the data)
    as_of = con.execute("""
        SELECT greatest(max(approval_create_date), max(approval_issue_date), max(approval_close_date))
        FROM permits_base WHERE approval_create_date <= current_date
    """).fetchone()[0]

    con.execute(f"""
        CREATE OR REPLACE TABLE permits_nozone AS
        SELECT * EXCLUDE (_by_adu_count, _by_jadu_count, _by_bc_code, _by_text),
            CASE WHEN _by_adu_count OR _by_jadu_count THEN 'high'
                 WHEN _by_bc_code AND _by_text THEN 'medium'
                 WHEN _by_bc_code OR _by_text THEN 'low' END AS adu_confidence,
            coalesce(
                CASE WHEN _by_adu_count OR _by_jadu_count THEN 'high'
                     WHEN _by_bc_code AND _by_text THEN 'medium'
                     WHEN _by_bc_code OR _by_text THEN 'low' END
                IN ({sql_list(ADU_COUNTED_CONFIDENCE)}), false) AS is_adu,
            datediff('day', coalesce(project_create_date, approval_create_date), DATE '{as_of}') AS age_days,
            CASE
                WHEN approval_issue_date IS NOT NULL THEN 'issued'
                WHEN approval_status IN ({sql_list(DEAD_STATUSES)}) THEN 'stalled_or_expired'
                WHEN datediff('day', coalesce(project_create_date, approval_create_date),
                              DATE '{as_of}') > {STALLED_DAYS} THEN 'stalled_or_expired'
                ELSE 'in_progress'
            END AS status_group,
            DATE '{as_of}' AS data_as_of
        FROM permits_base
    """)


def build_zoning(con: duckdb.DuckDBPyConnection, raw_dir: Path) -> None:
    con.execute(f"""
        CREATE OR REPLACE TABLE zoning AS
        SELECT OBJECTID AS zone_id,
               ZONE_NAME AS zone_code,
               regexp_extract(ZONE_NAME, '^([A-Z]+)', 1) AS zone_family,
               ORDNUM AS ordinance,
               geom,
               ST_SimplifyPreserveTopology(geom, {SIMPLIFY_TOLERANCE}) AS geom_simple,
               ST_Area(geom) AS area_deg2
        FROM ST_Read('{raw_dir}/Zoning_Base_SD.geojson')
        WHERE geom IS NOT NULL
    """)


def area_display_name(raw: str | None) -> str | None:
    """'MID-CITY:CITY HEIGHTS' -> 'City Heights (Mid-City)', 'MT HOPE' -> 'Mt Hope'."""
    if raw is None:
        return None
    raw = raw.strip()
    if raw in AREA_NAME_FIXES:
        return AREA_NAME_FIXES[raw]

    def title(s: str) -> str:
        return re.sub(r"[A-Za-z]+", lambda m: m.group(0).capitalize(), s.strip())

    if ":" in raw:
        parent, child = raw.split(":", 1)
        return f"{title(child)} ({title(parent)})"
    return title(raw)


def build_areas(con: duckdb.DuckDBPyConnection, raw_dir: Path) -> None:
    con.create_function("area_display_name", area_display_name, [VARCHAR], VARCHAR)
    parts = [
        # The files tag lon/lat differently (OGC:CRS84 vs EPSG:4326); drop the tag so they union.
        f"SELECT '{kind}' AS kind, area_display_name({col}) AS name, geom::GEOMETRY AS geom "
        f"FROM ST_Read('{raw_dir}/{file}')"
        for kind, (file, col) in AREA_SOURCES.items()
    ]
    con.execute(f"""
        CREATE OR REPLACE TABLE areas AS
        SELECT kind, name, geom, ST_Area(geom) AS area_deg2
        FROM ({" UNION ALL ".join(parts)})
        WHERE geom IS NOT NULL AND name IS NOT NULL
    """)
    con.remove_function("area_display_name")


def join_zones(con: duckdb.DuckDBPyConnection) -> None:
    # A point on a shared edge can hit two polygons; keep the smallest one.
    # Points geocoded to a street (right-of-way is unzoned) snap to the
    # nearest zone within ZONE_NEAREST_MAX_DEG. Port tidelands etc. stay null.
    con.execute(f"""
        CREATE OR REPLACE TABLE permits_zoned AS
        WITH inside AS (
            SELECT p.approval_id, z.zone_code, z.zone_family, 'contains' AS zone_join_method
            FROM permits_nozone p
            JOIN zoning z ON ST_Intersects(z.geom, p.geom)
            WHERE p.geom IS NOT NULL
            QUALIFY row_number() OVER (PARTITION BY p.approval_id ORDER BY z.area_deg2) = 1
        ),
        nearest AS (
            SELECT p.approval_id, z.zone_code, z.zone_family, 'nearest' AS zone_join_method
            FROM permits_nozone p
            JOIN zoning z ON ST_DWithin(z.geom, p.geom, {ZONE_NEAREST_MAX_DEG})
            WHERE p.geom IS NOT NULL
              AND p.approval_id NOT IN (SELECT approval_id FROM inside)
            QUALIFY row_number() OVER (PARTITION BY p.approval_id
                                       ORDER BY ST_Distance(z.geom, p.geom)) = 1
        ),
        hits AS (SELECT * FROM inside UNION ALL SELECT * FROM nearest)
        SELECT p.*, h.zone_code, h.zone_family, h.zone_join_method
        FROM permits_nozone p LEFT JOIN hits h USING (approval_id)
    """)
    con.execute("DROP TABLE permits_base; DROP TABLE permits_nozone; DROP TABLE approvals_dedup")


def join_areas(con: duckdb.DuckDBPyConnection) -> None:
    """Same rule as zones: containing area (smallest wins), else nearest within
    ZONE_NEAREST_MAX_DEG. Adds `community` and `neighborhood` (NULL outside)."""
    con.execute(f"""
        CREATE OR REPLACE TABLE permits AS
        WITH pts AS (SELECT approval_id, geom FROM permits_zoned WHERE geom IS NOT NULL),
        inside AS (
            SELECT p.approval_id, a.kind, a.name
            FROM pts p JOIN areas a ON ST_Intersects(a.geom, p.geom)
            QUALIFY row_number() OVER (PARTITION BY p.approval_id, a.kind ORDER BY a.area_deg2) = 1
        ),
        nearest AS (
            SELECT p.approval_id, a.kind, a.name
            FROM pts p JOIN areas a ON ST_DWithin(a.geom, p.geom, {ZONE_NEAREST_MAX_DEG})
            WHERE NOT EXISTS (SELECT 1 FROM inside i WHERE i.approval_id = p.approval_id AND i.kind = a.kind)
            QUALIFY row_number() OVER (PARTITION BY p.approval_id, a.kind ORDER BY ST_Distance(a.geom, p.geom)) = 1
        ),
        hits AS (SELECT * FROM inside UNION ALL SELECT * FROM nearest)
        SELECT z.*, c.name AS community, n.name AS neighborhood
        FROM permits_zoned z
        LEFT JOIN hits c ON c.approval_id = z.approval_id AND c.kind = 'community'
        LEFT JOIN hits n ON n.approval_id = z.approval_id AND n.kind = 'neighborhood'
    """)
    con.execute("DROP TABLE permits_zoned")
    con.execute("CREATE INDEX permits_id ON permits (approval_id)")


def build_aggregates(con: duckdb.DuckDBPyConnection) -> None:
    """Aggregate views over the default cohort (approvals created 2024+).
    Columns prefixed appr_ count approvals; proj_ count projects (see rollup.py)."""
    cohort = "(SELECT * FROM permits WHERE NOT pre_2024_cohort)"
    for name, key in [
        ("zone_code", "zone_code"),
        ("zone_family", "zone_family"),
        ("approval_type", "approval_type"),
        ("year", "create_year"),
        ("community", "community"),
        ("neighborhood", "neighborhood"),
    ]:
        con.execute(f"""
            CREATE OR REPLACE VIEW agg_by_{name} AS
            WITH a AS (
                SELECT {key}, {metrics("appr_")},
                       count(*) FILTER (WHERE is_adu)                   AS n_adu_approvals,
                       count(DISTINCT project_id) FILTER (WHERE is_adu) AS n_adu_projects
                FROM {cohort} c GROUP BY {key}
            ),
            p AS (
                SELECT {key}, {metrics("proj_")}
                FROM ({project_rollup(cohort, (key,))}) r GROUP BY {key}
            )
            SELECT * FROM a JOIN p USING ({key}) ORDER BY appr_n DESC
        """)


def show(con, title: str, sql: str) -> None:
    print(f"\n== {title}")
    print(con.execute(sql).fetchdf().to_string(index=False))


def quality_report(con: duckdb.DuckDBPyConnection) -> None:
    show(
        con,
        "Row counts",
        """
        SELECT (SELECT count(*) FROM raw_approvals)                          AS raw_rows,
               (SELECT count(DISTINCT APPROVAL_ID) FROM raw_approvals)       AS unique_approvals,
               (SELECT count(*) FROM permits)                                AS permits_rows,
               (SELECT count(*) FROM permits WHERE NOT pre_2024_cohort)      AS cohort_2024plus,
               (SELECT count(*) FROM zoning)                                 AS zoning_polygons,
               (SELECT any_value(data_as_of) FROM permits)                   AS data_as_of
    """,
    )
    show(
        con,
        "Null rates in permits (%)",
        """
        SELECT """
        + ", ".join(
            f"round(100 * avg(({c} IS NULL)::INT), 1) AS {c}"
            for c in [
                "project_create_date",
                "approval_issue_date",
                "geom",
                "zone_code",
                "valuation",
                "processing_code",
                "approval_scope",
                "project_scope",
            ]
        )
        + " FROM permits",
    )
    show(con, "Coordinate status", "SELECT coord_status, count(*) n FROM permits GROUP BY 1 ORDER BY 2 DESC")
    show(
        con,
        "ADU match reasons",
        """
        SELECT adu_confidence, is_adu, adu_match_reason, count(*) n FROM permits
        WHERE adu_confidence IS NOT NULL GROUP BY ALL ORDER BY 1, 4 DESC""",
    )
    show(
        con,
        "ADU totals",
        """
        SELECT count(*) FILTER (WHERE is_adu) adu_approvals,
               count(DISTINCT project_id) FILTER (WHERE is_adu) adu_projects,
               count(*) FILTER (WHERE is_adu AND NOT pre_2024_cohort) adu_approvals_2024plus
        FROM permits""",
    )
    show(
        con,
        "Status groups (2024+ cohort)",
        """
        SELECT status_group, count(*) n, count(*) FILTER (WHERE is_adu) n_adu
        FROM permits WHERE NOT pre_2024_cohort GROUP BY 1 ORDER BY 2 DESC""",
    )
    show(
        con,
        "Zone join",
        """
        SELECT coalesce(zone_join_method, CASE WHEN geom IS NULL THEN 'no_location' ELSE 'unjoined' END) method,
               count(*) n FROM permits GROUP BY 1 ORDER BY 2 DESC""",
    )
    show(
        con,
        "Other flags",
        """
        SELECT count(*) FILTER (WHERE issue_before_create) issue_before_create,
               count(*) FILTER (WHERE coalesce(adu_total,0) < 0 OR coalesce(jadu_total,0) < 0) negative_adu_counts
        FROM permits""",
    )
    adu = "(SELECT * FROM permits WHERE is_adu AND NOT pre_2024_cohort)"
    show(
        con,
        "Top 10 zones by ADU projects (2024+ cohort) -- per project | per approval",
        f"""
        WITH p AS (SELECT zone_code, {metrics("p_")} FROM ({project_rollup(adu, ("zone_code",))}) r GROUP BY 1),
             a AS (SELECT zone_code, {metrics("a_")} FROM {adu} x GROUP BY 1)
        SELECT zone_code, p_n AS projects, p_median_days_to_issue AS proj_median_days,
               p_p75_days_to_issue AS proj_p75_days, p_pct_issued AS proj_pct_issued,
               p_pct_stalled AS proj_pct_stalled,
               a_n AS approvals, a_median_days_to_issue AS appr_median_days, a_pct_stalled AS appr_pct_stalled
        FROM p JOIN a USING (zone_code) ORDER BY projects DESC LIMIT 10""",
    )
    show(
        con,
        "Area join (permits with a location)",
        """
        SELECT count(*) AS located,
               count(neighborhood) AS with_neighborhood, count(community) AS with_community
        FROM permits WHERE geom IS NOT NULL""",
    )
    show(
        con,
        "Top 10 neighborhoods by ADU projects (2024+ cohort, per project)",
        f"""
        SELECT neighborhood, any_value(community) AS community, {metrics()}
        FROM ({project_rollup(adu, ("neighborhood", "community"))}) r
        GROUP BY 1 ORDER BY n DESC LIMIT 10""",
    )


def build(raw_dir: Path = RAW_DIR, db_path: Path = DB_PATH, report: bool = True) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = db_path.with_suffix(".building.duckdb")
    tmp_path.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp_path))
    con.execute("INSTALL spatial; LOAD spatial;")
    steps = [
        ("load_raw", lambda: load_raw(con, raw_dir)),
        ("dedupe", lambda: dedupe(con)),
        ("build_permits", lambda: build_permits(con)),
        ("build_zoning", lambda: build_zoning(con, raw_dir)),
        ("join_zones", lambda: join_zones(con)),
        ("build_areas", lambda: build_areas(con, raw_dir)),
        ("join_areas", lambda: join_areas(con)),
        ("build_aggregates", lambda: build_aggregates(con)),
    ]
    for name, run in steps:
        if report:
            print(f"-> {name}")
        run()
    if report:
        quality_report(con)
    con.execute("DROP TABLE raw_approvals")
    con.close()
    tmp_path.replace(db_path)  # swap in atomically so a running API never sees a half-built file
    if report:
        print(f"\nWrote {db_path}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    ap.add_argument("--db", type=Path, default=DB_PATH)
    args = ap.parse_args()
    build(args.raw_dir, args.db)
    return 0


if __name__ == "__main__":
    sys.exit(main())
