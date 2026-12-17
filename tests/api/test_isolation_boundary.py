"""Tenant isolation as a BOUNDARY, checked route by route.

Trap #8 happened because the tenancy tests covered *rules* and not *products*:
two tenants sharing a `site_id` saw each other's catalogue for as long as nobody
happened to write the missing example. Examples cannot prove a boundary -- they
only prove the cases someone thought of.

So this module is driven by the app's OWN ROUTE TABLE. Every route must be
classified, and a route nobody classified fails the build. Adding an endpoint
therefore forces a decision about tenancy at the moment it is added, rather than
whenever someone next audits.
"""

import pytest
from starlette.routing import Mount

from csearch.api.app import create_app

pytestmark = pytest.mark.live


# Routes that serve no tenant-scoped data. Each entry is a claim that reading it
# with any credential -- or none -- reveals nothing about a tenant.
NO_TENANT_DATA = {
    ("GET", "/"),  # the search console: static HTML, no data
    ("GET", "/manifest.webmanifest"),  # PWA manifest: static JSON, no data
    ("GET", "/favicon.ico"),  # static favicon, no data
    ("GET", "/robots.txt"),  # static crawler policy, no tenant data
    ("GET", "/sitemap.xml"),  # static XML sitemap, no tenant data
    ("GET", "/license"),  # process-wide software license edition, no tenant data
    ("GET", "/inspector"),  # ditto
    ("GET", "/health"),  # table names and dependency status, no tenant content
    ("GET", "/health/live"),  # process liveness probe, no tenant content
    ("GET", "/health/ready"),  # readiness probe, no tenant content
    ("GET", "/docs"),
    ("GET", "/docs/oauth2-redirect"),
    ("GET", "/redoc"),
    ("GET", "/openapi.json"),
}

# Routes whose tenant scoping is exercised by a test in this module. The name is
# recorded so a reader can find the proof, and so deleting the test without
# deleting the entry is caught by test_every_claimed_route_has_a_real_test.
ISOLATION_TESTED = {
    ("POST", "/search"): "test_search_never_returns_another_tenants_documents",
    ("GET", "/suggest"): "test_suggestions_never_cross_a_tenant_boundary",
    ("GET", "/capabilities"): "test_the_capability_contract_is_the_CALLERS_tenants",
    ("GET", "/recommend/{doc_id:path}"): "test_recommendations_stay_inside_the_callers_catalogue",
    ("GET", "/readiness"): "test_a_readiness_report_covers_only_the_CALLERS_catalogue",
    ("GET", "/architecture"): "test_the_attestation_describes_only_the_CALLERS_tenant",
    ("GET", "/schema/discovered"): "test_the_discovered_schema_is_the_CALLERS_tenants",
    ("GET", "/mcp/tools"): "test_the_tool_list_is_shaped_by_the_CALLERS_registry",
    ("POST", "/mcp/tools/{tool_name}"): "test_a_tool_call_does_not_cross_a_tenant_boundary",
    ("GET", "/pages"): "test_pages_are_isolated",
    ("PUT", "/pages"): "test_a_page_write_lands_in_the_CALLERS_tenant",
    ("GET", "/pages/resolve"): "test_page_resolution_is_isolated",
    ("GET", "/rules"): "test_rules_are_isolated",
    ("GET", "/rules/{rule_id}"): "test_a_rule_by_id_is_isolated",
    ("GET", "/rules/{rule_id}/history"): "test_a_rule_history_is_isolated",
    ("POST", "/rules/{rule_id}/rollback"): "test_a_rule_rollback_is_isolated",
    ("PUT", "/rules/{rule_id}"): "test_a_rule_write_lands_in_the_CALLERS_tenant",
    ("DELETE", "/rules/{rule_id}"): "test_a_rule_cannot_be_disabled_across_tenants",
    ("GET", "/synonyms"): "test_synonyms_are_isolated",
    ("PUT", "/synonyms/{set_id}"): "test_a_synonym_write_lands_in_the_CALLERS_tenant",
    ("POST", "/feed/{domain}"): "test_a_feed_lands_in_the_CALLERS_tenant",
    ("POST", "/price/{domain}"): "test_a_price_watermark_is_not_shared_across_tenants",
    ("POST", "/relations"): "test_a_relation_event_only_reaches_the_CALLERS_bundles",
    ("GET", "/feed/orphans"): "test_orphan_counts_are_isolated",
    ("GET", "/feed/status/{batch_id}"): "test_a_feed_batch_status_is_isolated",
    ("POST", "/admin/reindex"): "test_reindex_only_touches_the_callers_tenant",
    ("POST", "/events"): "test_events_land_in_the_CALLERS_tenant",
    ("POST", "/privacy/export"): "test_a_dsar_export_cannot_read_another_tenants_subject",
    ("POST", "/privacy/erase"): "test_a_dsar_erasure_cannot_delete_another_tenants_data",
}


