from dataclasses import dataclass, field

from csearch.fragments.store import Fragment
from csearch.model.enums import Domain


@dataclass
class PrecedenceConfig:
    """Which source wins when several claim the same domain. Earlier = higher rank."""

    order: dict[Domain, list[str]] = field(default_factory=dict)

    def rank(self, domain: Domain, source_id: str) -> int:
        sources = self.order.get(domain, [])
        return sources.index(source_id) if source_id in sources else len(sources) + 1

    def winner(self, domain: Domain, frags: list[Fragment]) -> Fragment | None:
        """Highest-ranked source for this domain, or None if no fragment matches.

        Ties (e.g. two unconfigured sources) resolve to the first fragment in the
        input list. Callers must therefore supply a deterministically ordered list —
        FragmentStore.fragments_for_record() guarantees this via ORDER BY.
        """
        candidates = [f for f in frags if f.domain == domain]
        if not candidates:
            return None
        return min(candidates, key=lambda f: self.rank(domain, f.source_id))
