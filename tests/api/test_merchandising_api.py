"""The Phase 2 exit criterion, finally over HTTP.

The spec says: "a merchandiser can pin a product for a query THROUGH AN API and
see it in the layout response with the rule recorded in diag." That was proven
through the pipeline in Phase 2 but never over the wire. This closes it.
"""

import pytest
from tests.api.conftest import TENANT

pytestmark = pytest.mark.live


def _ids(body: dict) -> list[str]:
    return [r["doc_id"] for r in body["layout"][0]["results"]]


def test_a_pin_created_over_http_changes_the_results(client, seeded):
    baseline = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    order = _ids(baseline)
    assert order[0] == "acme!US!S1", f"fixture no longer discriminates: {order}"
    target = "acme!US!S2"

    r = client.put(
        "/rules/pin-it",
        json={
            "conditions": [{"kind": "query_is", "value": "running"}],
            "effects": [{"kind": "pin", "doc_ids": [target]}],
        },
        headers=TENANT,
    )
    assert r.status_code == 204

    after = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert _ids(after)[0] == target
    assert after["diag"]["rules_fired"] == ["pin-it"], "the pin must be explainable"

    # Disabling restores the original order -- proving the PIN did it, not some
    # incidental scoring change.
    assert client.delete("/rules/pin-it", headers=TENANT).status_code == 204
    restored = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert _ids(restored) == order


def test_a_rule_can_be_read_back(client):
    client.put(
        "/rules/r1",
        json={
            "conditions": [{"kind": "always"}],
            "effects": [{"kind": "pin", "doc_ids": ["X"]}],
        },
        headers=TENANT,
    )
    body = client.get("/rules/r1", headers=TENANT).json()
    assert body["effects"][0]["doc_ids"] == ["X"]
    assert [r["rule_id"] for r in client.get("/rules", headers=TENANT).json()] == ["r1"]


def test_an_invalid_effect_is_rejected_at_write_time(client):
    """A pin with no doc_ids stored now would fail at QUERY time, on somebody
    else's request, with no clue which rule caused it."""
    r = client.put(
        "/rules/bad",
        json={"conditions": [{"kind": "always"}], "effects": [{"kind": "pin"}]},
        headers=TENANT,
    )
    assert r.status_code == 422
    assert client.get("/rules/bad", headers=TENANT).status_code == 404


def test_deleting_an_unknown_rule_is_404_not_a_silent_success(client):
    assert client.delete("/rules/ghost", headers=TENANT).status_code == 404


def test_a_redirect_rule_short_circuits_the_search(client, seeded):
    client.put(
        "/rules/go",
        json={
            "conditions": [{"kind": "query_is", "value": "running"}],
            "effects": [{"kind": "redirect", "target": "/sale"}],
        },
        headers=TENANT,
    )
    body = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert body["redirect"] == "/sale"


def test_a_synonym_created_over_http_expands_the_query(client, seeded):
    """'sneakers' appears in no product title, so it finds nothing until a
    merchandiser says it means the same as 'shoe'."""
    before = client.post("/search", json={"q": "sneakers"}, headers=TENANT).json()
    assert before["total"] == 0

    assert (
        client.put(
            "/synonyms/footwear",
            json={"terms": ["sneakers", "shoe"]},
            headers=TENANT,
        ).status_code
        == 204
    )

    after = client.post("/search", json={"q": "sneakers"}, headers=TENANT).json()
    assert after["total"] >= 2
    assert after["diag"]["notes"].get("synonyms_expanded") is True


def test_a_banner_rule_places_content_in_a_zone(client, seeded):
    client.put(
        "/rules/banner",
        json={
            "conditions": [{"kind": "query_contains", "value": "running"}],
            "effects": [
                {
                    "kind": "content",
                    "zone": "top",
                    "style": "banner",
                    # Typed since the cartridge registry landed: a content
                    # payload must now name a registered `type`. The old
                    # free-form {"title", "url"} shape is a 422 at write time.
                    "payload": {
                        "type": "banner",
                        "headline": "Summer Sale",
                        "cta_url": "/sale",
                    },
                }
            ],
        },
        headers=TENANT,
    )
    body = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    top = [s for s in body["layout"] if s["slot"] == "top"]
    assert top and top[0]["payload"]["headline"] == "Summer Sale"
    assert top[0]["rule_id"] == "banner", "the banner must name the rule that placed it"
