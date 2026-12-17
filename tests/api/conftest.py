import pytest
from fastapi.testclient import TestClient

from csearch.api import app as app_module
from csearch.api import deps
from csearch.api.config import Settings
from csearch.api.deps import Services
from csearch.auth.model import Scope as AuthScope
from csearch.model.document import CPD, Content, Identity, Price, Scope
from csearch.model.enums import RecordType

pytestmark = pytest.mark.live

# Kept as an EMPTY dict so the many `headers=TENANT` call sites still read
# correctly after authentication moved to the client fixture. Tenancy is no
# longer something a request can state -- it comes from the credential.
TENANT: dict[str, str] = {}
COLLECTION = "catalog_test_v1"


@pytest.fixture()
def services(db, solr_url) -> Services:
    """Real Postgres and real Solr. Spec 7 forbids mocks here -- the whole point
    of these tests is that the wiring works, and wiring is exactly what a mock
    replaces."""
    svc = Services(Settings(
            dsn=db.url.render_as_string(hide_password=False),
            solr_url=solr_url,
            collection=COLLECTION,
            # Behavioural capture is off without one, so the event tests would
            # otherwise skip silently and prove nothing.
            event_pepper="test-pepper-not-a-real-secret",
            allow_anonymous_search=False,
        ))
    # Point the process-wide singleton at the test instance for the duration.
    #
    # deps.set_services, NOT `app_module._services = svc`. That attribute was
    # read by app.py until the singleton moved into deps for the workbench to
    # share; afterwards the assignment was dead and these tests silently ran
    # against the AMBIENT Services instead. They stayed green only because the
    # dev defaults matched what the fixture asked for.
    deps.set_services(svc)

    # A PROVISIONED tenant: `rules` and `cms` are what a customer who bought the
    # merchandising tier has. Without this every api test would silently exercise a
    # core-only pipeline, and the merchandising tests would fail for a reason that
    # has nothing to do with merchandising.
    #
    # 🔴 Deliberately NOT all-on. `rerank`, `signals`, `recommend` and
    # `personalize` stay off here, so a test that needs one has to say so -- and
    # tests/api/test_pipeline_from_resolution.py proves the gating itself against a
    # tenant with NO rows at all.
    from csearch.capability.resolve import PipelineKey
    from csearch.capability.store import TenantCapabilityStore

    store = TenantCapabilityStore(svc.engine)
    for tenant in ("acme", "rival"):
        for name in ("rules", "cms", "semantic", "signals", "recommend"):
            store.set(PipelineKey(tenant), name, True, actor="test-fixture")
        # `signals` is privacy_sensitive: it needs an explicit DPIA acknowledgement
        # as well as the pepper above, or the privacy gate keeps it unavailable.
        # That is consistent with this fixture already setting event_pepper so the
        # event tests do not skip silently.
        store.acknowledge(tenant, "signals", actor="test-fixture")

    yield svc
    deps.reset_services()


def _bearer(services, tenant_id: str, scopes, sites=None) -> dict[str, str]:
    """Issue a real key and return the header that presents it.

    A real key, not a stub: these tests should exercise the same verification
    path production does, and a fake principal would prove nothing about it.
    """
    _, secret = services.auth.issue(tenant_id, scopes, sites=sites)
    return {"Authorization": f"Bearer {secret}"}


@pytest.fixture()
def client(services) -> TestClient:
    """Authenticated as tenant `acme` with both scopes.

    Auth lives on the CLIENT rather than on each request so that the several
    hundred existing tests stay about what they were testing. The auth
    behaviour itself -- missing, wrong, scoped, site-restricted -- is covered
    explicitly in test_tenancy.py, where it can be seen.
    """
    return TestClient(
        app_module.create_app(),
        headers=_bearer(services, "acme", [AuthScope.SEARCH, AuthScope.ADMIN]),
    )


@pytest.fixture()
def unprovisioned_client(services) -> TestClient:
    """A tenant with NO capability rows at all.

    The `client` fixture provisions rules+cms+semantic, so capability GATING can
    only be observed through a tenant that has nothing. Without this fixture the
    suite would show capabilities being provisioned and never being withheld.
    """
    return TestClient(
        app_module.create_app(),
        headers=_bearer(services, "bare", [AuthScope.SEARCH, AuthScope.ADMIN]),
    )


@pytest.fixture()
def rival_client(services) -> TestClient:
    """A different tenant, fully authorised WITHIN its own tenant."""
    return TestClient(
        app_module.create_app(),
        headers=_bearer(services, "rival", [AuthScope.SEARCH, AuthScope.ADMIN]),
    )


@pytest.fixture()
def search_only_client(services) -> TestClient:
    """What a storefront actually holds: read, and nothing else."""
    return TestClient(
        app_module.create_app(), headers=_bearer(services, "acme", [AuthScope.SEARCH])
    )


@pytest.fixture()
def us_only_client(services) -> TestClient:
    """A key restricted to one site."""
    return TestClient(
        app_module.create_app(),
        headers=_bearer(services, "acme", [AuthScope.SEARCH, AuthScope.ADMIN], sites=["US"]),
    )


@pytest.fixture()
def anonymous_client(services) -> TestClient:
    """No credential at all."""
    return TestClient(app_module.create_app())


def _product(sku: str, title: str) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": title}, brand="Generic"),
    )


def _suggest_product(tenant: str, sku: str, title: str,
                     excluded: bool = False,
                     price: "Price | None" = None) -> CPD:
    """A product for the autocomplete tests, in two tenants and with one the
    merchandiser hid -- the two boundaries a second retrieval path can leak.

    `price` is optional and DISCOUNTED where supplied, because a product whose
    sale price equals its list price cannot tell the two apart, and the agent
    surface was returning the wrong one of them.
    """
    from csearch.model.document import Merchandising

    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id=tenant, site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": title}, brand="Generic"),
        merchandising=Merchandising(exclude_from_search=excluded),
        prices=[price] if price else [],
    )


@pytest.fixture()
def suggest_catalogue(services):
    adapter = services.adapter
    adapter.delete_by_query(COLLECTION, "*:*")
    adapter.upsert(
        [
            # Priced in EUR and on sale, so the agent surface has to carry both
            # the currency and the original -- it carried neither until
            # 2026-08-16.
            _suggest_product("acme", "Q1", "Quixotic Ceiling Fan",
                             price=Price(price_group="default", currency="EUR",
                                         list_price=80.0, sale_price=60.0)),
            _suggest_product("acme", "Q2", "Quixotic Hidden Prototype",
                             excluded=True),
            _suggest_product("rival", "Q3", "Quixotic Rival Widget"),
        ],
        COLLECTION,
    )
    adapter.commit(COLLECTION)
    yield
    adapter.delete_by_query(COLLECTION, "*:*")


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
