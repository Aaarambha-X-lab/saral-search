"""Recommendations from catalogue structure.

Why not co-purchase
-------------------
Measured on production 2026-08-16: **34 queries all time, zero events.**
Co-occurrence needs ~10,000 sessions and learning-to-rank ~100,000 impressions.
So behavioural recommendations are not blocked on a DPIA -- they are blocked on
there being no shoppers, and a first customer is in exactly the same position on
day one. Something has to work before the data exists.

🔴 It says so. A structural recommendation presented as behavioural is a claim
about shoppers nobody measured, and it is the claim every black-box recommender
lets you assume. Every result here carries `Reason.CATALOGUE_STRUCTURE` and a
sentence, the same rule the facet recommender follows.

The scoring is deliberately simple and explainable: same category, then shared
attributes. Nothing here is tuned, because there is no signal to tune against --
and a tuned constant with no measurement behind it is a number pretending to be
a finding.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from csearch.model.document import CPD
from csearch.model.enums import Availability

# Same category is the strongest structural signal, so it outweighs any number
# of shared attributes across categories: a brown hat is not a substitute for a
# brown boot.
CATEGORY_WEIGHT = 10.0
ATTRIBUTE_WEIGHT = 1.0


class Reason(StrEnum):
    CATALOGUE_STRUCTURE = "catalogue_structure"


@dataclass(frozen=True)
class Recommendation:
    doc_id: str
    score: float
    reason: Reason
    explanation: str


class Recommender:
    """Takes the catalogue in memory.

    Fine at 5,000 products and wrong at a million -- at which point this becomes
    a precomputed similarity table built during Lane A, not a scan. Stated here
    rather than discovered in production.
    """

    def __init__(self, catalogue: list[CPD]) -> None:
        self._catalogue = catalogue

    def similar(self, tenant_id: str, doc_id: str,
                limit: int = 5) -> list[Recommendation]:
        seed = next((d for d in self._catalogue
                     if d.doc_id == doc_id and d.scope.tenant_id == tenant_id),
                    None)
        if seed is None:
            return []

        seed_attrs = {(a.key, str(a.value)) for a in seed.attributes}
        scored: list[Recommendation] = []

        for other in self._catalogue:
            if other.doc_id == seed.doc_id:
                continue  # recommending a product to itself wastes a slot
            if other.scope.tenant_id != tenant_id:
                continue
            if other.merchandising.exclude_from_search:
                continue  # the same boundary search and autocomplete honour
            if other.availability.status is not Availability.IN_STOCK:
                continue  # recommending the unbuyable is worse than nothing

            same_category = (
                seed.taxonomy.primary_category is not None
                and other.taxonomy.primary_category == seed.taxonomy.primary_category
            )
            shared = seed_attrs & {(a.key, str(a.value)) for a in other.attributes}
            score = (CATEGORY_WEIGHT if same_category else 0.0) \
                + ATTRIBUTE_WEIGHT * len(shared)
            if score <= 0:
                continue

            scored.append(Recommendation(
                doc_id=other.doc_id, score=score,
                reason=Reason.CATALOGUE_STRUCTURE,
                explanation=_explain(same_category, sorted(k for k, _ in shared)),
            ))

        # doc_id as a tie-break, for the same reason the query sort has one:
        # equal scores must not reorder between calls.
        scored.sort(key=lambda r: (-r.score, r.doc_id))
        return scored[:limit]


def _explain(same_category: bool, shared: list[str]) -> str:
    parts = []
    if same_category:
        parts.append("same category")
    if shared:
        parts.append(f"shares {', '.join(shared)}")
    # Never "customers also bought". Nobody measured that.
    return " · ".join(parts) + " (from the catalogue, not from shopper behaviour)"
