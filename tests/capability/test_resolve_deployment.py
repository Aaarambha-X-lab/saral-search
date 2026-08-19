"""The deployment gate: what this INSTALLATION may run."""

import dataclasses

import pytest
from tests.evidence import spec_assertion

from csearch.capability.declare import CAPABILITIES
from csearch.capability.resolve import PipelineKey, deployment_gate


@spec_assertion(
    requirement="R15", assertion="PipelineKey defaults its pipeline to 'default'"
)
def test_pipeline_key_defaults():
    assert PipelineKey(tenant_id="acme").pipeline == "default"


@spec_assertion(requirement="R15", assertion="PipelineKey is frozen and hashable")
def test_pipeline_key_is_frozen_and_hashable():
    key = PipelineKey(tenant_id="acme")
    with pytest.raises(dataclasses.FrozenInstanceError):
        key.tenant_id = "other"  # type: ignore[misc]
    assert len({key, PipelineKey(tenant_id="acme")}) == 1


@spec_assertion(
    requirement="R9",
    assertion="an absent CSEARCH_CAPABILITIES admits every declared capability",
)
def test_absent_env_admits_everything(observations):
    allowed = deployment_gate(None)
    observations["allowed"] = sorted(allowed)
    assert allowed == set(CAPABILITIES)


@spec_assertion(
    requirement="R9", assertion="the deployment gate is a whitelist, not a blacklist"
)
def test_env_narrows_to_exactly_what_is_named():
    assert deployment_gate("cms,rules") == {"cms", "rules"}


@spec_assertion(
    requirement="R9", assertion="an EMPTY CSEARCH_CAPABILITIES admits nothing"
)
def test_empty_string_admits_nothing():
    """Distinct from ABSENT. `CSEARCH_CAPABILITIES=` is an operator saying "none",
    and reading it as "all" would silently enable the optional tier on a deployment
    that asked for a bare core."""
    assert deployment_gate("") == set()
    assert deployment_gate("   ") == set()


@spec_assertion(
    requirement="R9",
    assertion="an unknown name in the env is ignored and does not admit itself",
)
def test_unknown_names_are_ignored():
    """A config naming a capability from a NEWER build must not stop an older one
    from starting."""
    assert deployment_gate("cms,not_a_capability") == {"cms"}


@spec_assertion(requirement="R9", assertion="whitespace and case are normalised")
def test_env_parsing_is_forgiving_of_layout_but_not_of_meaning():
    assert deployment_gate(" cms , RULES ") == {"cms", "rules"}