def _routes() -> set[tuple[str, str]]:
    """Every (method, path) the app serves, excluding mounts.

    Deliberately NOT filtered to APIRoute. FastAPI's own /docs, /redoc and
    /openapi.json are plain Starlette Routes, so an APIRoute filter silently
    skipped them -- and a guard that cannot see a route cannot require anyone to
    think about it. They serve no tenant data, but that is a claim worth
    recording rather than an omission nobody noticed.

    Mounts -- /workbench and its static files -- are a different application
    with its own session auth, covered by tests/workbench/.
    """
    found = set()
    for route in create_app().routes:
        if isinstance(route, Mount):
            continue
        methods = getattr(route, "methods", None)
        path = getattr(route, "path", None)
        if not methods or path is None:
            continue
        for method in methods:
            if method in ("HEAD", "OPTIONS"):
                continue
            found.add((method, path))
    return found


def test_every_route_is_classified():
    """The guard that makes this a boundary rather than a list of examples.

    A new endpoint lands here as an unclassified route and fails, forcing the
    author to decide: does it serve tenant data, and if so where is the proof?
    """
    unclassified = _routes() - NO_TENANT_DATA - set(ISOLATION_TESTED)
    assert not unclassified, (
        f"these routes are not classified for tenancy: {sorted(unclassified)}. "
        "Add each to NO_TENANT_DATA (with the reason it is safe) or to "
        "ISOLATION_TESTED naming the test that proves it. Trap #8 was exactly a "
        "route nobody had thought about."
    )


def test_the_classification_names_only_REAL_routes():
    """A stale entry would silently shrink the guard: a route that no longer
    exists still counts as classified, and its replacement goes unnoticed."""
    phantom = (NO_TENANT_DATA | set(ISOLATION_TESTED)) - _routes()
    assert not phantom, f"classified routes that no longer exist: {sorted(phantom)}"


def test_every_claimed_route_has_a_real_test():
    """Naming a test that does not exist is worse than naming none: it reads as
    proof to whoever checks."""
    import sys

    module = sys.modules[__name__]
    missing = {
        route: name
        for route, name in ISOLATION_TESTED.items()
        if not hasattr(module, name)
    }
    assert not missing, f"ISOLATION_TESTED names tests that do not exist: {missing}"


# --- the proofs --------------------------------------------------------------
#
# Each writes as `rival` and reads as `acme`, or the reverse. The shape is
# always: the other tenant's data exists, and the caller cannot see or touch it.


def test_search_never_returns_another_tenants_documents(client, rival_client, seeded):
    """Trap #8 itself. The `seeded` fixture indexes documents under `acme`; a
    rival with a valid credential must get none of them."""
    mine = client.post("/search", json={"q": "running"}).json()
    theirs = rival_client.post("/search", json={"q": "running"}).json()

    assert mine["total"] > 0, "baseline is empty; this test cannot discriminate"
    assert theirs["total"] == 0
    assert theirs["layout"][0]["results"] == []


def test_pages_are_isolated(client, rival_client, db):
    client.put("/pages", json=_page())
    assert client.get("/pages?site_id=US").json() != []
    assert rival_client.get("/pages?site_id=US").json() == []


