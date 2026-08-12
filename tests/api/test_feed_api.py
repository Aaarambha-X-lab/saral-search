"""Feed ingestion over HTTP -- the write path the platform had no entry point for."""

import pytest
from tests.api.conftest import TENANT

pytestmark = pytest.mark.live


def _catalog(sku: str, title: str) -> dict:
    return {"record_type": "simple", "product_id": sku, "sku": sku,
            "site_id": "US", "catalog_id": "master", "locale": "en-US",
            "title": {"en-US": title}, "brand": "Magellan"}


def _batch(source="pim", batch_id="b1", records=None) -> dict:
    return {"source_id": source, "batch_id": batch_id, "records": records or []}


def test_a_catalog_feed_makes_a_product_searchable(client, services):
    services.adapter.delete_by_query("catalog_test_v1", "*:*")
    r = client.post("/feed/catalog", headers=TENANT, json=_batch(records=[
        {"resolution_key": "GTIN:1", "source_version": 1,
         "payload": _catalog("S1", "Laguna Madre Fishing Shirt")}]))
    assert r.status_code == 200 and r.json()["accepted"] == 1

    found = client.post("/search", headers=TENANT, json={"q": "laguna"}).json()
    assert found["total"] == 1


def test_a_stale_replay_reports_dropped_stale_over_http(client, services):
    """The response must say so. Reading 'accepted: 0' alone, a source would
    assume a bug rather than a correctly-refused replay."""
    services.adapter.delete_by_query("catalog_test_v1", "*:*")
    rec = {"resolution_key": "GTIN:1", "source_version": 100,
           "payload": _catalog("S1", "New")}
    client.post("/feed/catalog", headers=TENANT, json=_batch(records=[rec]))
    body = client.post("/feed/catalog", headers=TENANT, json=_batch(
        batch_id="b2", records=[{**rec, "source_version": 50,
                                 "payload": _catalog("S1", "OLD")}])).json()
    assert body["accepted"] == 0 and body["dropped_stale"] == 1


def test_an_unknown_source_is_400_not_a_silent_accept(client):
    r = client.post("/feed/catalog", headers=TENANT, json=_batch(
        source="mystery", records=[{"resolution_key": "GTIN:1", "source_version": 1,
                                    "payload": _catalog("S1", "x")}]))
    assert r.status_code == 400


def test_an_unknown_domain_is_422(client):
    assert client.post("/feed/rumours", headers=TENANT,
                       json=_batch(records=[])).status_code == 422


def test_batch_status_is_retrievable(client, services):
    services.adapter.delete_by_query("catalog_test_v1", "*:*")
    client.post("/feed/catalog", headers=TENANT, json=_batch(batch_id="bZ", records=[
        {"resolution_key": "GTIN:1", "source_version": 1, "payload": _catalog("S1", "x")}]))
    assert client.get("/feed/status/bZ", headers=TENANT).json()["accepted"] == 1


def test_orphans_are_exposed_as_a_health_number(client, services):
    services.adapter.delete_by_query("catalog_test_v1", "*:*")
    client.post("/feed/price", headers=TENANT, json=_batch(source="erp", records=[
        {"resolution_key": "GTIN:404", "source_version": 1,
         "payload": {"prices": [{"price_group": "default", "currency": "USD",
                                 "list_price": 9.99}]}}]))
    assert client.get("/feed/orphans", headers=TENANT).json()["orphans"] == 1


def test_a_price_feed_over_http_cannot_overwrite_a_title(client, services):
    services.adapter.delete_by_query("catalog_test_v1", "*:*")
    client.post("/feed/catalog", headers=TENANT, json=_batch(records=[
        {"resolution_key": "GTIN:1", "source_version": 1,
         "payload": _catalog("S1", "Laguna Madre Fishing Shirt")}]))
    client.post("/feed/price", headers=TENANT, json=_batch(source="erp", batch_id="b2", records=[
        {"resolution_key": "GTIN:1", "source_version": 1,
         "payload": {"prices": [{"price_group": "default", "currency": "USD",
                                 "list_price": 19.99}]}}]))
    assert client.post("/search", headers=TENANT, json={"q": "laguna"}).json()["total"] == 1


def test_a_tenant_cannot_feed_another_tenants_catalogue(client, services):
    services.adapter.delete_by_query("catalog_test_v1", "*:*")
    client.post("/feed/catalog", headers={"X-Tenant-Id": "rival"}, json=_batch(records=[
        {"resolution_key": "GTIN:1", "source_version": 1,
         "payload": _catalog("S1", "Rival Product")}]))
    assert client.post("/search", headers=TENANT, json={"q": "rival"}).json()["total"] == 0


def test_reindex_returns_409_when_there_is_nothing_to_build(client, services):
    """409, not 500: nothing is broken, the build simply did not meet the bar
    and the old collection is still serving."""
    r = client.post("/admin/reindex", headers={"X-Tenant-Id": "empty-tenant"},
                    json={"alias": "catalog_never"})
    assert r.status_code == 409
    assert r.json()["detail"]["swapped"] is False
