"""Aggregate stats for a filter set, per approval and per project."""

import duckdb

from api.db import rows
from api.filters import PermitFilters, where_clause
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
