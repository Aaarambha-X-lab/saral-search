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
from dataclasses import dataclass, replace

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
    # The twin, when this was rejected as a duplicate. Named, because "this is
    # redundant" is not actionable without saying redundant with WHAT.
    duplicate_of: str | None = None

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
                total: int, doc_count: int | None = None) -> FacetScore:
    """Four terms, each of which can be said out loud.

    `doc_count` is how many documents carry the field AT ALL, which is a
    different question from how many are accounted for by `counts`.

    🔴 They diverge the moment a field has more distinct values than the facet
    limit, and every interesting field in a real catalogue does. Summing counts
    then measures the top N values and calls it coverage: `brand_exact` read as
    25% when it is on 96% of 400,000 products. Coverage is the primary gate, so
    that rejects the best facets in the catalogue with a confident sentence
    attached. Pass it from `SolrAdapter.field_doc_counts`.

    The observed sum is still the right denominator for balance and
    selectivity -- those describe the distribution in hand, not the field.
    """
    observed = sum(c for _, c in counts)
    covered = observed if doc_count is None else doc_count
    coverage = covered / total if total else 0.0
    n = len(counts)

    # Normalised entropy: 1.0 = a perfectly even split, 0.0 = everything in one
    # bucket. A facet where 95% of products share a value separates nothing.
    balance = 0.0
    if observed and n > 1:
        h = -sum((c / observed) * math.log(c / observed) for _, c in counts if c)
        balance = h / math.log(n)

    # Clicking the median value should meaningfully reduce the set.
    median = sorted(c for _, c in counts)[n // 2] if n else 0
    selectivity = 1 - (median / observed) if observed else 0.0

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


def recommend_facets(counts_by_field: dict[str, dict[str, int]],
                     total: int,
                     docs_by_field: dict[str, int] | None = None,
                     ) -> list[FacetScore]:
    """Score every candidate, then reject the ones that say the same thing.

    Scoring is per-field, and that is precisely why it cannot see redundancy.
    On the real corpus `brand_exact` and `attr_s_brand` are the SAME data
    indexed twice -- 2,000 identical values on 100% of products -- and both
    scored well, so the screen recommended both. A merchandiser following that
    advice ships a panel with the same refinement in it twice.

    A feature whose selling point is judgement cannot recommend one distinction
    twice, so this is a gate like any other, recorded like any other.

    🔴 Identity is a SIMILARITY, not an equality, and the first version got
    that wrong. Requiring the value/count distributions to match exactly worked
    on the synthetic fixture -- where they were built identical -- and could
    never fire on real data. Measured on 400,000 products, `brand_exact` and
    `attr_s_brand` differ by 188 documents in 383,000 (0.05%) and agree on 987
    of 999 shared counts: 99.8% the same, exactly 0% detected. So the gate
    existed, was tested, and did nothing on the only case it was written for.
    """
    docs_by_field = docs_by_field or {}
    scored = {
        field: score_facet(field, sorted(counts.items(), key=lambda kv: -kv[1]),
                           total, doc_count=docs_by_field.get(field))
        for field, counts in counts_by_field.items()
    }

    for fields in _duplicate_groups(counts_by_field, docs_by_field):
        keeper = _preferred(fields)
        for field in fields:
            if field != keeper:
                scored[field] = replace(scored[field], score=0.0,
                                        rejected_because="duplicate",
                                        duplicate_of=keeper)

    return sorted(scored.values(), key=lambda s: (-s.score, s.field))


# Two fields are the same distinction when their value vocabularies almost
# coincide AND they are on almost the same documents. Both are required: a
# vocabulary match alone would merge `colour` with `secondary_colour`, and a
# document-count match alone would merge any two fields of similar popularity.
DUPLICATE_JACCARD = 0.95
DUPLICATE_DOC_TOLERANCE = 0.05
# Below this many distinct values, agreement is coincidence rather than
# evidence. Real catalogues are full of yes/no attributes, and on the 400,000
# product corpus `dual-sided_printing` and `batteries_required` were grouped as
# one distinction because both hold the single value "No" on a similar number of
# products. They are unrelated, and saying otherwise in a sentence a
# merchandiser reads is worse than saying nothing.
MIN_DUPLICATE_VALUES = 5


def _duplicate_groups(counts_by_field: dict[str, dict[str, int]],
                      docs_by_field: dict[str, int]) -> list[list[str]]:
    """Fields carrying one fact under several names.

    Compared pairwise, but only within a document-count window: sorted by size,
    the scan stops as soon as the next field is more than the tolerance larger.
    A real catalogue offers ~1,500 candidates and the naive all-pairs form is
    over a million set intersections, which would make the screen slower than
    the 333 sequential facet queries it just stopped making.
    """
    def size(f: str) -> int:
        return docs_by_field.get(f) or sum(counts_by_field[f].values())

    fields = [f for f in sorted(counts_by_field, key=lambda f: (size(f), f))
              if len(counts_by_field[f]) >= MIN_DUPLICATE_VALUES]
    values = {f: set(counts_by_field[f]) for f in fields}

    groups: list[list[str]] = []
    claimed: set[str] = set()
    for i, a in enumerate(fields):
        if a in claimed or not values[a]:
            continue
        group = [a]
        ceiling = size(a) * (1 + DUPLICATE_DOC_TOLERANCE)
        for b in fields[i + 1:]:
            if size(b) > ceiling:
                break  # sorted ascending, so nothing further can qualify
            if b in claimed or not values[b]:
                continue
            union = values[a] | values[b]
            if union and len(values[a] & values[b]) / len(union) >= DUPLICATE_JACCARD:
                group.append(b)
                claimed.add(b)
        if len(group) > 1:
            claimed.add(a)
            groups.append(group)
    return groups


def _preferred(fields: list[str]) -> str:
    """Which twin survives. A declared field beats an `attr_*` mirror of it,
    because the declared one is what the query layer already searches and
    boosts; the mirror is an accident of the feed projecting brand twice.
    Otherwise alphabetical, so the answer never depends on dict order."""
    declared = sorted(f for f in fields if f in CANDIDATE_FIELDS)
    return declared[0] if declared else sorted(fields)[0]


def explain(s: FacetScore, total: int) -> str:
    """The sentence a merchandiser reads instead of a black box.

    🔴 It branches on the gate that FIRED, never on the thresholds again.
    Re-deriving the verdict here is how the sentence and the number came to
    disagree twice -- see score_facet.
    """
    if s.rejected_because == "duplicate":
        # NOT "identical". Detection is a similarity -- 95% shared vocabulary on
        # the same products -- and claiming exactness would be the sentence
        # disagreeing with what the gate actually measured, which is the failure
        # this whole module is built to avoid.
        return (f"the same distinction as {s.duplicate_of} — nearly all of its "
                f"{s.values} values, on the same products. Offering both puts "
                f"one refinement in the panel twice")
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
