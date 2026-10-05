from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from csearch.model.plan import Boost


def compute_bayesian_ctr(
    clicks: int,
    impressions: int,
    prior_alpha: float = 5.0,
    prior_beta: float = 100.0,
) -> float:
    """Calculates smoothed CTR using Beta-Binomial conjugate prior.

    Prevents 1 click on 1 impression (100% CTR) from outranking
    1,000 clicks on 2,000 impressions (50% CTR).
    """
    return (clicks + prior_alpha) / (impressions + prior_beta)


@dataclass(frozen=True)
class ARTRule:
    query_norm: str
    doc_id: str
    boost_factor: float


class ARTEngine:
    """Automatic Relevance Tuning (ART) engine for closed-loop LTR.

    Applies empirical query-to-document boost factors derived from historical
    engagement telemetry (clicks, add-to-carts, purchases).
    """

    def __init__(
        self,
        rules: Mapping[str, Sequence[tuple[str, float]]] | None = None,
        max_boost: float = 3.0,
    ) -> None:
        # Keyed by query_norm -> [(doc_id, boost_factor), ...]
        self._rules = rules or {}
        self._max_boost = max_boost

    def get_boosts(
        self,
        query: str,
        exclude_doc_ids: set[str] | None = None,
    ) -> list[Boost]:
        """Returns multiplicative Boost objects for matching query.

        SAFETY INVARIANT: Merchandiser pinned products (elevate_ids) passed in
         are never manipulated by ART.
        """
        query_norm = (query or "").strip().lower()
        candidates = self._rules.get(query_norm, ())
        if not candidates:
            return []

        excluded = exclude_doc_ids or set()
        boosts: list[Boost] = []
        for doc_id, factor in candidates:
            if doc_id in excluded:
                continue
            capped_factor = max(1.0, min(factor, self._max_boost))
            boosts.append(Boost(field="doc_id", value=doc_id, factor=capped_factor))
        return boosts
