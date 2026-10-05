from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass


def calculate_entropy(counts: Mapping[str, int]) -> float:
    """Computes Shannon Entropy H for a facet's positive count distribution.

    H = - sum(p_i * log2(p_i)) where p_i = c_i / total_counts.

    Higher entropy means a more balanced partition of documents (e.g. 50/50 split -> H=1.0).
    A heavily skewed distribution (e.g. 99/1 split -> H~0.08) or a single value has low entropy.
    """
    positive_counts = [c for c in counts.values() if c > 0]
    total = sum(positive_counts)
    if total <= 0 or len(positive_counts) <= 1:
        return 0.0

    entropy = 0.0
    for c in positive_counts:
        p = c / total
        if p > 0:
            entropy -= p * math.log2(p)
    return round(entropy, 4)


@dataclass(frozen=True)
class DimensionScore:
    dimension: str
    is_pinned: bool
    affinity_score: float
    entropy: float
    distinct_values: int
    total_count: int

    @property
    def sort_key(self) -> tuple[int, float, float, int, str]:
        # Sort priority:
        # 1. Pinned dimensions first (is_pinned -> -1 vs 0)
        # 2. Historical affinity score descending
        # 3. Shannon entropy descending (higher information gain)
        # 4. Number of distinct positive values descending
        # 5. Dimension name ascending for deterministic tie-breaking
        return (
            -1 if self.is_pinned else 0,
            -self.affinity_score,
            -self.entropy,
            -self.distinct_values,
            self.dimension,
        )


class DNEEngine:
    """Dynamic Navigation Experience (DNE) engine.

    Orders facets and facet values dynamically using:
    1. Explicit merchandiser pinning (highest priority)
    2. Empirical click-graph affinity (for head/torso queries with history)
    3. Information gain / Shannon entropy (for cold/tail queries)
    """

    def __init__(
        self,
        affinity_map: Mapping[str, Mapping[str, float]] | None = None,
        min_affinity_threshold: float = 0.05,
    ) -> None:
        # Keyed by query_norm -> {dimension: affinity_score}
        self._affinity_map: Mapping[str, Mapping[str, float]] = affinity_map or {}
        self._min_affinity = min_affinity_threshold

    def score_dimensions(
        self,
        facets: Mapping[str, Mapping[str, int]],
        query: str = "",
        pinned_dimensions: Sequence[str] | None = None,
    ) -> list[DimensionScore]:
        pinned_set = set(pinned_dimensions or ())
        query_norm = (query or "").strip().lower()
        dim_affinities = self._affinity_map.get(query_norm, {})

        scores: list[DimensionScore] = []
        for dim, counts in facets.items():
            positive_counts = {k: v for k, v in counts.items() if v > 0}
            entropy = calculate_entropy(positive_counts)
            affinity = dim_affinities.get(dim, 0.0)
            if affinity < self._min_affinity:
                affinity = 0.0

            scores.append(
                DimensionScore(
                    dimension=dim,
                    is_pinned=(dim in pinned_set),
                    affinity_score=affinity,
                    entropy=entropy,
                    distinct_values=len(positive_counts),
                    total_count=sum(positive_counts.values()),
                )
            )

        scores.sort(key=lambda s: s.sort_key)
        return scores

    def rank_dimensions(
        self,
        facets: Mapping[str, Mapping[str, int]],
        query: str = "",
        pinned_dimensions: Sequence[str] | None = None,
    ) -> list[str]:
        scored = self.score_dimensions(facets, query=query, pinned_dimensions=pinned_dimensions)
        return [s.dimension for s in scored]
