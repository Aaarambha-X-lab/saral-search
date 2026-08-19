"""A capability is a FACT ABOUT THE CODE, not runtime state. Frozen so nothing can
edit one at request time and change what a deployment claims to be."""

import dataclasses

import pytest
from tests.evidence import spec_assertion

from csearch.capability.declare import Capability


@spec_assertion(
    requirement="R1",
    assertion="a Capability declaration cannot be mutated after construction",
)
def test_capability_is_frozen(observations):
    cap = Capability(name="cms", slots=("page",), endpoints=("/pages",))
    with pytest.raises(dataclasses.FrozenInstanceError):
        cap.name = "other"  # type: ignore[misc]
    observations["fields"] = [f.name for f in dataclasses.fields(cap)]


@spec_assertion(
    requirement="R1",
    assertion="optional declaration fields default to empty tuples, not None",
)
def test_optional_fields_default_to_empty_tuples():
    """Defaulting to None would force every consumer to guard, and one that forgot
    would raise TypeError inside resolution -- at request time."""
    cap = Capability(name="migrate", slots=(), endpoints=())
    assert cap.requires == ()
    assert cap.needs_runtime == ()
    assert cap.privacy_sensitive is False


@spec_assertion(
    requirement="R1",
    assertion="a Capability is hashable so it can be a set member or dict key",
)
def test_capability_is_hashable():
    cap = Capability(name="rules", slots=("rules",), endpoints=())
    assert len({cap, cap}) == 1


@pytest.mark.parametrize("bad_name", ["", "  ", "Has Space", "UPPER", "with-dash"])
@spec_assertion(
    requirement="R1",
    assertion="capability names are validated to lower_snake at construction",
)
def test_invalid_capability_names_are_rejected(bad_name):
    """The name is a database value and a JSON key in GET /capabilities. A loose
    name would make the API response shape depend on a typo."""
    with pytest.raises(ValueError):
        Capability(name=bad_name, slots=(), endpoints=())


@spec_assertion(
    requirement="R1",
    assertion="a list passed where a tuple is required is rejected, not coerced",
)
def test_mutable_sequences_are_rejected():
    """`frozen=True` guards REBINDING, not mutation: `cap.slots.append(...)` would
    succeed on a frozen dataclass if slots were a list."""
    with pytest.raises(TypeError):
        Capability(name="cms", slots=["page"], endpoints=())  # type: ignore[arg-type]


# ── the skeleton (R3) ─────────────────────────────────────────────────────────
from csearch.capability.declare import CAPABILITY_SLOTS, SKELETON  # noqa: E402


@spec_assertion(
    requirement="R3",
    assertion="the skeleton order matches the frozen pipeline order exactly",
)
def test_skeleton_matches_the_frozen_pipeline_order(observations):
    """The skeleton is the SAME sequence the composition root builds today. There
    must be exactly ONE statement of the pipeline order in the repository, so this
    imports the tested literal rather than restating it. Two copies would be the
    drift this framework exists to eliminate."""
    from tests.query.test_frozen_pipeline_order import OBSERVED_ORDER

    assert [s.name for s in SKELETON] == OBSERVED_ORDER
    observations["skeleton"] = [s.name for s in SKELETON]


@spec_assertion(
    requirement="R3",
    assertion="core slots and capability slots are distinguished and disjoint",
)
def test_core_and_capability_slots_are_distinguished():
    core = {s.name for s in SKELETON if s.core}
    optional = {s.name for s in SKELETON if not s.core}
    assert core == {
        "parse",
        "retrieve",
        "navigate",
        "attributes",
        "constraints",
        "present",
    }
    assert optional == {"synonyms", "page", "rules", "rerank", "spell"}
    assert core & optional == set()


@spec_assertion(
    requirement="R3",
    assertion="CAPABILITY_SLOTS is derived from SKELETON, not hand-maintained",
)
def test_capability_slots_is_derived():
    """A second hand-kept list guarantees the two drift."""
    assert CAPABILITY_SLOTS == tuple(s.name for s in SKELETON if not s.core)


@spec_assertion(requirement="R3", assertion="skeleton slot names are unique")
def test_skeleton_slot_names_are_unique():
    names = [s.name for s in SKELETON]
    assert len(names) == len(set(names))


@spec_assertion(
    requirement="R3",
    assertion="a Slot cannot be mutated, so the order cannot be edited at runtime",
)
def test_slots_are_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        SKELETON[0].core = False  # type: ignore[misc]
