"""A disabled capability's endpoint must not exist. A broken one must say so."""

from tests.evidence import spec_assertion


@spec_assertion(
    requirement="R20",
    assertion="a route owned by a DISABLED capability answers 404, not 501",
)
def test_disabled_capability_route_is_404(unprovisioned_client, observations):
    """🔴 404, never 501. A 501 confirms the software CONTAINS the feature, which
    tells an unauthenticated prober the codebase and the roadmap. 404 hides that the
    capability exists at all on this deployment."""
    r = unprovisioned_client.get("/rules")
    observations["status"] = r.status_code
    assert r.status_code == 404


@spec_assertion(
    requirement="R20",
    assertion="the 404 body carries NO detail naming the capability",
)
def test_the_404_does_not_name_what_it_hides(unprovisioned_client):
    """A body saying "capability 'rules' is disabled" would leak exactly what the
    404 exists to hide."""
    body = unprovisioned_client.get("/rules").text.lower()
    assert "rules" not in body
    assert "capab" not in body


@spec_assertion(
    requirement="R20",
    assertion="the same route answers normally once the capability is enabled",
)
def test_enabled_capability_route_works(client):
    """Without this the gate could be 404-ing everything -- trap #9."""
    assert client.get("/rules").status_code == 200


@spec_assertion(
    requirement="R20", assertion="a CORE route is never gated"
)
def test_core_routes_are_never_gated(unprovisioned_client, observations):
    """/search and /health belong to core. A tenant with zero capabilities must
    still be able to SEARCH -- degradation, not denial."""
    assert unprovisioned_client.get("/health").status_code == 200
    r = unprovisioned_client.post("/search", json={"q": "shoe", "site_id": "US"})
    observations["search_status"] = r.status_code
    assert r.status_code == 200


@spec_assertion(
    requirement="R21",
    assertion="an ENABLED capability whose runtime probe fails answers 503, not 404",
)
def test_runtime_unmet_is_503(services, client, observations):
    """404 says "not here"; 503 says "here and broken". Only the second is an
    operator's problem, and collapsing them would hide a missing model behind what
    looks like a deployment choice.

    `signals` is enabled and DPIA-acknowledged by the fixture, so the only gate left
    is its runtime probe -- which fails once the pepper is cleared.
    """
    # Drive the GATE with a failed probe. Settings is a frozen dataclass, and the
    # probe's own correctness is proven in tests/capability/test_probes.py -- what
    # is under test here is what the gate DOES with a failure.
    services._probes = {
        "embedder_model": True, "reranker_model": True, "event_pepper": False,
    }
    r = client.post(
        "/events",
        json={"kind": "search", "consent": "granted", "subject": "s1"},
    )
    observations["status"] = r.status_code
    assert r.status_code == 503


@spec_assertion(
    requirement="R21",
    assertion="the 503 does not name the missing artifact",
)
def test_the_503_does_not_leak_the_probe_detail(services, client):
    """"model not found at /opt/models/..." discloses the deployment's filesystem
    layout. The detail belongs in GET /capabilities for an ADMIN, not in an error
    body any caller can read."""
    services._probes = {
        "embedder_model": True, "reranker_model": True, "event_pepper": False,
    }
    body = client.post(
        "/events", json={"kind": "search", "consent": "granted", "subject": "s1"}
    ).text.lower()
    assert "pepper" not in body
    assert "/opt" not in body and "models" not in body
