"""The registry is the product's optional tier, stated once, in code."""

import pytest
from tests.evidence import spec_assertion

from csearch.capability.declare import (
    CAPABILITIES,
    CAPABILITY_SLOTS,
    Capability,
    RegistryError,
    validate_registry,
)


@spec_assertion(
    requirement="R8", assertion="the eight existing capabilities are declared"
)
def test_the_eight_capabilities_are_declared(observations):
    assert set(CAPABILITIES) == {
        "cms",
        "rules",
        "semantic",
        "rerank",
        "signals",
        "recommend",
        "personalize",
        "migrate",
    }
    observations["declared"] = sorted(CAPABILITIES)


@spec_assertion(
    requirement="R8",
    assertion="recommend does NOT require signals, so a working endpoint stays up",
)
def test_recommend_does_not_require_signals():
    """recommend/ is STRUCTURAL today -- measured on production 2026-08-16: 34
    queries all time, zero events. Declaring requires=("signals",) would take a
    working endpoint dark the moment the framework lands."""
    assert CAPABILITIES["recommend"].requires == ()


@spec_assertion(
    requirement="R7",
    assertion="behavioural capabilities are flagged privacy_sensitive, others are not",
)
def test_behavioural_capabilities_are_flagged_privacy_sensitive():
    assert CAPABILITIES["signals"].privacy_sensitive is True
    assert CAPABILITIES["personalize"].privacy_sensitive is True
    # And the ones that are not, are not -- otherwise the flag means nothing.
    assert CAPABILITIES["cms"].privacy_sensitive is False
    assert CAPABILITIES["rules"].privacy_sensitive is False


@spec_assertion(
    requirement="R8",
    assertion="capabilities needing a model declare the probe that checks it",
)
def test_model_backed_capabilities_declare_a_runtime_probe():
    assert CAPABILITIES["semantic"].needs_runtime == ("embedder_model",)
    assert CAPABILITIES["rerank"].needs_runtime == ("reranker_model",)
    assert CAPABILITIES["signals"].needs_runtime == ("event_pepper",)


@spec_assertion(
    requirement="R2", assertion="every declared slot exists in the core skeleton"
)
def test_every_declared_slot_exists_in_the_skeleton():
    for cap in CAPABILITIES.values():
        for slot in cap.slots:
            assert slot in CAPABILITY_SLOTS, (
                f"{cap.name} claims slot {slot!r}, which core does not own"
            )


@spec_assertion(
    requirement="R2",
    assertion="a capability claiming a nonexistent slot fails validation",
)
def test_a_capability_claiming_an_unknown_slot_is_rejected():
    with pytest.raises(RegistryError, match="nonexistent"):
        validate_registry(
            {"x": Capability(name="x", slots=("nonexistent",), endpoints=())}
        )


@spec_assertion(
    requirement="R2", assertion="two capabilities cannot claim the same slot"
)
def test_two_capabilities_cannot_claim_the_same_slot():
    """Which one wins would be dictionary order -- undefined product behaviour."""
    with pytest.raises(RegistryError, match="rules"):
        validate_registry(
            {
                "a": Capability(name="a", slots=("rules",), endpoints=()),
                "b": Capability(name="b", slots=("rules",), endpoints=()),
            }
        )


@spec_assertion(requirement="R5", assertion="a requires-cycle fails validation")
def test_a_dependency_cycle_is_rejected():
    with pytest.raises(RegistryError, match="cycle"):
        validate_registry(
            {
                "a": Capability(name="a", slots=(), endpoints=(), requires=("b",)),
                "b": Capability(name="b", slots=(), endpoints=(), requires=("a",)),
            }
        )


@spec_assertion(
    requirement="R5", assertion="requiring an undeclared capability fails validation"
)
def test_requiring_an_undeclared_capability_is_rejected():
    with pytest.raises(RegistryError, match="ghost"):
        validate_registry(
            {"a": Capability(name="a", slots=(), endpoints=(), requires=("ghost",))}
        )


@spec_assertion(
    requirement="R2",
    assertion="a registry key that disagrees with its capability name is rejected",
)
def test_a_mismatched_registry_key_is_rejected():
    with pytest.raises(RegistryError, match="does not match"):
        validate_registry({"wrong": Capability(name="right", slots=(), endpoints=())})


@spec_assertion(
    requirement="R2", assertion="the shipped registry passes its own validation"
)
def test_the_shipped_registry_is_valid():
    validate_registry(CAPABILITIES)  # must not raise


@spec_assertion(requirement="R2", assertion="the registry is a read-only mapping")
def test_the_registry_cannot_be_mutated():
    with pytest.raises(TypeError):
        CAPABILITIES["injected"] = Capability(  # type: ignore[index]
            name="injected", slots=(), endpoints=()
        )
