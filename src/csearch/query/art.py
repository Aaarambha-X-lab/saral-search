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


def train_art_boost_map(
    aggregates: Sequence[Mapping[str, object]],
    *,
    min_impressions: int = 5,
    prior_alpha: float = 5.0,
    prior_beta: float = 100.0,
    max_boost: float = 3.0,
    top_k_per_query: int = 10,
) -> dict[str, list[tuple[str, float]]]:
    """Convert anonymous (query_norm, doc_id, clicks, impressions) rows into ART boosts.

    Baseline prior CTR is `prior_alpha / prior_beta` (default 5%). Any candidate
    whose smoothed Bayesian CTR exceeds the prior by >=10% receives a capped
    multiplicative boost proportional to `smoothed_ctr / baseline_ctr`.
    """
    baseline_ctr = prior_alpha / prior_beta
    grouped: dict[str, list[tuple[str, float]]] = {}
    for row in aggregates:
        q_norm = str(row.get("query_norm") or "").strip().lower()
        doc_id = str(row.get("doc_id") or "").strip()
        impressions = int(row.get("impressions") or 0)
        clicks = int(row.get("clicks") or 0)
        if not q_norm or not doc_id or impressions < min_impressions or clicks <= 0:
            continue
        smoothed = compute_bayesian_ctr(
            clicks=clicks,
            impressions=impressions,
            prior_alpha=prior_alpha,
            prior_beta=prior_beta,
        )
        lift = smoothed / baseline_ctr
        if lift < 1.10:
            continue
        factor = round(min(max_boost, max(1.05, lift)), 3)
        grouped.setdefault(q_norm, []).append((doc_id, factor))

    for q_norm, items in grouped.items():
        items.sort(key=lambda pair: (-pair[1], pair[0]))
        grouped[q_norm] = items[:top_k_per_query]
    return grouped
