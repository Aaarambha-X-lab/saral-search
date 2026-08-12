"""Tenancy is a security boundary, not a convenience field.

Anyone who can name their own tenant can read another tenant's catalogue and
write another tenant's merchandising rules. Every test here is about that.
"""

import pytest
from tests.api.conftest import TENANT

pytestmark = pytest.mark.live

OTHER = {"X-Tenant-Id": "rival"}


def test_a_missing_tenant_header_is_rejected(client):
    assert client.post("/search", json={"q": "x"}).status_code == 400
    assert client.get("/rules").status_code == 400


def test_tenant_id_in_the_body_is_refused_outright(client, seeded):
    """Not ignored -- REFUSED. A silently dropped tenant_id looks like it
    worked, which is exactly how a caller ends up believing it scoped a query
    that was never scoped."""
    r = client.post(
        "/search", json={"q": "running", "tenant_id": "victim"}, headers=TENANT
    )
    assert r.status_code == 422


def test_the_header_decides_the_tenant(client, seeded):
    body = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert body["diag"]["tenant"] == "acme"


def test_a_rule_written_by_one_tenant_is_invisible_to_another(client):
    client.put(
        "/rules/mine",
        json={
            "conditions": [{"kind": "always"}],
            "effects": [{"kind": "pin", "doc_ids": ["X"]}],
        },
        headers=TENANT,
    )
    assert client.get("/rules", headers=TENANT).json() != []
    assert client.get("/rules", headers=OTHER).json() == []
    assert client.get("/rules/mine", headers=OTHER).status_code == 404


def test_one_tenants_pin_does_not_affect_another_tenants_search(client, seeded):
    """The end-to-end version: the leak that would actually hurt."""
    baseline = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    first = baseline["layout"][0]["results"][0]["doc_id"]

    client.put(
        "/rules/rival-pin",
        json={
            "conditions": [{"kind": "query_is", "value": "running"}],
            "effects": [{"kind": "pin", "doc_ids": ["acme!US!S2"]}],
        },
        headers=OTHER,
    )

    after = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert after["layout"][0]["results"][0]["doc_id"] == first
    assert after["diag"]["rules_fired"] == []


def test_a_synonym_is_tenant_scoped_too(client, seeded):
    client.put(
        "/synonyms/footwear", json={"terms": ["sneakers", "shoe"]}, headers=OTHER
    )
    body = client.post("/search", json={"q": "sneakers"}, headers=TENANT).json()
    assert body["total"] == 0, "another tenant's synonym expanded our query"
