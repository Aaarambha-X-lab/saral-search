"""Autocomplete, over the SAME filtered retrieval path search uses.

Why not Solr's suggester component
-----------------------------------
It builds its own dictionary from a field, and that dictionary knows nothing
about tenants, entitlements or `exclude_from_search_b`. Every suggestion it
produced would be a hole through three boundaries the rest of the system checks.
That is not hypothetical: on 2026-08-16 the exclusion filter was found MISSING
from search itself, so a merchandiser's hidden product was being returned. A
second retrieval path is a second place for that to happen, and it would have
been found later and by a customer.

Products, not terms
-------------------
A shopper typing "bath" wants "Bathroom Ceiling Fan", not the token "bathroom".
Terms are the right shape for the speller and the wrong shape for a search box.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan

# One character matches most of a catalogue: a full scan for a suggestion nobody
# can use. Two is the smallest prefix that discriminates.
MIN_PREFIX = 2


@dataclass(frozen=True)
class Suggestion:
    text: str
    doc_id: str


class Suggester:
    def __init__(self, adapter, collection: str) -> None:
        self._adapter = adapter
        self._collection = collection

    def suggest(self, prefix: str, tenant_id: str,
                entitlement_tokens: list[str] | None = None,
                site_id: str | None = None,
                limit: int = 8) -> list[Suggestion]:
        prefix = " ".join(prefix.split())
        if len(prefix) < MIN_PREFIX:
            return []

        filters = [Filter(field="tenant_id", eq=tenant_id)]
        if site_id:
            filters.append(Filter(field="site_id", eq=site_id))
        if entitlement_tokens:
            # Applied DURING retrieval as a filter query, never to the results
            # afterwards -- the same rule search follows.
            filters.append(Filter(field="entitlement_tokens",
                                  any=list(entitlement_tokens)))

        plan = RetrievalPlan(
            strategies=[LexicalStrategy(
                fields={"title_en": 3.0, "brand_text": 1.0},
                # Trailing wildcard on the final token, so "zephyr bath" matches
                # "Zephyr Bathroom Fan" before the shopper finishes typing.
                query=f"{prefix}*",
            )],
            filters=filters,
            match_mode="all_partial",
            rows=limit,
            # include_excluded stays at its default of False. Stated here rather
            # than passed, because the default IS the security property.
        )
        result = self._adapter.query(plan, self._collection)
        out = []
        for hit in result.hits:
            title = self._title_of(hit)
            if title:
                out.append(Suggestion(text=title, doc_id=hit.doc_id))
        return out

    @staticmethod
    def _title_of(hit) -> str:
        """Titles arrive in display_min_s, which is the only stored field
        carrying one. A suggestion with no text is not a suggestion, so it is
        dropped rather than rendered blank."""
        raw = hit.fields.get("display_min_s")
        if not raw:
            return ""
        try:
            return json.loads(raw).get("title", "") or ""
        except (ValueError, TypeError):
            return ""