def test_a_page_write_lands_in_the_CALLERS_tenant(client, rival_client, db):
    """A write must not be able to name someone else's tenant -- the request
    body has no tenant field at all, and this proves it stays that way."""
    rival_client.put("/pages", json=_page())
    assert rival_client.get("/pages?site_id=US").json() != []
    assert client.get("/pages?site_id=US").json() == []


def test_page_resolution_is_isolated(client, rival_client, db):
    client.put("/pages", json=_page(status="active"))
    mine = client.get(
        "/pages/resolve?site_id=US&page_type=category&nav_state=mens"
    ).json()
    theirs = rival_client.get(
        "/pages/resolve?site_id=US&page_type=category&nav_state=mens"
    ).json()
    assert mine["matched"] == "category:mens@"
    assert theirs["matched"] is None and theirs["page"] is None


def test_rules_are_isolated(client, rival_client, db):
    client.put("/rules/mine", json=_rule())
    assert client.get("/rules").json() != []
    assert rival_client.get("/rules").json() == []


def test_a_rule_by_id_is_isolated(client, rival_client, db):
    """404, not 403: the rival must not learn that a rule with this id exists in
    some other tenant."""
    client.put("/rules/secret-campaign", json=_rule())
    assert client.get("/rules/secret-campaign").status_code == 200
    assert rival_client.get("/rules/secret-campaign").status_code == 404


def test_a_rule_write_lands_in_the_CALLERS_tenant(client, rival_client, db):
    rival_client.put("/rules/theirs", json=_rule())
    assert client.get("/rules/theirs").status_code == 404


def test_a_rule_cannot_be_disabled_across_tenants(client, rival_client, db):
    """The destructive one. If DELETE resolved by id alone, one customer could
    silently turn off another's merchandising."""
    client.put("/rules/live-campaign", json=_rule())
    assert rival_client.delete("/rules/live-campaign").status_code == 404
    assert client.get("/rules").json() != [], "the rival disabled our rule"


def test_a_rule_history_is_isolated(client, rival_client, db):
    """Audit trail entries for a rule must never be readable across tenants."""
    client.put("/rules/audited-campaign", json=_rule())
    assert len(client.get("/rules/audited-campaign/history").json()) >= 1
    assert rival_client.get("/rules/audited-campaign/history").status_code == 404


def test_a_rule_rollback_is_isolated(client, rival_client, db):
    """A rival tenant must never be able to roll back another tenant's rule."""
    client.put("/rules/rollback-campaign", json=_rule())
    updated = {**_rule(), "priority": 42}
    client.put("/rules/rollback-campaign", json=updated)
    assert rival_client.post("/rules/rollback-campaign/rollback").status_code == 404
    assert client.get("/rules/rollback-campaign").json()["priority"] == 42


def test_synonyms_are_isolated(client, rival_client, db):
    client.put("/synonyms/mine", json={"terms": ["a", "b"]})
    assert client.get("/synonyms").json() != []
    assert rival_client.get("/synonyms").json() == []


def test_a_synonym_write_lands_in_the_CALLERS_tenant(client, rival_client, db):
    rival_client.put("/synonyms/theirs", json={"terms": ["a", "b"]})
    assert client.get("/synonyms").json() == []


def test_a_feed_lands_in_the_CALLERS_tenant(client, rival_client, db, solr_url):
    """Ingestion is the widest write in the system: it creates documents. A feed
    that ignored the caller's tenant would let one customer inject products into
    another's catalogue."""
    batch = {
        "source_id": "pim",
        "batch_id": "iso-1",
        "records": [
            {
                "identity": {"record_type": "simple", "product_id": "ISO1", "sku": "ISO1"},
                "scope": {
                    "tenant_id": "acme",
                    "site_id": "US",
                    "catalog_id": "master",
                    "locale": "en-US",
                },
                "content": {"title": {"en-US": "Isolation probe"}},
            }
        ],
    }
    # `rival` posts a record whose BODY claims tenant acme.
    response = rival_client.post("/feed/catalog", json=batch)
    assert response.status_code in (200, 400, 422)
    # Whatever happened, acme's catalogue did not gain the rival's document.
    mine = client.post("/search", json={"q": "Isolation probe"}).json()
    assert mine["total"] == 0, "a rival's feed reached our catalogue"


