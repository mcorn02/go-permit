"""Aggregate stats for a filter set, per approval and per project."""

import re

import duckdb

from api.db import rows
from api.filters import PermitFilters, where_clause
from api.locations import zone_label
from pipeline.rollup import SMALL_SAMPLE, metrics, project_rollup


def _clean(d: dict) -> dict:
    return {k: (float(v) if isinstance(v, float) else v) for k, v in d.items()}


def compute_stats(cur: duckdb.DuckDBPyConnection, f: PermitFilters) -> dict:
    where, params = where_clause(f)
    filtered = f"(SELECT * FROM permits {where})"

    approvals = rows(cur, f"SELECT {metrics()} FROM {filtered} x", params)[0]
    projects = rows(cur, f"SELECT {metrics()} FROM ({project_rollup(filtered)}) r", params)[0]

    appr_year = rows(cur, f"SELECT create_year AS year, {metrics()} FROM {filtered} x GROUP BY 1", params)
    proj_year = rows(
        cur,
        f"SELECT create_year AS year, {metrics()} FROM ({project_rollup(filtered, ('create_year',))}) r GROUP BY 1",
        params,
    )
    by_proj = {r.pop("year"): r for r in proj_year}
    by_year = []
    for r in sorted(appr_year, key=lambda r: (r["year"] is None, r["year"])):
        year = r.pop("year")
        by_year.append({"year": year, "approvals": _clean(r), "projects": _clean(by_proj.get(year, {}))})

    as_of = cur.execute("SELECT any_value(data_as_of) FROM permits").fetchone()[0]
    return {
        "approvals": _clean(approvals),
        "projects": _clean(projects),
        "by_year": by_year,
        "small_sample": projects["n"] < SMALL_SAMPLE,
        "small_sample_threshold": SMALL_SAMPLE,
        "data_as_of": as_of,
    }


# Chat comparisons: per-project metrics for each group.
GROUP_COLUMNS = {
    "neighborhood": "neighborhood",
    "community": "community",
    "zone_family": "zone_family",
    "zone_code": "zone_code",
    "year": "create_year",
    "approval_type": "approval_type",
    "processing_code": "processing_code",
    "project_kind": "project_kind",
}
RANK_SQL = {
    "n": "n",
    "n_stalled": "n_stalled",
    "pct_stalled": "pct_stalled",
    "median_days_to_issue": "median_days_to_issue",
}


def compute_grouped_stats(
    cur: duckdb.DuckDBPyConnection, f: PermitFilters, group_by: str, rank_by: str = "n", limit: int = 15
) -> dict:
    """Per-project metrics for each value of `group_by`, best `rank_by` first.
    Rate rankings (pct_stalled, median) skip groups below the small-sample size,
    so a 1-project zone can't top the list at 100%."""
    col = GROUP_COLUMNS[group_by]  # whitelisted: never user text
    order = RANK_SQL[rank_by]
    where, params = where_clause(f)
    filtered = f"(SELECT * FROM permits {where})"
    min_n = SMALL_SAMPLE if rank_by in ("pct_stalled", "median_days_to_issue") else 1
    groups = rows(
        cur,
        f"""SELECT {col} AS "group", {metrics()},
                   count(*) FILTER (WHERE status_group = 'stalled_or_expired') AS n_stalled
            FROM ({project_rollup(filtered, (col,))}) r
            WHERE {col} IS NOT NULL
            GROUP BY 1 HAVING count(*) >= ?
            ORDER BY {order} DESC NULLS LAST, n DESC LIMIT ?""",
        [*params, min_n, limit],
    )
    for g in groups:
        g["small_sample"] = g["n"] < SMALL_SAMPLE
    _describe_groups(cur, f, group_by, groups)
    return {"group_by": group_by, "rank_by": rank_by, "min_projects": min_n, "groups": [_clean(g) for g in groups]}


def top_neighborhoods(cur: duckdb.DuckDBPyConnection, f: PermitFilters, k: int = 3) -> list[dict]:
    """Neighborhoods with the most matching projects, so answers can say where."""
    where, params = where_clause(f)
    return rows(
        cur,
        f"""SELECT neighborhood AS name, any_value(community) AS community,
                   count(DISTINCT project_id) AS projects
            FROM permits {where} {"AND" if where else "WHERE"} neighborhood IS NOT NULL
            GROUP BY 1 ORDER BY projects DESC, name LIMIT ?""",
        [*params, k],
    )


def _describe_groups(cur: duckdb.DuckDBPyConnection, f: PermitFilters, group_by: str, groups: list[dict]) -> None:
    """Make group rows readable: zones get a plain label and their top
    neighborhoods; neighborhoods get their community planning area."""
    if not groups:
        return
    keys = [g["group"] for g in groups]
    marks = ", ".join("?" for _ in keys)
    where, params = where_clause(f)
    filtered = f"(SELECT * FROM permits {where})"
    if group_by in ("zone_code", "zone_family"):
        col = GROUP_COLUMNS[group_by]
        recs = rows(
            cur,
            f"""SELECT {col} AS g, neighborhood AS name, count(DISTINCT project_id) AS projects
                FROM {filtered} x WHERE neighborhood IS NOT NULL AND {col} IN ({marks})
                GROUP BY 1, 2
                QUALIFY row_number() OVER (PARTITION BY {col} ORDER BY count(DISTINCT project_id) DESC, name) <= 3
                ORDER BY 1, 3 DESC""",
            [*params, *keys],
        )
        for g in groups:
            family = g["group"] if group_by == "zone_family" else re.match(r"[A-Z]*", str(g["group"])).group(0)
            g["zone_label"] = zone_label(family)
            g["top_neighborhoods"] = [r["name"] for r in recs if r["g"] == g["group"]]
    elif group_by == "neighborhood":
        recs = rows(
            cur,
            f"""SELECT neighborhood AS g, mode(community) AS community FROM permits
                WHERE neighborhood IN ({marks}) GROUP BY 1""",
            keys,
        )
        community = {r["g"]: r["community"] for r in recs}
        for g in groups:
            g["community"] = community.get(g["group"])
