import pytest
from fastapi.testclient import TestClient

from csearch.api import app as app_module
from csearch.api import deps
from csearch.api.config import Settings
from csearch.api.deps import Services
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType

pytestmark = pytest.mark.live

TENANT = {"X-Tenant-Id": "acme"}
COLLECTION = "catalog_test_v1"


@pytest.fixture()
def services(db, solr_url) -> Services:
    """Real Postgres and real Solr. Spec 7 forbids mocks here -- the whole point
    of these tests is that the wiring works, and wiring is exactly what a mock
    replaces."""
    svc = Services(Settings(dsn=str(db.url), solr_url=solr_url, collection=COLLECTION))
    # Point the process-wide singleton at the test instance for the duration.
    #
    # deps.set_services, NOT `app_module._services = svc`. That attribute was
    # read by app.py until the singleton moved into deps for the workbench to
    # share; afterwards the assignment was dead and these tests silently ran
    # against the AMBIENT Services instead. They stayed green only because the
    # dev defaults matched what the fixture asked for.
    deps.set_services(svc)
    yield svc
    deps.reset_services()


@pytest.fixture()
def client(services) -> TestClient:
    return TestClient(app_module.create_app())


def _product(sku: str, title: str) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": title}, brand="Generic"),
    )


@pytest.fixture()
def seeded(services):
    adapter = services.adapter
    adapter.delete_by_query(COLLECTION, "*:*")
    adapter.upsert(
        [
            _product("S1", "Running Shoe"),
            _product("S2", "Running Shoe Pro"),
            _product("S3", "Trail Sandal"),
        ],
        COLLECTION,
    )
    adapter.commit(COLLECTION)
    yield
    adapter.delete_by_query(COLLECTION, "*:*")