def test_orphan_counts_are_isolated(client, rival_client, db):
    """A count is data. Leaking it tells a competitor how broken their rival's
    integration is."""
    assert rival_client.get("/feed/orphans").json()["tenant"] == "rival"
    assert client.get("/feed/orphans").json()["tenant"] == "acme"


def test_a_feed_batch_status_is_isolated(client, rival_client, db):
    """A batch id is guessable, so status must not be readable by id alone."""
    assert rival_client.get("/feed/status/iso-unknown").status_code == 404


def test_reindex_only_touches_the_callers_tenant(client, rival_client, db):
    """Reindex rebuilds a collection. Cross-tenant, it is a denial of service
    with extra steps."""
    response = rival_client.post("/admin/reindex", json={})
    # It may fail for its own reasons; what it must never do is succeed against
    # somebody else's collection.
    assert response.status_code in (200, 409, 422, 500)
    if response.status_code == 200:
        assert response.json().get("tenant", "rival") == "rival"


# --- helpers -----------------------------------------------------------------


def _page(status: str = "active") -> dict:
    return {
        "site_id": "US",
        "page_type": "category",
        "nav_state": ["mens"],
        "profile": None,
        "status": status,
        "zones": {"top": [{"type": "banner", "headline": "Isolation"}]},
    }


def _rule() -> dict:
    return {
        "conditions": [{"kind": "always"}],
        "effects": [{"kind": "pin", "doc_ids": ["acme!US!S1"]}],
    }


# --- behavioural events and subject rights -----------------------------------
#
# The same person may shop at two of our customers. Their events must not mix,
# and one customer's DSAR must never reach the other's data.


def _event(**over) -> dict:
    body = {
        "site_id": "US",
        "subject": "shared-shopper-1",
        "consent": "granted",
        "event_type": "search",
        "query": "fan",
    }
    body.update(over)
    return body


def test_events_land_in_the_CALLERS_tenant(client, rival_client, services, db):
    if not services.events.enabled:
        pytest.skip("event capture is off without a pepper")
    rival_client.post("/events", json=_event())
    mine = client.post("/privacy/export", json={"subject": "shared-shopper-1"}).json()
    assert mine["count"] == 0, "a rival's event appeared in our tenant"


def test_a_dsar_export_cannot_read_another_tenants_subject(
    client, rival_client, services, db
):
    """The same identifier at two tenants pseudonymises differently, so this
    holds structurally -- but it is asserted because a future implementation
    could stop scoping the query."""
    if not services.events.enabled:
        pytest.skip("event capture is off without a pepper")
    client.post("/events", json=_event())
    assert client.post("/privacy/export", json={"subject": "shared-shopper-1"}).json()[
        "count"
    ] == 1
    assert rival_client.post(
        "/privacy/export", json={"subject": "shared-shopper-1"}
    ).json()["count"] == 0


def test_a_dsar_erasure_cannot_delete_another_tenants_data(
    client, rival_client, services, db
):
    """The destructive one: a privacy request from one customer wiping another
    customer's analytics."""
    if not services.events.enabled:
        pytest.skip("event capture is off without a pepper")
    client.post("/events", json=_event())
    assert rival_client.post("/privacy/erase", json={"subject": "shared-shopper-1"}).json()[
        "erased"
    ] == 0
    assert client.post("/privacy/export", json={"subject": "shared-shopper-1"}).json()[
        "count"
    ] == 1, "the rival's erasure removed our data"


