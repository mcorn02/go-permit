"""Read-only DuckDB access. One shared database handle; a cursor per request
(DuckDB cursors are safe to use from FastAPI's worker threads)."""

import os
import threading
from collections.abc import Iterator
from pathlib import Path

import duckdb

from pipeline.sources import DB_PATH

_lock = threading.Lock()
_con: duckdb.DuckDBPyConnection | None = None


def db_path() -> Path:
    return Path(os.environ.get("PERMITS_DB", DB_PATH))


def _connection() -> duckdb.DuckDBPyConnection:
    global _con
    with _lock:
        if _con is None:
            path = db_path()
            if not path.exists():
                raise RuntimeError(f"{path} not found; run `make data` first")
            _con = duckdb.connect(str(path), read_only=True)
            _con.execute("INSTALL spatial; LOAD spatial;")
        return _con


def reset() -> None:
    """Close the shared connection (tests point PERMITS_DB elsewhere)."""
    global _con
    with _lock:
        if _con is not None:
            _con.close()
        _con = None


def get_cursor() -> Iterator[duckdb.DuckDBPyConnection]:
    cur = _connection().cursor()
    try:
        cur.execute("LOAD spatial;")
        yield cur
    finally:
        cur.close()


def rows(cur: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> list[dict]:
    res = cur.execute(sql, params or [])
    cols = [d[0] for d in res.description]
    return [dict(zip(cols, r, strict=True)) for r in res.fetchall()]
