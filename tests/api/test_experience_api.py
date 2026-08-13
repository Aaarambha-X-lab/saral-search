"""Pages and cartridges through the HTTP surface.

Covers plan tasks 6, 7 and 8 in one module because they share a client, and
splitting them would triple the fixture setup for no gain.

These used to build their own TestClient via a local `_client()` helper, which
bypassed the `services` fixture entirely and ran against the AMBIENT Services --
passing only because the dev defaults happened to match. They now take the
`client` fixture, which is both configured and authenticated.
"""

import pytest

pytestmark = pytest.mark.live

# Tenancy comes from the client's credential now, not from a header.
HDR: dict[str, str] = {}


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


def test_put_then_get_round_trips(client, db):
    assert client.put("/pages", json=_page_body(), headers=HDR).status_code == 204
    got = client.get(
        "/pages/resolve?site_id=US&page_type=category&nav_state=mens", headers=HDR
    ).json()
    assert got["matched"] == "category:mens@"
    assert got["page"]["zones"]["top"][0]["headline"] == "Winter sale"


def test_resolving_with_no_pages_explains_the_miss(client, db):
    """A deployment with no default page must not 500 on a shopper request."""
    got = client.get(
        "/pages/resolve?site_id=US&page_type=category&nav_state=nope", headers=HDR
    ).json()
    assert got["matched"] is None and got["page"] is None


def test_unknown_cartridge_type_is_422_and_names_the_zone(client, db):
    bad = _page_body()
    bad["zones"] = {"top": [{"type": "bannner", "headline": "x"}]}
    r = client.put("/pages", json=bad, headers=HDR)
    assert r.status_code == 422
    assert "top" in r.text


def test_malformed_known_cartridge_is_422(client, db):
    bad = _page_body(headline="")
    assert client.put("/pages", json=bad, headers=HDR).status_code == 422


def test_an_unauthenticated_page_write_is_401(anonymous_client, db):
    """Was a 400 for a missing header, which framed a security failure as a
    formatting mistake. Tenancy now comes from a verified credential."""
    assert anonymous_client.put("/pages", json=_page_body()).status_code == 401


def test_list_is_scoped_to_the_CREDENTIALS_tenant(client, rival_client, db):
    client.put("/pages", json=_page_body(), headers=HDR)
    assert client.get("/pages?site_id=US").json() != []
    assert rival_client.get("/pages?site_id=US").json() == []


# --- Task 6: composition into the search response ----------------------------


def test_search_with_a_page_id_returns_its_cartridges_in_layout(client, db):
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


def test_search_without_a_page_id_is_unchanged(client, db):
    body = client.post(
        "/search",
        json={"q": "shoes", "site_id": "US", "locale": "en-US"},
        headers=HDR,
    ).json()
    assert [s for s in body["layout"] if s["slot"] == "top"] == []


# --- Task 7: rule content effects validate at write time ---------------------


def test_valid_cartridge_on_a_rule_is_accepted(client, db):
    r = client.put(
        "/rules/promo",
        json=_content_rule({"type": "banner", "headline": "Winter sale"}),
        headers=HDR,
    )
    assert r.status_code == 204


def test_unknown_cartridge_on_a_rule_is_rejected_at_write_time(client, db):
    r = client.put(
        "/rules/promo", json=_content_rule({"type": "bannner", "headline": "x"}), headers=HDR
    )
    assert r.status_code == 422
    assert "bannner" in r.text


def test_malformed_cartridge_on_a_rule_is_rejected(client, db):
    r = client.put(
        "/rules/promo", json=_content_rule({"type": "banner", "headline": ""}), headers=HDR
    )
    assert r.status_code == 422


def test_non_content_effects_are_untouched(client, db):
    """A pin has no cartridge and must not start failing because this exists."""
    r = client.put(
        "/rules/pin",
        json={
            "conditions": [{"kind": "query_is", "value": "shoes"}],
            "effects": [{"kind": "pin", "doc_ids": ["acme!US!S1"]}],
        },
        headers=HDR,
    )
    assert r.status_code == 204


