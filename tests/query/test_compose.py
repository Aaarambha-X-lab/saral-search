"""The pipeline is built FROM the resolved set. An unfilled slot is OMITTED."""

import pytest
from tests.evidence import spec_assertion

from csearch.capability.declare import SKELETON
from csearch.query.compose import build_pipeline


class FakeStage:
    def __init__(self, name: str) -> None:
        self.name = name

    def run(self, ctx):
        return ctx


def _providers(*names):
    return {n: FakeStage(n) for n in names}


@spec_assertion(
    requirement="R16",
    assertion="the built pipeline follows the core skeleton order, not the "
    "provider dict order",
)
def test_order_comes_from_the_skeleton(observations):
    """The dict is deliberately assembled in a different order from the skeleton. If
    composition ever iterated the providers instead of the skeleton, this fails."""
    core = _providers(
        "parse", "retrieve", "navigate", "attributes", "constraints", "present"
    )
    optional = _providers("spell", "rerank", "rules", "page", "synonyms")
    runner = build_pipeline(SKELETON, {**optional, **core})
    names = [s.name for s in runner._stages]
    observations["order"] = names
    assert names == [s.name for s in SKELETON]


@spec_assertion(
    requirement="R17",
    assertion="an unfilled slot is OMITTED from the pipeline, not stubbed",
)
def test_missing_provider_is_omitted(observations):
    """🔴 Not present-with-zero-ms. A no-op stage appears in diag.stages with
    ms: 0.0 and reads as "it ran and did nothing", which is indistinguishable from
    the silent failures this whole framework exists to remove."""
    providers = _providers(
        "parse", "retrieve", "navigate", "attributes", "constraints", "present",
        "rules", "page", "synonyms",
    )
    runner = build_pipeline(SKELETON, providers)  # no `rerank`, no `spell`
    names = [s.name for s in runner._stages]
    observations["names"] = names
    assert "rerank" not in names
    assert "spell" not in names
    assert names == [s.name for s in SKELETON if s.name not in {"rerank", "spell"}]


@spec_assertion(
    requirement="R16", assertion="a missing CORE provider is an error, not an omission"
)
def test_a_missing_core_provider_raises():
    """Core is always present by definition. Omitting `retrieve` would return a
    pipeline that searches nothing and reports success."""
    with pytest.raises(ValueError, match="retrieve"):
        build_pipeline(SKELETON, _providers("parse", "present"))


@spec_assertion(
    requirement="R16", assertion="a provider for an unknown slot is rejected"
)
def test_an_unknown_provider_is_rejected():
    providers = _providers(*[s.name for s in SKELETON], "not_a_slot")
    with pytest.raises(ValueError, match="not_a_slot"):
        build_pipeline(SKELETON, providers)


@spec_assertion(
    requirement="R4", assertion="a slot whose run_if is False is omitted at build time"
)
def test_run_if_false_omits_the_stage():
    providers = {s.name: FakeStage(s.name) for s in SKELETON}
    runner = build_pipeline(SKELETON, providers, predicates={"spell": lambda: False})
    assert "spell" not in [s.name for s in runner._stages]


@spec_assertion(requirement="R4", assertion="a slot whose run_if is True is kept")
def test_run_if_true_keeps_the_stage():
    """Without this the predicate could be dropping everything and the test above
    would still pass -- trap #9."""
    providers = {s.name: FakeStage(s.name) for s in SKELETON}
    runner = build_pipeline(SKELETON, providers, predicates={"spell": lambda: True})
    assert "spell" in [s.name for s in runner._stages]
