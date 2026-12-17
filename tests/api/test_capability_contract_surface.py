"""What each caller is told about capabilities, and how the contract derives it."""

from tests.evidence import spec_assertion

from csearch.capability.contract import query_modes_for


@spec_assertion(
    requirement="R22",
    assertion="/capabilities reveals nothing to an unauthenticated caller",
)
def test_unauthenticated_gets_401(anonymous_client, observations):
    r = anonymous_client.get("/capabilities")
    observations["status"] = r.status_code
    assert r.status_code == 401


@spec_assertion(
    requirement="R22",
    assertion="a search-scope caller sees capability NAMES but no gate reasons",
)
def test_search_scope_sees_names_but_not_reasons(search_only_client, observations):
    """🔴 Leaking "model not found at /opt/models/..." to a storefront key discloses
    the filesystem layout of the deployment. A storefront can only act on what IS
    available, so the reasons are of no use to it and of great use to an attacker."""
    body = search_only_client.get("/capabilities").json()
    observations["keys"] = sorted(body)
    assert "capabilities_effective" in body
    assert "capabilities_unavailable" not in body
    assert "/opt" not in str(body)


@spec_assertion(
    requirement="R22", assertion="an admin caller sees the full gate resolution"
)
def test_admin_sees_reasons(client, observations):
    """Without this the endpoint could be withholding reasons from EVERYONE and the
    test above would still pass -- trap #9."""
    body = client.get("/capabilities").json()
    observations["unavailable"] = body.get("capabilities_unavailable")
    assert "capabilities_unavailable" in body
    assert all(
        {"name", "reason", "detail"} <= set(u)
        for u in body["capabilities_unavailable"]
    )


@spec_assertion(
    requirement="R27",
    assertion="query modes are DERIVED from the resolved capability set",
)
def test_query_modes_follow_the_resolution(observations):
    """An agent composing a hybrid query against a deployment with no embedder gets
    a 400 and stops trying. A hardcoded tuple cannot prevent that."""
    on = query_modes_for(effective={"semantic", "rerank"})
    off = query_modes_for(effective=set())
    observations["on"] = list(on)
    observations["off"] = list(off)
    assert set(on) == {"lexical", "semantic", "hybrid", "rerank"}
    assert set(off) == {"lexical"}      # retrieval is core; the rest are not


@spec_assertion(
    requirement="R27",
    assertion="the contract served to a caller uses the derived modes",
)
def test_the_served_contract_uses_derived_modes(client, services, observations):
    """The unit above proves the function; this proves it is actually WIRED."""
    import pathlib

    from csearch.capability.probes import probe_model_dir

    modes = client.get("/capabilities").json()["query_modes"]
    observations["modes"] = modes
    assert "lexical" in modes
    if probe_model_dir(pathlib.Path(services.settings.model_dir)).ok:
        assert "semantic" in modes      # the fixture provisions `semantic` when ONNX is present
    else:
        assert modes == ["lexical"]     # runtime probe gate withholds `semantic` without ONNX


@spec_assertion(
    requirement="R24",
    assertion="a search response names which capabilities were effective",
)
def test_diag_names_effective_capabilities(client, observations):
    """A support question -- "why did my pin not apply?" -- is answered from the
    RESPONSE rather than from the server."""
    body = client.post("/search", json={"q": "shoe", "site_id": "US"}).json()
    caps = body["diag"]["capabilities"]
    observations["effective"] = caps["effective"]
    observations["suppressed"] = [u["name"] for u in caps["suppressed"]]
    assert "rules" in caps["effective"]
    assert "cms" in caps["effective"]
    # And it says what was withheld, with the gate that withheld it.
    assert all({"name", "reason"} <= set(u) for u in caps["suppressed"])


@spec_assertion(
    requirement="R24",
    assertion="an unprovisioned tenant's diag shows an empty effective set",
)
def test_diag_for_a_bare_tenant(unprovisioned_client, observations):
    """Without this the diag could be reporting a constant and the test above would
    still pass -- trap #9."""
    body = unprovisioned_client.post(
        "/search", json={"q": "shoe", "site_id": "US"}
    ).json()
    caps = body["diag"]["capabilities"]
    observations["effective"] = caps["effective"]
    assert caps["effective"] == []
    assert {u["name"] for u in caps["suppressed"]} >= {"rules", "cms"}
