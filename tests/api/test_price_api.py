"""Lane B over HTTP. The tenant comes from the KEY, exactly as it does for
search and for the catalogue feed: a price feed that can name its own tenant can
reprice another tenant's catalogue.
"""

import pytest

pytestmark = pytest.mark.live


def _batch(batch_id: str, doc_id: str, version: int, fields: dict) -> dict:
    return {"source_id": "erp", "batch_id": batch_id, "records": [
        {"doc_id": doc_id, "source_version": version, "fields": fields}]}


def test_a_price_update_is_accepted(client):
    r = client.post("/price/inventory",
                    json=_batch("p1", "acme!US!SKU1", 1, {"inv_total_i": 12}))
    assert r.status_code == 200
    assert r.json()["applied"] == 1


def test_a_stale_replay_is_reported_over_http(client):
    """The response ALWAYS carries dropped_stale, for the same reason the
    catalogue feed's does: a source replaying an old export would otherwise read
    'applied' and believe it had updated everything."""
    client.post("/price/inventory",
                json=_batch("p2a", "acme!US!SKU2", 5, {"inv_total_i": 50}))
    r = client.post("/price/inventory",
                    json=_batch("p2b", "acme!US!SKU2", 2, {"inv_total_i": 0}))
    assert r.json()["dropped_stale"] == 1
    assert r.json()["applied"] == 0


def test_a_non_fast_lane_field_is_rejected_with_a_reason(client):
    """The ALLOW-LIST rule, isolated from the type rule: availability_s is
    indexed, so writing it here would reconstruct the document. Sent as a
    number so the request schema cannot reject it first and mask which layer
    caught it."""
    r = client.post("/price/inventory", json=_batch(
        "p3", "acme!US!SKU3", 1, {"availability_s": 0}))
    assert r.status_code == 200
    assert r.json()["applied"] == 0
    assert "not a fast-lane field" in r.json()["rejected"][0]["reason"]


def test_a_non_numeric_value_is_refused_by_the_request_schema(client):
    """The TYPE rule, which is the API's own. Every fast-lane field is a
    quantity, a price or a score, so a string is malformed before the lane is
    reached."""
    r = client.post("/price/inventory", json=_batch(
        "p3b", "acme!US!SKU3", 1, {"inv_total_i": "lots"}))
    assert r.status_code == 422


def test_the_endpoint_requires_authentication(anonymous_client):
    r = anonymous_client.post("/price/inventory", json=_batch(
        "p4", "acme!US!SKU4", 1, {"inv_total_i": 1}))
    assert r.status_code == 401


def test_a_search_only_key_cannot_reprice(search_only_client):
    """`admin` does not imply `search` and `search` does not imply `admin`: a
    storefront key must not be able to rewrite prices."""
    r = search_only_client.post("/price/inventory", json=_batch(
        "p5", "acme!US!SKU5", 1, {"inv_total_i": 1}))
    assert r.status_code == 403
