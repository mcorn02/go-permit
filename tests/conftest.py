import duckdb
import pytest
from fastapi.testclient import TestClient

from api import db as api_db
from pipeline.build import build
from tests.fixture_data import write_raw


@pytest.fixture(scope="session")
def fixture_db(tmp_path_factory):
    root = tmp_path_factory.mktemp("data")
    write_raw(root / "raw")
    path = root / "permits.duckdb"
    build(root / "raw", path, report=False)
    return path


@pytest.fixture(scope="session")
def con(fixture_db):
    c = duckdb.connect(str(fixture_db), read_only=True)
    c.execute("LOAD spatial")
    yield c
    c.close()


@pytest.fixture(scope="session")
def client(fixture_db):
    mp = pytest.MonkeyPatch()
    mp.setenv("PERMITS_DB", str(fixture_db))
    api_db.reset()
    from api.main import app

    with TestClient(app) as c:
        yield c
    api_db.reset()
    mp.undo()


@pytest.fixture
def permit(con):
    def get(approval_id: str) -> dict | None:
        res = con.execute(
            "SELECT * EXCLUDE (geom), geom IS NOT NULL AS has_geom FROM permits WHERE approval_id = ?", [approval_id]
        )
        cols = [d[0] for d in res.description]
        r = res.fetchone()
        return dict(zip(cols, r, strict=True)) if r else None

    return get
