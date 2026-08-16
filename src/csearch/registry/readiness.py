"""Agent readiness: WHICH attribute blocks a citation, not how complete a
product is.

`completeness_score` already exists as merchandiser triage and answers the wrong
question. "0.62" tells a merchandiser nothing they can act on. "This SKU cannot
be recommended for 'waterproof size 10' because `waterproof` and `size` are
absent" is a work item.

The market's practical advice to retailers in 2026 is that agents cannot
recommend products they cannot understand -- prioritise catalogue completeness
and machine-readable data over content marketing. This is that, per product,
with names.

Two deliberate narrowings
-------------------------
**Only what the REGISTRY requires.** A books tenant is not penalised for missing
`waterproof`. Applicability comes from the registry, which is why this could not
exist before it did.

**Only what an agent USES.** An agent filters and facets; it does not read a
display-only attribute. Counting those produces busywork, and busywork trains
merchandisers to ignore the score -- which costs more than never showing it.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from csearch.model.document import CPD
from csearch.registry.model import AttributePolicy


@dataclass(frozen=True)
class ReadinessReport:
    doc_id: str
    missing: list[str] = field(default_factory=list)
    present: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not self.missing

    @property
    def score(self) -> float:
        """Kept, because a list of gaps needs an ordering. NEVER shown without
        the names: a number alone is the report we already had."""
        total = len(self.missing) + len(self.present)
        return round(len(self.present) / total, 3) if total else 1.0


def readiness_for(doc: CPD, policy: AttributePolicy) -> ReadinessReport:
    """Which governed, agent-usable attributes this product is missing."""
    have = {a.key for a in doc.attributes}
    required = [
        d.key for d in policy.definitions.values()
        # An agent filters and facets. A displayable-only attribute being absent
        # does not block a citation.
        if (d.filterable or d.facetable) and d.projection != "excluded"
    ]
    return ReadinessReport(
        doc_id=doc.doc_id,
        missing=sorted(k for k in required if k not in have),
        present=sorted(k for k in required if k in have),
    )


@dataclass(frozen=True)
class GapSummary:
    """One attribute, and how much of the catalogue it is missing from."""

    key: str
    missing_from: int
    share: float


def catalogue_gaps(reports: list[ReadinessReport]) -> list[GapSummary]:
    """The gaps ranked by how many products they block.

    ⚠️ Ranked by BREADTH, not by traffic. Ranking by traffic is the better
    question -- fixing the top seller beats fixing an obscure product -- and it
    needs per-product behavioural data this deployment does not collect. Saying
    "ranked by traffic" while ranking by count would be the more useful claim
    and the false one, so this ranks by what it can actually see and says so.

    Breadth is still the right first cut at catalogue scale: one attribute
    missing from 4,000 products is one registry-driven import, and 4,000
    attributes each missing from one product is a year of manual work.
    """
    counts = Counter(k for r in reports for k in r.missing)
    total = len(reports) or 1
    return [
        GapSummary(key=key, missing_from=n, share=round(n / total, 4))
        for key, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