def test_resolve_reports_a_verdict_per_candidate(client, db):
    """"Not configured" and "configured but never published" are different
    answers with different fixes -- create a page, versus publish the one that
    exists. The endpoint used to report both as a bare key, leaving the caller
    to guess.
    """
    draft = _page_body()
    draft["nav_state"] = ["mens", "shoes"]
    draft["status"] = "draft"
    assert client.put("/pages", json=draft, headers=HDR).status_code == 204

    live = _page_body()
    live["nav_state"] = ["mens"]
    live["status"] = "active"
    assert client.put("/pages", json=live, headers=HDR).status_code == 204

    got = client.get(
        "/pages/resolve?site_id=US&page_type=category&nav_state=mens>shoes>running",
        headers=HDR,
    ).json()

    verdicts = {c["key"]: c["verdict"] for c in got["considered"]}
    assert verdicts["category:mens>shoes>running@"] == "absent"
    assert verdicts["category:mens>shoes@"] == "draft"
    assert verdicts["category:mens@"] == "matched"
    assert verdicts["category:@"] == "never_reached"
    assert got["matched"] == "category:mens@"


def test_resolve_candidates_carry_their_depth(client, db):
    got = client.get(
        "/pages/resolve?site_id=US&page_type=category&nav_state=mens>shoes",
        headers=HDR,
    ).json()
    assert [(c["key"], c["depth"]) for c in got["considered"]] == [
        ("category:mens>shoes@", 2),
        ("category:mens@", 1),
        ("category:@", 0),
    ]


def _result_order(client) -> list[str]:
    """doc_ids from the product grid slot, in rendered order.

    The layout is a LIST of slots, not a dict -- PresentStage emits a
    `product_grid` slot followed by one slot per content zone.
    """
    body = client.post("/search", json={"q": "running", "site_id": "US"}, headers=HDR).json()
    grid = next(s for s in body["layout"] if s["type"] == "product_grid")
    return [row["doc_id"] for row in grid["results"]]


def test_a_PAGE_pin_actually_reorders_real_search_results(db, client, seeded):
    """End to end, against real Solr: authoring a pin widget on a page changes
    what a shopper sees.

    Until 2026-08-13 it did not. PageStage composed every widget into
    output.zones and never touched the plan, so a `pinned_products` or
    `boost_bury` widget was stored, validated, shown in the editor -- and
    changed no ranking. It looked configured and did nothing.

    Asserting the BASELINE first is what makes this discriminating: without it
    the test would pass on a query where S2 already ranked first, proving
    nothing about the pin.
    """
    order = _result_order(client)
    assert order and order[0] != "acme!US!S2", (
        f"baseline already ranks S2 first ({order}); this test cannot show the "
        "pin did anything"
    )

    client.put(
        "/pages",
        json={
            "page_type": "search",
            "nav_state": [],
            "profile": None,
            "site_id": "US",
            "status": "active",
            "zones": {"main": [{"type": "pinned_products", "doc_ids": ["acme!US!S2"]}]},
        },
        headers=HDR,
    )

    new_order = _result_order(client)
    assert new_order[0] == "acme!US!S2", (
        f"the page's pin did not reach retrieval; order is still {new_order}"
    )


def test_a_page_write_through_the_API_is_AUDITED_against_the_key(client, services, db):
    """End to end: the actor recorded is the API key that made the call.

    The store-level tests build their own actor. This is the one that proves the
    API threads the real credential through -- an endpoint that passed
    Actor.system("api") would satisfy every other test and record nothing
    useful.
    """
    assert client.put("/pages", json=_page_body(), headers=HDR).status_code == 204

    events = services.audit.history("acme", object_type="page")
    assert len(events) == 1
    event = events[0]
    assert event.actor_kind.value == "api_key"
    # The key id is the public half of the credential the client is carrying.
    assert event.actor_id == client.headers["Authorization"].split("_")[2]
    assert event.after["zones"]["top"][0]["headline"] == "Winter sale"
