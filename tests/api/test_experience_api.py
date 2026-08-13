"""Pages and cartridges through the HTTP surface.

Covers plan tasks 6, 7 and 8 in one module because they share a client and a
tenant header, and splitting them would triple the fixture setup for no gain.
"""

import pytest
from fastapi.testclient import TestClient

from csearch.api.app import create_app

pytestmark = pytest.mark.live

HDR = {"X-Tenant-Id": "acme"}


def _client() -> TestClient:
    return TestClient(create_app())


def _page_body(headline: str = "Winter sale", **over) -> dict:
    body = {
        "site_id": "US",
        "page_type": "category",
        "nav_state": ["mens"],
        "status": "active",
        "zones": {"top": [{"type": "banner", "headline": headline}]},
    }
    body.update(over)
    return body


def _content_rule(payload: dict) -> dict:
    return {
        "conditions": [{"kind": "query_is", "value": "shoes"}],
        "effects": [
            {"kind": "content", "zone": "top", "style": "banner", "payload": payload}
        ],
    }


# --- Task 8: page CRUD -------------------------------------------------------


def test_put_then_get_round_trips(db):
    client = _client()
    assert client.put("/pages", json=_page_body(), headers=HDR).status_code == 204
    got = client.get(
        "/pages/resolve?site_id=US&page_type=category&nav_state=mens", headers=HDR
    ).json()
    assert got["matched"] == "category:mens@"
    assert got["page"]["zones"]["top"][0]["headline"] == "Winter sale"


def test_resolving_with_no_pages_explains_the_miss(db):
    """A deployment with no default page must not 500 on a shopper request."""
    got = _client().get(
        "/pages/resolve?site_id=US&page_type=category&nav_state=nope", headers=HDR
    ).json()
    assert got["matched"] is None and got["page"] is None


def test_unknown_cartridge_type_is_422_and_names_the_zone(db):
    bad = _page_body()
    bad["zones"] = {"top": [{"type": "bannner", "headline": "x"}]}
    r = _client().put("/pages", json=bad, headers=HDR)
    assert r.status_code == 422
    assert "top" in r.text


def test_malformed_known_cartridge_is_422(db):
    bad = _page_body(headline="")
    assert _client().put("/pages", json=bad, headers=HDR).status_code == 422


def test_tenant_header_is_required(db):
    assert _client().put("/pages", json=_page_body()).status_code == 400


def test_list_is_scoped_to_the_header_tenant(db):
    client = _client()
    client.put("/pages", json=_page_body(), headers=HDR)
    assert client.get("/pages?site_id=US", headers={"X-Tenant-Id": "rival"}).json() == []


# --- Task 6: composition into the search response ----------------------------


def test_search_with_a_page_id_returns_its_cartridges_in_layout(db):
    client = _client()
    client.put("/pages", json=_page_body(), headers=HDR)
    body = client.post(
        "/search",
        json={
            "q": "shoes",
            "site_id": "US",
            "locale": "en-US",
            "page_type": "category",
            "nav_state": ["mens"],
        },
        headers=HDR,
    ).json()

    slots = [s for s in body["layout"] if s["slot"] == "top"]
    assert slots and slots[0]["type"] == "banner"
    assert body["diag"]["notes"]["page_resolution"]["matched"] == "category:mens@"


def test_search_without_a_page_id_is_unchanged(db):
    body = _client().post(
        "/search",
        json={"q": "shoes", "site_id": "US", "locale": "en-US"},
        headers=HDR,
    ).json()
    assert [s for s in body["layout"] if s["slot"] == "top"] == []


# --- Task 7: rule content effects validate at write time ---------------------


def test_valid_cartridge_on_a_rule_is_accepted(db):
    r = _client().put(
        "/rules/promo",
        json=_content_rule({"type": "banner", "headline": "Winter sale"}),
        headers=HDR,
    )
    assert r.status_code == 204


def test_unknown_cartridge_on_a_rule_is_rejected_at_write_time(db):
    r = _client().put(
        "/rules/promo", json=_content_rule({"type": "bannner", "headline": "x"}), headers=HDR
    )
    assert r.status_code == 422
    assert "bannner" in r.text


def test_malformed_cartridge_on_a_rule_is_rejected(db):
    r = _client().put(
        "/rules/promo", json=_content_rule({"type": "banner", "headline": ""}), headers=HDR
    )
    assert r.status_code == 422


def test_non_content_effects_are_untouched(db):
    """A pin has no cartridge and must not start failing because this exists."""
    r = _client().put(
        "/rules/pin",
        json={
            "conditions": [{"kind": "query_is", "value": "shoes"}],
            "effects": [{"kind": "pin", "doc_ids": ["acme!US!S1"]}],
        },
        headers=HDR,
    )
    assert r.status_code == 204
