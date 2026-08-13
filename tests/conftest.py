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


class InMemoryPageRepository:
    """A PageRepository that is not Postgres.

    Lives in conftest so both the protocol tests and the PageStage tests can use
    it: `tests` is not a package, so one test module cannot import another.

    Not a mock -- it is a real, working store. Having two genuine
    implementations of PageRepository from day one is the only way to find out
    whether the interface was drawn in the right place.
    """

    def __init__(self) -> None:
        self._pages: dict[tuple[str, str, str], object] = {}

    def put(self, page) -> None:
        self._pages[(page.tenant_id, page.site_id, page.trigger.key())] = page

    def get_by_trigger(self, tenant_id: str, site_id: str, trigger):
        return self._pages.get((tenant_id, site_id, trigger.key()))

    def list_active(self, tenant_id: str, site_id: str) -> list:
        return sorted(
            (
                page
                for (tenant, site, _), page in self._pages.items()
                if tenant == tenant_id and site == site_id and page.status.value == "active"
            ),
            key=lambda p: p.trigger.key(),
        )


@pytest.fixture()
def pages_repo() -> InMemoryPageRepository:
    return InMemoryPageRepository()
