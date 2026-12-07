"""SQL fragments shared by the pipeline's aggregate views and the API's /stats.

Every stat is reported two ways:
  - per approval: each permit row counts once
  - per project:  approvals are first rolled up to one row per project, so a
                  project with 30 ADU building permits counts once

Project rollup rules (applied to whatever approvals matched the filters):
  status_group  issued if any approval was issued; else in_progress if any is
                still in progress; else stalled_or_expired
  days_to_issue days from project create to its FIRST issued approval
"""

SMALL_SAMPLE = 20  # fewer projects than this => answers must say the sample is small


def metrics(prefix: str = "") -> str:
    """Aggregate expressions over rows that have days_to_issue + status_group."""
    return f"""
        count(*)                                                        AS {prefix}n,
        count(days_to_issue)                                            AS {prefix}n_with_days,
        median(days_to_issue)                                           AS {prefix}median_days_to_issue,
        quantile_cont(days_to_issue, 0.75)                              AS {prefix}p75_days_to_issue,
        round(100 * avg((status_group = 'issued')::INT), 1)             AS {prefix}pct_issued,
        round(100 * avg((status_group = 'stalled_or_expired')::INT), 1) AS {prefix}pct_stalled
    """


def project_rollup(source: str, keys: tuple[str, ...] = ()) -> str:
    """One row per (project_id, *keys) over `source` (a table name or subquery)."""
    key_cols = "".join(f", {k}" for k in keys)
    return f"""
        SELECT project_id{key_cols},
               count(*)                         AS n_approvals,
               min(project_create_date)         AS project_create_date,
               min(approval_issue_date)         AS first_issue_date,
               min(days_to_issue)               AS days_to_issue,
               CASE WHEN bool_or(status_group = 'issued')      THEN 'issued'
                    WHEN bool_or(status_group = 'in_progress') THEN 'in_progress'
                    ELSE 'stalled_or_expired' END AS status_group
        FROM {source}
        GROUP BY project_id{key_cols}
    """
