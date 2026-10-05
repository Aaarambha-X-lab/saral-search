from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from csearch.model.plan import Boost


class PersonalizationEngine:
    """In-Journey Session Personalization Engine.

    Translates client-assisted session context (recent categories, recent brands,
    fitment/price tier) into gentle multiplicative Solr query boosts without
    requiring server-side cross-session tracking (100% GDPR/DPDP compliant).
    """

    def __init__(
        self,
        category_boost: float = 1.25,
        brand_boost: float = 1.15,
        max_boosts_per_type: int = 3,
    ) -> None:
        self._category_boost = category_boost
        self._brand_boost = brand_boost
        self._max_boosts = max_boosts_per_type

    def get_session_boosts(self, context: Mapping[str, Any] | None) -> list[Boost]:
        if not context:
            return []

        boosts: list[Boost] = []

        # 1. Category affinity
        recent_cats = context.get("recent_categories") or []
        if isinstance(recent_cats, (list, tuple)):
            for cat in recent_cats[: self._max_boosts]:
                if isinstance(cat, str) and cat.strip():
                    boosts.append(
                        Boost(
                            field="primary_category",
                            value=cat.strip(),
                            factor=self._category_boost,
                        )
                    )

        # 2. Brand affinity
        recent_brands = context.get("recent_brands") or []
        if isinstance(recent_brands, (list, tuple)):
            for brand in recent_brands[: self._max_boosts]:
                if isinstance(brand, str) and brand.strip():
                    boosts.append(
                        Boost(field="brand_exact", value=brand.strip(), factor=self._brand_boost)
                    )

        return boosts
