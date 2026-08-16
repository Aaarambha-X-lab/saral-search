"""Lane A step 7: product_type classification.

The FIRST genuine ML addition, and deliberately the only new one. The indexing
synthesis names three places ML belongs: offline attribute extraction, this, and
the embeddings already running. Everything else is rules, lookups or statistics.

Why zero-shot cosine and not a trained classifier
-------------------------------------------------
There is no training data. A classifier trained on synthetic labels is a model
of nothing -- the same reason learning-to-rank is deferred and the facet
recommender is statistical. What there IS: the e5 model is already loaded for
embeddings, so scoring a title against a handful of business-type descriptors
costs one extra encode per descriptor, cached, and no new dependency.

And the scores are showable. A merchandiser asking "why is this a fan?" gets a
number per candidate, which is the same ground the resolution inspector took.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Descriptors, not labels. e5 embeds sentences, so "a ceiling fan, a table fan"
# lands closer to a fan title than the bare token "fan" does.
DEFAULT_DESCRIPTORS: dict[str, str] = {
    "apparel": "clothing, shirts, dresses, trousers, jackets and footwear",
    "electronics": "consumer electronics, phones, laptops, televisions, audio",
    "home_furniture": "furniture, sofas, tables, chairs, rugs and home decor",
    "grocery": "food, drink, snacks, fresh produce and household groceries",
    "health_beauty": "cosmetics, skincare, haircare, supplements and hygiene",
    "industrial_mro": "industrial parts, fasteners, tools and workshop supplies",
    "media_books": "books, films, music, games and printed media",
    "appliances": "home appliances, fans, heaters, vacuums, kitchen machines",
}


@dataclass(frozen=True)
class Classification:
    product_type: str | None
    score: float
    runner_up: str | None
    margin: float

    @property
    def confident(self) -> bool:
        return self.product_type is not None


class ZeroShotClassifier:
    """Cosine against business-type descriptors, using the embedder already
    loaded for `text_vector`.

    Two thresholds, both refusing rather than guessing:

      min_score   an absolute floor. Everything is "closest to" something, so
                  without a floor a garden hose gets classified as apparel with
                  a straight face.
      min_margin  the gap to the runner-up. A title scoring 0.71 apparel and
                  0.70 electronics has not been classified, it has been
                  coin-flipped, and a wrong product_type silently changes which
                  attribute policy applies to the whole product.
    """

    def __init__(self, embedder, descriptors: dict[str, str] | None = None,
                 min_score: float = 0.78, min_margin: float = 0.02) -> None:
        self._embedder = embedder
        self._descriptors = descriptors or DEFAULT_DESCRIPTORS
        self._min_score = min_score
        self._min_margin = min_margin
        self._cache: dict[str, list[float]] = {}

    def classify(self, text: str) -> Classification:
        if not text or not text.strip():
            return Classification(None, 0.0, None, 0.0)

        query = self._embedder.embed_query(text)
        scored = sorted(
            ((name, _cosine(query, self._descriptor_vector(name, blurb)))
             for name, blurb in self._descriptors.items()),
            key=lambda pair: pair[1], reverse=True,
        )
        (best, best_score), (second, second_score) = scored[0], scored[1]
        margin = best_score - second_score

        if best_score < self._min_score or margin < self._min_margin:
            # Refused, but the numbers are still returned: "not confident, and
            # here is how close it was" is actionable; a bare None is not.
            return Classification(None, best_score, best, margin)
        return Classification(best, best_score, second, margin)

    def _descriptor_vector(self, name: str, blurb: str) -> list[float]:
        if name not in self._cache:
            self._cache[name] = self._embedder.embed_query(blurb)
        return self._cache[name]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0
