"""The agent tool surface.

Tools, not endpoints: an agent picks a tool by its DESCRIPTION, so the
description is the interface. And the parameters are generated from the
capability contract, so a field added to the index is filterable through the
tool the same day -- a hand-written tool schema is one more thing that drifts
from the engine.
"""

import pytest

pytestmark = pytest.mark.live


def _tool(client, name: str) -> dict:
    tools = client.get("/mcp/tools").json()["tools"]
    return next(t for t in tools if t["name"] == name)


def test_the_search_tool_is_offered(client):
    assert _tool(client, "search_products")["description"]


def test_the_tool_declares_its_parameters(client):
    props = _tool(client, "search_products")["input_schema"]["properties"]
    assert {"query", "filters", "limit"} <= set(props)


def test_the_filter_parameter_is_GENERATED_from_the_contract(client):
    """Not hand-written. An agent must be told which fields it may filter on and
    with what value shape, or it composes a filter on a field we do not have."""
    props = _tool(client, "search_products")["input_schema"]["properties"]
    filters = props["filters"]
    assert filters["properties"], "no filterable fields advertised"
    assert "brand_exact" in filters["properties"]


def test_a_numeric_filter_is_declared_numeric(client):
    """The gap the capability contract found: an agent filtering a numeric field
    with a string gets a 400."""
    props = _tool(client, "search_products")["input_schema"]["properties"]
    assert props["filters"]["properties"]["rating_bayes_f"]["type"] == "number"


def test_the_tool_does_NOT_accept_a_tenant_id(client):
    """🔴 A tool that accepts tenant_id is a door into every catalogue. The rule
    is the same as for /search and the feed: the tenant comes from the
    credential and there is no input that can change it."""
    props = _tool(client, "search_products")["input_schema"]["properties"]
    assert "tenant_id" not in props


def test_calling_the_tool_returns_products(client, suggest_catalogue):
    out = client.post("/mcp/tools/search_products",
                      json={"query": "quixotic", "limit": 5}).json()
    assert out["products"], out


def test_every_product_carries_what_an_agent_needs_to_CITE_it(client,
                                                              suggest_catalogue):
    """Not a 200. A result an agent cannot cite is a result that does not exist:
    it needs a title to say, an id to link, and availability to know whether
    recommending it wastes the shopper's time."""
    out = client.post("/mcp/tools/search_products",
                      json={"query": "quixotic", "limit": 5}).json()
    first = out["products"][0]
    for field in ("title", "doc_id", "availability"):
        assert first.get(field), f"{field} missing; an agent cannot cite this"


def test_a_price_reaches_the_agent_WITH_its_currency(client, suggest_catalogue):
    """An agent asked to compare prices was handed bare numbers. Across a
    multi-currency catalogue "60" and "60" are not the same price, and the
    agent has no way to find out -- so it compares them anyway.

    Q1 is 80 EUR on sale at 60. All three facts must survive to the agent: the
    tool dropped currency and list_price outright, and `display_min_s` carried
    the LIST price under the key `price`, so the one number that did arrive was
    the wrong one.
    """
    out = client.post("/mcp/tools/search_products",
                      json={"query": "quixotic", "limit": 5}).json()
    fan = next(p for p in out["products"] if p["sku"] == "Q1")
    assert fan["price"] == 60.0, "the agent must be quoted the SALE price"
    assert fan["list_price"] == 80.0, "and be able to say it is discounted"
    assert fan["currency"] == "EUR", "a number with no currency is not a price"


def test_an_excluded_product_is_not_returned_through_the_tool(client,
                                                              suggest_catalogue):
    """The FOURTH door. Search, autocomplete, the API and now the agent surface
    all honour the same merchandiser exclusion -- and search itself was found
    NOT honouring it on 2026-08-16, so this is not a theoretical boundary."""
    out = client.post("/mcp/tools/search_products",
                      json={"query": "quixotic", "limit": 10}).json()
    assert not any("Hidden" in p["title"] for p in out["products"])


def test_the_tool_does_not_cross_a_tenant_boundary(client, rival_client,
                                                   suggest_catalogue):
    mine = {p["title"] for p in client.post(
        "/mcp/tools/search_products", json={"query": "quixotic"}).json()["products"]}
    theirs = {p["title"] for p in rival_client.post(
        "/mcp/tools/search_products", json={"query": "quixotic"}).json()["products"]}
    assert mine and not (mine & theirs)


def test_an_unknown_tool_is_a_404_naming_what_exists(client):
    """An agent that gets a bare 404 retries. One that is told which tools exist
    picks another."""
    r = client.post("/mcp/tools/no_such_tool", json={})
    assert r.status_code == 404
    assert "search_products" in r.json()["detail"]


def test_an_anonymous_caller_cannot_list_or_call(anonymous_client):
    assert anonymous_client.get("/mcp/tools").status_code == 401
    assert anonymous_client.post("/mcp/tools/search_products",
                                 json={"query": "x"}).status_code == 401


# ---------- the other half of guided navigation ----------


def test_a_filter_actually_narrows_the_results(client, suggest_catalogue):
    """🔴 Until 2026-08-16 there was NO per-request filter at all. Facets were
    returned from day one with no way to send one back, so a shopper could see
    "Brand: Nike (42)" and not click it -- and the capability contract advertised
    35 filterable fields the API could not receive."""
    unfiltered = client.post("/mcp/tools/search_products",
                             json={"query": "quixotic", "limit": 10}).json()
    filtered = client.post("/mcp/tools/search_products", json={
        "query": "quixotic", "limit": 10,
        "filters": {"brand_exact": "Generic"}}).json()
    assert unfiltered["products"], "the fixture returned nothing"
    assert filtered["products"], "the filter removed everything"
    assert all(p["brand"] == "Generic" for p in filtered["products"])


def test_a_filter_that_matches_nothing_returns_nothing_not_everything(
        client, suggest_catalogue):
    """The discriminator. A filter silently ignored looks exactly like a filter
    that matched everything, and an agent cannot tell the difference."""
    out = client.post("/mcp/tools/search_products", json={
        "query": "quixotic",
        "filters": {"brand_exact": "NoSuchBrandAnywhere"}}).json()
    assert out["products"] == []


def test_a_client_filter_CANNOT_override_the_tenant(client, rival_client,
                                                    suggest_catalogue):
    """🔴 The security property. tenant_id, site_id and entitlement_tokens are
    injected from the credential; a client naming them is DROPPED rather than
    AND-ed, because relying on AND-ing to be safe is one refactor away from a
    client widening its own scope."""
    out = client.post("/mcp/tools/search_products", json={
        "query": "quixotic", "limit": 10,
        "filters": {"tenant_id": "rival"}}).json()
    assert not any("Rival" in p["title"] for p in out["products"]), (
        "a client-supplied tenant filter reached the query"
    )
    assert out["products"], (
        "the caller's own results vanished, so the filter was AND-ed rather "
        "than dropped -- which is safe here and fragile"
    )