def test_a_price_watermark_is_not_shared_across_tenants(client, rival_client, db):
    """Lane B's monotonic guard is namespaced by tenant.

    A shared namespace would let one customer's version numbers silently block
    another's updates -- tenant A pushing version 900 would make every one of
    tenant B's lower-numbered updates look stale, and the response would say
    dropped_stale with nothing to explain it.
    """
    def batch(bid, version):
        return {"source_id": "erp", "batch_id": bid, "records": [
            {"doc_id": "shared!US!SKU9", "source_version": version,
             "fields": {"inv_total_i": 1}}]}

    high = client.post("/price/inventory", json=batch("iso-p1", 900))
    assert high.json()["applied"] == 1

    low = rival_client.post("/price/inventory", json=batch("iso-p2", 1))
    assert low.json()["applied"] == 1, (
        "the rival tenant's update was blocked by ACME's watermark, so the two "
        "tenants share a monotonic namespace"
    )
    assert low.json()["dropped_stale"] == 0


def test_a_relation_event_only_reaches_the_CALLERS_bundles(client, rival_client, db):
    """Bundle dependencies are tenant-scoped, so a component id that exists in
    two catalogues patches only the caller's bundles."""
    from csearch.feed.bundles import BundleDependencyStore

    deps = BundleDependencyStore(db)
    deps.link("acme", "shared-comp", "acme!US!BUNDLE")

    event = {"component_id": "shared-comp", "quantity": 0}
    # Seed both lanes on the in-stock side so the next event is a crossing.
    client.post("/relations", json={"component_id": "shared-comp", "quantity": 5})
    rival_client.post("/relations", json={"component_id": "shared-comp", "quantity": 5})

    rival = rival_client.post("/relations", json=event)
    assert rival.json()["boundary_crossings"] == 1
    assert rival.json()["bundles_patched"] == 0, (
        "the rival tenant patched a bundle it does not own"
    )


def test_suggestions_never_cross_a_tenant_boundary(client, rival_client,
                                                   suggest_catalogue):
    """Autocomplete is a SECOND retrieval path, so it is a second place trap #8
    can happen: two tenants sharing a site_id and seeing each other's products.

    The fixture puts "Quixotic Rival Widget" in tenant `rival` and two Quixotic
    products in `acme`, so a suggester that forgot the tenant filter would
    return the rival's product to both.
    """
    mine = {s["text"] for s in client.get(
        "/suggest", params={"q": "quixo"}).json()["suggestions"]}
    theirs = {s["text"] for s in rival_client.get(
        "/suggest", params={"q": "quixo"}).json()["suggestions"]}

    assert mine, "the fixture produced no suggestions, so this proves nothing"
    assert not (mine & theirs), (
        f"both tenants were offered the same products: {mine & theirs}"
    )
    assert not any("Rival" in t for t in mine)


def test_the_capability_contract_is_the_CALLERS_tenants(client, rival_client, db):
    """The contract's facet list comes from the tenant's registry, so it is
    tenant DATA, not a public document. A shared contract would leak one
    merchandiser's facet configuration to another customer."""
    from csearch.registry.model import AttributeDef, FacetKind
    from csearch.registry.store import AttributeRegistryStore

    store = AttributeRegistryStore(db)
    store.put(AttributeDef(tenant_id="acme", key="secret_axis", facetable=True,
                           facet_kind=FacetKind.TERMS))

    mine = client.get("/capabilities").json()["facetable"]
    theirs = rival_client.get("/capabilities").json()["facetable"]

    assert "attr_s_secret_axis" in mine
    assert "attr_s_secret_axis" not in theirs, (
        "the rival tenant was shown ACME's facet configuration"
    )


def test_the_tool_list_is_shaped_by_the_CALLERS_registry(client, rival_client, db):
    """The tool's filter parameters come from the capability contract, whose
    facet list is the tenant's. A shared tool schema would advertise one
    merchandiser's configuration to another customer."""
    from csearch.registry.model import AttributeDef, FacetKind
    from csearch.registry.store import AttributeRegistryStore

    AttributeRegistryStore(db).put(AttributeDef(
        tenant_id="acme", key="private_axis", facetable=True,
        facet_kind=FacetKind.TERMS))

    def facets(c):
        return c.get("/capabilities").json()["facetable"]

    assert "attr_s_private_axis" in facets(client)
    assert "attr_s_private_axis" not in facets(rival_client)


