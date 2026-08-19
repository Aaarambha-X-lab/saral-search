"""The stage ORDER is the design, and three of its adjacencies were each bought with
a real defect:

  synonyms BEFORE rules    reversed, a rule matches the raw query while retrieval
                           uses the expanded one, so a merchandiser's rule silently
                           stops applying to the searches it was written for.
  page BEFORE rules        the page is the baseline layout and rules layer on top.
                           Reversed, an override renders BELOW its target.
  attributes BEFORE spell  "blackish" is a variant of a catalogue colour, not a
                           typo. The speller would suggest "blackest" (2 edits)
                           over "black" (3).

A later plan replaces the hardcoded list in api/deps.py with a builder over resolved
capabilities. A builder can silently reorder. This test exists so that it cannot.

If you are changing the pipeline deliberately, change the literal here in the SAME
commit and say why in the message.
"""

from tests.evidence import spec_assertion

from csearch.capability.declare import CAPABILITIES, SKELETON
from csearch.query.compose import build_pipeline

# Captured 2026-08-18 from the running composition root, not from a document.
# ELEVEN stages. Neither source in the repo agreed: the docstring on
# Services.pipeline names seven, and CLAUDE.md's architecture block says ten.
OBSERVED_ORDER = [
    "parse",
    "synonyms",
    "page",
    "rules",
    "retrieve",
    "rerank",
    "navigate",
    "attributes",
    "spell",
    "constraints",
    "present",
]


class _Named:
    """A stand-in provider. The frozen order is a property of the SKELETON and of
    build_pipeline, not of which concrete stages happen to be constructible on this
    box -- so this asserts the ALL-CAPABILITIES-ON order without needing a database,
    Solr or an ONNX session."""

    def __init__(self, name: str) -> None:
        self.name = name

    def run(self, ctx):
        return ctx


def _stage_names() -> list[str]:
    providers = {slot.name: _Named(slot.name) for slot in SKELETON}
    return [s.name for s in build_pipeline(SKELETON, providers)._stages]


def test_pipeline_order_is_exactly_the_frozen_sequence():
    assert _stage_names() == OBSERVED_ORDER


def test_the_three_defect_bought_adjacencies_hold():
    """Asserted as relative positions as well as the whole list. The full-list
    assertion fails on ANY change including harmless ones; these three fail only
    when a specific, expensive mistake is repeated -- so the failure message names
    which defect is being reintroduced."""
    names = _stage_names()
    assert names.index("synonyms") < names.index("rules"), (
        "rules must see the EXPANDED query, or a merchandiser rule silently stops "
        "applying to the searches it was written for"
    )
    assert names.index("page") < names.index("rules"), (
        "the page is the baseline layout and rules layer on top; reversed, an "
        "override renders below the thing it overrides"
    )
    assert names.index("attributes") < names.index("spell"), (
        "'blackish' is a catalogue colour variant, not a typo; the speller would "
        "confidently correct a word that was already right"
    )


def test_the_frozen_list_has_no_duplicates_and_is_not_empty():
    """A guard on the guard. If OBSERVED_ORDER were emptied during a refactor, the
    first test would pass trivially against an empty pipeline."""
    assert OBSERVED_ORDER
    assert len(OBSERVED_ORDER) == len(set(OBSERVED_ORDER))
    assert len(OBSERVED_ORDER) >= 10


@spec_assertion(
    requirement="R19",
    assertion="the skeleton and the frozen literal are the same sequence",
)
def test_the_skeleton_is_the_single_statement_of_the_order():
    """After the refactor there must be exactly ONE place that states the order.
    If SKELETON and this literal ever disagree, one of them is lying about the
    product."""
    assert [s.name for s in SKELETON] == OBSERVED_ORDER


@spec_assertion(
    requirement="R16",
    assertion="every optional slot in the skeleton is claimed by some capability, "
              "or is deliberately unclaimed",
)
def test_no_optional_slot_is_orphaned(observations):
    """A slot nothing can fill is dead weight in the skeleton, and a reader cannot
    tell it apart from one whose capability is merely disabled."""
    claimed = {s for cap in CAPABILITIES.values() for s in cap.slots}
    optional = {s.name for s in SKELETON if not s.core}
    unclaimed = optional - claimed
    observations["unclaimed"] = sorted(unclaimed)
    # `spell` is knowingly unclaimed: it is core behaviour with no capability of
    # its own yet. Anything else appearing here is a mistake.
    assert unclaimed == {"spell"}
