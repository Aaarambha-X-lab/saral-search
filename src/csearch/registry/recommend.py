"""Which attributes deserve to be facets, and why — in a sentence.

The differentiator, stated in `2026-08-15-attribute-registry-design.md`:
auto-faceting exists elsewhere (Constructor, Bloomreach) as a **black box**, and
a merchandiser asking *"why is Material showing and Finish not?"* gets no
answer. This is the resolution inspector's philosophy applied to facets.

**Deliberately not machine learning.** The fifth and best signal — whether
shoppers actually use a facet — needs behavioural events, which are off pending
a DPIA. A model trained on synthetic refinements would be a model of nothing,
the same reason learning-to-rank is deferred. So: four statistical terms, each
of which can be said out loud, and a fifth added when the data is real.

Pure computation. It takes counts and returns a score with its reasoning; it
knows nothing about Solr or Postgres, which is what lets the CLI, the workbench
and a test all use the same maths. `tools/facet_recommender.py` is the CLI over
this, and the workbench screen is the other caller.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Which fields are even eligible to become a facet. Shared, because the CLI and
# the workbench screen each had their OWN copy and they had already drifted --
# the CLI considered `record_type` and the screen did not, so the two callers of
# this module answered the same question differently.
CANDIDATE_PREFIXES = ("attr_s_", "attr_ms_", "attr_i_", "attr_f_", "attr_b_")
CANDIDATE_FIELDS = ("brand_exact", "primary_category", "availability_s",
                    "record_type")


def candidate_fields(names: list[str]) -> list[str]:
    """The facet-eligible subset of the field names really in the index.

    Takes NAMES rather than reading Solr, so the workbench, the CLI and a unit
    test all narrow identically without this module learning what Solr is.
    """
    return sorted(
        n for n in names
        if n.startswith(CANDIDATE_PREFIXES) or n in CANDIDATE_FIELDS
    )


# Below this, a facet applies to too little of the set to be worth a slot.
MIN_COVERAGE = 0.10
# One value is no choice at all; hundreds is an unusable plain list.
MIN_VALUES, MAX_VALUES = 2, 40
# One value holding almost everything separates nothing, however well covered.
MIN_BALANCE = 0.35


@dataclass(frozen=True)
class FacetScore:
    field: str
    coverage: float
    values: int
    balance: float
    selectivity: float
    size_fit: float
    score: float
    top: list[tuple[str, int]]
    # Which gate rejected it, or None. The explanation READS this rather than
    # re-deriving it, so the sentence cannot disagree with the number.
    rejected_because: str | None = None

    @property
    def recommended(self) -> bool:
        return self.score > 0

    @property
    def facet_kind(self) -> str:
        """High cardinality picks the facet TYPE; it does not disqualify the
        attribute. A brand facet with 105 values is normal in commerce — you
        show the top ten and a search box."""
        return "searchable" if self.values > MAX_VALUES else "list"


def score_facet(field: str, counts: list[tuple[str, int]],
                total: int) -> FacetScore:
    """Four terms, each of which can be said out loud."""
    covered = sum(c for _, c in counts)
    coverage = covered / total if total else 0.0
    n = len(counts)

    # Normalised entropy: 1.0 = a perfectly even split, 0.0 = everything in one
    # bucket. A facet where 95% of products share a value separates nothing.
    balance = 0.0
    if covered and n > 1:
        h = -sum((c / covered) * math.log(c / covered) for _, c in counts if c)
        balance = h / math.log(n)

    # Clicking the median value should meaningfully reduce the set.
    median = sorted(c for _, c in counts)[n // 2] if n else 0
    selectivity = 1 - (median / covered) if covered else 0.0

    if n < MIN_VALUES:
        size_fit = 0.0
    elif n <= MAX_VALUES:
        size_fit = 1.0
    else:
        # Gentle, because a searchable facet handles high cardinality fine.
        size_fit = max(0.25, 1 - (n - MAX_VALUES) / 400)

    # 🔴 Every rejection the explanation can utter is a GATE here, and the gate
    # that fired is RECORDED so the sentence reads it instead of re-deriving it.
    #
    # Until 2026-08-16 the thresholds were narrative only, and the two disagreed
    # twice: an attribute on 4% of products scored 0.03 -- above zero, therefore
    # "recommended" -- while its sentence said "too few for a panel slot"; and a
    # 95/5 split scored 0.15 while its sentence said "barely narrows anything".
    # That is exactly the black-box failure this module exists to prevent, and
    # re-deriving the verdict in two places is how it happened. Both were found
    # by the first tests ever written for this code.
    rejected_because = None
    if coverage < MIN_COVERAGE:
        rejected_because = "coverage"
    elif n < MIN_VALUES:
        rejected_because = "single_value"
    elif balance < MIN_BALANCE:
        rejected_because = "lopsided"

    raw = coverage * balance * size_fit * (0.5 + 0.5 * selectivity)

    return FacetScore(
        field=field, coverage=coverage, values=n, balance=balance,
        selectivity=selectivity, size_fit=size_fit,
        score=0.0 if rejected_because else raw,
        top=counts[:3],
        rejected_because=rejected_because,
    )


def explain(s: FacetScore, total: int) -> str:
    """The sentence a merchandiser reads instead of a black box.

    🔴 It branches on the gate that FIRED, never on the thresholds again.
    Re-deriving the verdict here is how the sentence and the number came to
    disagree twice -- see score_facet.
    """
    if s.rejected_because == "coverage":
        return (f"only {s.coverage:.0%} of products carry it — too few for a "
                f"panel slot")
    if s.rejected_because == "single_value":
        return "every product shares one value, so it separates nothing"
    if s.rejected_because == "lopsided":
        top, n = s.top[0]
        return (f"lopsided: '{top}' holds {n}/{total} on its own, so refining "
                f"barely narrows anything")
    if s.values > MAX_VALUES:
        return (f"{s.values} values, present on {s.coverage:.0%} — too many for "
                f"a plain list: recommend a SEARCHABLE facet (top 10 + search)")
    return (f"present on {s.coverage:.0%}, {s.values} values, splits evenly "
            f"(balance {s.balance:.2f}), median refinement removes "
            f"{s.selectivity:.0%}")
