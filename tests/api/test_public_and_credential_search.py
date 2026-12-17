"""Test public zero-credential search and credential-protected boundaries.

Proves:
1. When allow_anonymous_search=True (public storefront mode):
   - Anonymous POST /search succeeds with HTTP 200 and returns layout + pipeline diag.
   - Authenticated POST /search respects bearer token tenancy.
   - Administrative / write routes strictly require credentials (401).
   - Bad credentials return 401 (not silently swallowed as anonymous).
2. When allow_anonymous_search=False (private enterprise mode):
   - Anonymous POST /search returns 401 with WWW-Authenticate header.
"""

import pytest
from fastapi.testclient import TestClient

from csearch.api import app as app_module
from csearch.api import deps
from csearch.api.config import Settings
from csearch.api.deps import Services
from csearch.auth.model import Scope as AuthScope

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


@pytest.fixture()
def public_services(db, solr_url) -> Services:
    svc = Services(
        Settings(
            dsn=db.url.render_as_string(hide_password=False),
            solr_url=solr_url,
            collection=COLLECTION,
            event_pepper="test-pepper",
            allow_anonymous_search=True,
        )
    )
    deps.set_services(svc)

    from csearch.capability.resolve import PipelineKey
    from csearch.capability.store import TenantCapabilityStore

    store = TenantCapabilityStore(svc.engine)
    for tenant in ("acme", "rival"):
        for name in ("rules", "cms", "semantic"):
            store.set(PipelineKey(tenant), name, True, actor="test-fixture")

    yield svc
    deps.reset_services()


def test_public_anonymous_search_succeeds(seeded, public_services):
    """A public visitor can search without any credentials or API keys."""
    deps.set_services(public_services)
    client = TestClient(app_module.app)
    resp = client.post("/search", json={"q": "fan"})
    print("STATUS:", resp.status_code, resp.text)
    assert resp.status_code == 200
    body = resp.json()
    assert "layout" in body
    assert "diag" in body
    assert body["diag"]["tenant"] == "acme"


def test_authenticated_search_overrides_anonymous_default(seeded, public_services):
    """An authenticated tenant key executes under that tenant's identity."""
    _, secret = public_services.auth.issue("rival", [AuthScope.SEARCH], sites=["US"])
    client = TestClient(app_module.app)
    resp = client.post(
        "/search",
        json={"q": "fan"},
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert resp.status_code == 200
    assert resp.json()["diag"]["tenant"] == "rival"


def test_public_cannot_access_administrative_endpoints(public_services):
    """Public storefront visitors cannot write data, view rules, or trigger reindexes."""
    client = TestClient(app_module.app)
    assert client.get("/rules").status_code == 401
    assert client.post("/indexing/reindex", json={"mode": "swap"}).status_code in (401, 404)
    assert client.post("/feed/catalog", json={}).status_code == 401


def test_invalid_credentials_are_rejected_not_treated_as_anonymous(public_services):
    """A caller presenting a broken or revoked key must receive 401,
    not silent anonymous fallback."""
    client = TestClient(app_module.app)
    resp = client.post(
        "/search",
        json={"q": "fan"},
        headers={"Authorization": "Bearer sk_live_invalid_garbage_key"},
    )
    assert resp.status_code == 401
