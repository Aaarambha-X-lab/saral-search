"""The tenant gate: what this TENANT bought."""

import pytest
from tests.evidence import spec_assertion

from csearch.capability.resolve import PipelineKey
from csearch.capability.store import TenantCapabilityStore


@spec_assertion(
    requirement="R10", assertion="a tenant with no rows gets NOTHING, not everything"
)
def test_absent_rows_mean_disabled(db, engine, observations):
    """🔴 The single most important default in this plan. "No row" must mean OFF.
    Defaulting to ON would enable behavioural capture on a tenant that never asked
    for it, the moment the framework shipped."""
    enabled = TenantCapabilityStore(engine).enabled_for(
        PipelineKey(tenant_id="never-configured")
    )
    observations["enabled"] = sorted(enabled)
    assert enabled == set()


@spec_assertion(requirement="R10", assertion="only rows with enabled=true are returned")
def test_disabled_rows_are_not_returned(db, engine):
    store = TenantCapabilityStore(engine)
    key = PipelineKey(tenant_id="acme")
    store.set(key, "cms", True, actor="test")
    store.set(key, "rerank", False, actor="test")
    assert store.enabled_for(key) == {"cms"}


@spec_assertion(requirement="R10", assertion="one tenant cannot see another's rows")
def test_tenant_isolation(db, engine):
    store = TenantCapabilityStore(engine)
    store.set(PipelineKey(tenant_id="acme"), "cms", True, actor="test")
    assert store.enabled_for(PipelineKey(tenant_id="rival")) == set()


@spec_assertion(requirement="R15", assertion="one pipeline cannot see another's rows")
def test_pipeline_isolation(db, engine, observations):
    store = TenantCapabilityStore(engine)
    store.set(PipelineKey("acme", "b2b"), "cms", True, actor="test")
    observations["b2b"] = sorted(store.enabled_for(PipelineKey("acme", "b2b")))
    observations["default"] = sorted(store.enabled_for(PipelineKey("acme", "default")))
    assert store.enabled_for(PipelineKey("acme", "default")) == set()
    assert store.enabled_for(PipelineKey("acme", "b2b")) == {"cms"}


@spec_assertion(requirement="R28", assertion="a write records the actor, with no default")
def test_the_actor_is_required(db, engine):
    store = TenantCapabilityStore(engine)
    with pytest.raises(TypeError):
        store.set(PipelineKey("acme"), "cms", True)  # type: ignore[call-arg]


@spec_assertion(requirement="R10", assertion="setting the same row twice updates it")
def test_upsert_rather_than_duplicate(db, engine):
    store = TenantCapabilityStore(engine)
    key = PipelineKey("acme")
    store.set(key, "cms", True, actor="first")
    store.set(key, "cms", False, actor="second")
    assert store.enabled_for(key) == set()


@spec_assertion(
    requirement="R7",
    assertion="a DPIA acknowledgement is keyed on tenant alone, not per pipeline",
)
def test_privacy_acknowledgement_is_tenant_wide(db, engine):
    """A DPIA is a decision about an organisation's data, not about one search
    surface. Acknowledging it for `b2b` and not `default` would be meaningless."""
    store = TenantCapabilityStore(engine)
    store.acknowledge("acme", "signals", actor="test")
    assert store.privacy_acked("acme") == {"signals"}
    assert store.privacy_acked("rival") == set()
