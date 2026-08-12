import os

import pytest
from sqlalchemy import create_engine, text

TEST_DSN = os.environ.get(
    "CSEARCH_TEST_DSN", "postgresql+psycopg://localhost/csearch_test"
)
SOLR_URL = os.environ.get("CSEARCH_SOLR_URL", "http://localhost:8983/solr")


@pytest.fixture(scope="session")
def engine():
    """Live Postgres. Run ./ops/bin/start-dev.sh first."""
    eng = create_engine(TEST_DSN, future=True)
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"Postgres not available at {TEST_DSN}: {exc}")
    return eng


# NOTE: live-DB tests are NOT parallel-safe — drop_all/create_all would race across
# workers. Do not add pytest-xdist (-n) without redesigning this fixture.
@pytest.fixture()
def db(engine):
    from csearch.fragments.schema import metadata

    metadata.drop_all(engine)
    metadata.create_all(engine)
    yield engine
    metadata.drop_all(engine)


@pytest.fixture(scope="session")
def solr_url():
    import httpx

    try:
        r = httpx.get(f"{SOLR_URL}/admin/info/system", timeout=5.0)
        r.raise_for_status()
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"Solr not available at {SOLR_URL}: {exc}")
    return SOLR_URL
