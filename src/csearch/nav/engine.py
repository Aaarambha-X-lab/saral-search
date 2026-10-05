from __future__ import annotations

from csearch.nav.dne import DNEEngine
from csearch.nav.model import PrecedenceRule, Refinement, RefinementValue


class NavigationEngine:
    """Turns raw facet counts into a refinement list a shopper can act on.

    Pure computation over counts -- no I/O, no engine, no store. That is what
    lets navigation policy be tested exhaustively without a running Solr, and
    why  needs no exemption in the layering guard.
    """

    def __init__(
        self,
        precedence: list[PrecedenceRule] | None = None,
        dne: DNEEngine | None = None,
    ) -> None:
        self._precedence = precedence or []
        self._dne = dne or DNEEngine()

    def _is_gated(self, dimension: str, selected: list[str]) -> bool:
        """Gated when SOME rule reveals it and NO revealing trigger is selected."""
        triggers = [r.when_selected for r in self._precedence if r.reveal == dimension]
        return bool(triggers) and not any(t in selected for t in triggers)

    def refine(
        self,
        facets: dict[str, dict[str, int]],
        total: int,
        selected: list[str] | None = None,
        query: str = "",
        pinned_dimensions: list[str] | None = None,
    ) -> list[Refinement]:
        selected = selected or []
        out: list[Refinement] = []

        # Dimension ordering via DNE:
        # 1. Merchandiser pinned dimensions
        # 2. Historical query click-graph affinity
        # 3. Information gain / Shannon entropy
        # 4. Deterministic alphabetical tie-breaker
        ordered_dimensions = self._dne.rank_dimensions(
            facets, query=query, pinned_dimensions=pinned_dimensions
        )

        for dimension in ordered_dimensions:
            if self._is_gated(dimension, selected):
                continue

            counts = facets[dimension]
            values = [
                RefinementValue(value=v, count=c)
                for v, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
                # A refinement leading to zero results is a dead end, not a choice.
                if c > 0
            ]

            # Implicit selection: this dimension cannot narrow anything, either
            # because a single value covers every document or because only one
            # value survives at all. Offering it is a click that provably does
            # nothing, which is worse than showing no refinement.
            implicit = bool(values) and (
                len(values) == 1 or any(v.count == total for v in values)
            )
            out.append(
                Refinement(
                    dimension=dimension, values=values, implicitly_selected=implicit
                )
            )
        return out
