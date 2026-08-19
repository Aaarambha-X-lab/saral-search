"""The four gates together: order, no-cascade, privacy, suppression."""

import pytest
from tests.evidence import spec_assertion

from csearch.capability.resolve import (
    CapabilityDependencyError,
    PipelineKey,
    SuppressionLog,
    resolve,
    validate_activation,
)

ALL_PROBES = {"reranker_model": True, "embedder_model": True, "event_pepper": True}


def _resolve(**kw):
    base = dict(
        key=PipelineKey("acme"),
        deployment=None,
        tenant_enabled={"cms", "rules", "rerank", "signals", "recommend", "semantic"},
        probes=dict(ALL_PROBES),
        privacy_acked={"signals"},
        tripped=set(),
    )
    base.update(kw)
    return resolve(**base)


@spec_assertion(
    requirement="R13",
    assertion="the reported reason is the FIRST gate that failed, not the last",
)
def test_first_failure_wins(observations):
    """A capability failing both tenant and runtime reports `tenant`, because "this
    tenant did not buy it" is more actionable than "no model on disk"."""
    r = _resolve(tenant_enabled=set(), probes={"reranker_model": False})
    why = r.why_not("rerank")
    observations["reason"] = why.reason
    assert why.reason == "tenant"


@spec_assertion(requirement="R13", assertion="deployment beats tenant")
def test_deployment_beats_tenant():
    r = _resolve(deployment="cms")
    assert r.why_not("rules").reason == "deployment"
    assert r.is_on("cms")


@spec_assertion(
    requirement="R11",
    assertion="a failed probe removes an otherwise-enabled capability",
)
def test_a_failed_probe_removes_the_capability(observations):
    r = _resolve(probes={**ALL_PROBES, "reranker_model": False})
    observations["detail"] = r.why_not("rerank").detail
    assert not r.is_on("rerank")
    assert r.why_not("rerank").reason == "runtime"
    # And the ones whose probes are fine are untouched.
    assert r.is_on("semantic")


@spec_assertion(
    requirement="R7",
    assertion="a privacy-sensitive capability needs an acknowledgement even with "
    "its probe green",
)
def test_privacy_gate_blocks_signals_without_acknowledgement(observations):
    r = _resolve(privacy_acked=set())
    observations["reason"] = r.why_not("signals").reason
    assert not r.is_on("signals")
    assert r.why_not("signals").reason == "privacy"


@spec_assertion(
    requirement="R7",
    assertion="an acknowledged privacy capability with a green probe IS effective",
)
def test_privacy_gate_passes_when_acknowledged():
    """Without this the privacy gate could be refusing everything and the test
    above would still pass -- trap #9."""
    assert _resolve().is_on("signals")


@spec_assertion(
    requirement="R12", assertion="a tripped breaker removes only what it names"
)
def test_health_removes_only_the_tripped_capability():
    r = _resolve(tripped={"rerank"})
    assert not r.is_on("rerank")
    assert r.why_not("rerank").reason == "health"
    assert r.is_on("cms")


@spec_assertion(
    requirement="R6",
    assertion="enabling a capability whose prerequisite is off RAISES and does NOT "
    "enable the prerequisite",
)
def test_no_auto_cascade(observations):
    """🔴 The failure mode we most fear. `signals` is behavioural capture -- a
    privacy decision needing a DPIA, a consent surface, a retention period and a
    pepper-rotation policy decided BEFORE the first event. A config toggle must not
    start collecting personal data as a side effect."""
    active: set[str] = set()
    with pytest.raises(CapabilityDependencyError, match="signals"):
        validate_activation(requested={"personalize"}, active=active)
    observations["active_after"] = sorted(active)
    # Asserting only the exception would pass even if the cascade ran first.
    assert "signals" not in active


@spec_assertion(
    requirement="R6", assertion="enabling both together in one call is allowed"
)
def test_explicit_pair_is_allowed():
    validate_activation(requested={"personalize", "signals"}, active=set())


@spec_assertion(
    requirement="R6", assertion="an already-active prerequisite satisfies the check"
)
def test_active_prerequisite_satisfies():
    validate_activation(requested={"personalize"}, active={"signals"})


@spec_assertion(requirement="R6", assertion="an unknown capability name is rejected")
def test_unknown_capability_is_rejected():
    with pytest.raises(CapabilityDependencyError, match="unknown"):
        validate_activation(requested={"not_real"}, active=set())


@spec_assertion(
    requirement="R14",
    assertion="a suppression is logged once per window, not once per request",
)
def test_suppression_is_logged_once_per_window():
    """A tripped breaker on a loaded box must not add a log storm to the load."""
    clock = iter([0.0, 1.0, 2.0, 61.0])
    log = SuppressionLog(clock=lambda: next(clock), window_s=60.0)
    assert log.should_emit("rerank", "acme", "health") is True
    assert log.should_emit("rerank", "acme", "health") is False
    assert log.should_emit("rerank", "acme", "health") is False
    assert log.should_emit("rerank", "acme", "health") is True


@spec_assertion(
    requirement="R14",
    assertion="different capabilities, tenants and gates are rate-limited separately",
)
def test_suppression_keys_do_not_collide():
    """One tenant's tripped breaker must not silence another tenant's."""
    clock = iter([0.0, 0.1, 0.2])
    log = SuppressionLog(clock=lambda: next(clock), window_s=60.0)
    assert log.should_emit("rerank", "acme", "health") is True
    assert log.should_emit("rerank", "rival", "health") is True
    assert log.should_emit("rerank", "acme", "runtime") is True
