"""GET /architecture — a machine-readable attestation, not a dashboard."""

from tests.evidence import spec_assertion


@spec_assertion(
    requirement="R23", assertion="/architecture is admin-only"
)
def test_search_scope_cannot_read_the_architecture(search_only_client, observations):
    """The pipeline topology, provider classes and model hashes are exactly the
    deployment detail /capabilities withholds from a storefront key."""
    r = search_only_client.get("/architecture")
    observations["status"] = r.status_code
    assert r.status_code == 403


@spec_assertion(
    requirement="R23",
    assertion="the attestation reports the ACTIVE pipeline, not the skeleton",
)
def test_active_topology_reflects_the_tenant(client, unprovisioned_client,
                                             observations):
    """A provisioned and an unprovisioned tenant must get DIFFERENT topologies from
    the same process -- otherwise the endpoint is describing the code rather than
    attesting to what runs."""
    provisioned = client.get("/architecture").json()
    bare = unprovisioned_client.get("/architecture").json()
    p_slots = [a["slot"] for a in provisioned["pipeline"]["active"]]
    b_slots = [a["slot"] for a in bare["pipeline"]["active"]]
    observations["provisioned"] = p_slots
    observations["bare"] = b_slots
    assert "rules" in p_slots and "page" in p_slots
    assert "rules" not in b_slots and "page" not in b_slots
    # The SKELETON is the same for both -- it is a property of the build.
    assert provisioned["pipeline"]["skeleton"] == bare["pipeline"]["skeleton"]


@spec_assertion(
    requirement="R23",
    assertion="each active slot names the concrete class filling it",
)
def test_active_slots_name_their_provider(client, observations):
    """"A stage ran" is not attestable. "csearch.rules.stage.RulesStage ran" is."""
    active = client.get("/architecture").json()["pipeline"]["active"]
    by_slot = {a["slot"]: a["provider"] for a in active}
    observations["providers"] = by_slot
    assert by_slot["rules"].endswith("RulesStage")
    assert by_slot["rules"].startswith("csearch.rules.")
    assert by_slot["page"].startswith("csearch.experience.")


@spec_assertion(
    requirement="R23",
    assertion="model provenance is COMPUTED (sha256), not declared",
)
def test_model_provenance_is_hashed(client, observations):
    """A declared hash is a hash of what someone believed was deployed."""
    models = client.get("/architecture").json()["models"]
    observations["embedder"] = {
        k: v for k, v in models["embedder"].items() if k != "sha256"
    }
    emb = models["embedder"]
    if not emb["present"]:
        import pytest

        pytest.skip("model not fetched; run ./ops/bin/fetch-models.sh")
    assert len(emb["sha256"]) == 64
    assert emb["bytes"] > 0
    assert emb["execution_provider"] == "CPUExecutionProvider"


@spec_assertion(
    requirement="R23",
    assertion="the attestation states honestly when there is no test evidence",
)
def test_evidence_absence_is_stated_not_faked(client, tmp_path, monkeypatch,
                                              observations):
    """🔴 An attestation that invents a green test result is worse than no
    attestation."""
    from csearch.capability import attest

    summary = attest.evidence_summary(tmp_path / "nope.json")
    observations["summary"] = summary
    assert summary["present"] is False
    assert "no artifact" in summary["detail"]


@spec_assertion(
    requirement="R23",
    assertion="the attestation names the declared capabilities and what is off",
)
def test_capabilities_section_is_complete(client, observations):
    caps = client.get("/architecture").json()["capabilities"]
    observations["declared"] = caps["declared"]
    assert len(caps["declared"]) == 8
    assert set(caps["effective"]) <= set(caps["declared"])
    assert all(
        {"name", "reason", "detail"} <= set(u) for u in caps["unavailable"]
    )