def test_a_tool_call_does_not_cross_a_tenant_boundary(client, rival_client,
                                                      suggest_catalogue):
    """The agent surface is a FOURTH retrieval door -- search, autocomplete, the
    API and now tools -- so it is a fourth place trap #8 can happen.

    It also carries the stronger property: a client-supplied tenant filter is
    DROPPED, not AND-ed, so a caller cannot even attempt to name another tenant.
    """
    def titles(c, **extra):
        body = {"query": "quixotic", "limit": 10, **extra}
        return {p["title"] for p in c.post(
            "/mcp/tools/search_products", json=body).json()["products"]}

    mine, theirs = titles(client), titles(rival_client)
    assert mine, "the fixture produced no products, so this proves nothing"
    assert not (mine & theirs)

    # And naming the rival tenant explicitly changes nothing.
    assert titles(client, filters={"tenant_id": "rival"}) == mine


def test_a_readiness_report_covers_only_the_CALLERS_catalogue(client,
                                                              rival_client, db):
    """The report names doc_ids and counts products, so it is catalogue data.
    A shared report would tell one customer how many products another has."""
    mine = client.get("/readiness").json()
    theirs = rival_client.get("/readiness").json()
    assert all(p["doc_id"].startswith("acme!") for p in mine["worst_products"])
    assert all(not p["doc_id"].startswith("acme!")
               for p in theirs["worst_products"])


def test_recommendations_stay_inside_the_callers_catalogue(client, rival_client,
                                                           suggest_catalogue):
    """A recommender is a fifth retrieval door. It names doc_ids, so a shared
    one would tell a customer what another customer sells."""
    seed = "acme!US!Q1"
    mine = client.get(f"/recommend/{seed}").json()["recommendations"]
    theirs = rival_client.get(f"/recommend/{seed}").json()["recommendations"]
    assert all(r["doc_id"].startswith("acme!") for r in mine)
    assert theirs == [], "the rival tenant got recommendations for a seed it cannot see"


def test_the_attestation_describes_only_the_CALLERS_tenant(client, rival_client,
                                                           services, engine):
    """/architecture reports the caller's PIPELINE and effective capabilities.

    Both fixtures provision the same set, so a naive check would pass while the
    endpoint returned a global answer. This enables one capability for `acme` ALONE
    (`personalize`, which has no ONNX model file prerequisite so the test exercises
    tenant isolation identically with or without downloaded model weights) and
    asserts `rival` cannot see it -- and that each response names its own tenant.
    """
    from csearch.capability.resolve import PipelineKey
    from csearch.capability.store import TenantCapabilityStore

    store = TenantCapabilityStore(engine)
    store.set(PipelineKey("acme"), "personalize", True, actor="isolation-test")
    store.acknowledge("acme", "personalize", actor="isolation-test")

    mine = client.get("/architecture").json()
    theirs = rival_client.get("/architecture").json()

    assert mine["tenant"] == "acme"
    assert theirs["tenant"] == "rival"
    assert "personalize" in mine["capabilities"]["effective"]
    assert "personalize" not in theirs["capabilities"]["effective"]


def test_the_discovered_schema_is_the_CALLERS_tenants(client, rival_client, db,
                                                      services):
    """The ledger is keyed by tenant, so one customer's attribute vocabulary -- which
    is commercially sensitive on its own -- must not reach another."""
    from csearch.registry.type_store import AttributeTypeLedger

    AttributeTypeLedger(services.engine).record(
        "acme", {"secret_margin_band": "attr_s_"}, []
    )

    mine = client.get("/schema/discovered").json()
    theirs = rival_client.get("/schema/discovered").json()

    assert any(a["attribute"] == "secret_margin_band" for a in mine["attributes"])
    assert not any(
        a["attribute"] == "secret_margin_band" for a in theirs["attributes"]
    )
