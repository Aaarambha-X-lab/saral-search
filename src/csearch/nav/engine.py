from csearch.nav.model import PrecedenceRule, Refinement, RefinementValue


class NavigationEngine:
    """Turns raw facet counts into a refinement list a shopper can act on.

    Pure computation over counts -- no I/O, no engine, no store. That is what
    lets navigation policy be tested exhaustively without a running Solr, and
    why `nav/` needs no exemption in the layering guard.
    """

    def __init__(self, precedence: list[PrecedenceRule] | None = None) -> None:
        self._precedence = precedence or []

    def _is_gated(self, dimension: str, selected: list[str]) -> bool:
        """Gated when SOME rule reveals it and NO revealing trigger is selected."""
        triggers = [r.when_selected for r in self._precedence if r.reveal == dimension]
        return bool(triggers) and not any(t in selected for t in triggers)

    def refine(
        self,
        facets: dict[str, dict[str, int]],
        total: int,
        selected: list[str] | None = None,
    ) -> list[Refinement]:
        selected = selected or []
        out: list[Refinement] = []

        # Dimensions sorted by name, values by count then name. Both tie-breaks
        # exist so the refinement panel does not reshuffle between two identical
        # requests -- a moving target is worse than a merely bad order.
        for dimension in sorted(facets):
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
