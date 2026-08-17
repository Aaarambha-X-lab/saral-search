"""Lane A step 9: derivation.

Values computed from a document rather than supplied by a source. Kept apart
from normalisation because they answer a different question: normalisation makes
two spellings of the same value identical, derivation produces a value no source
sent.

All deterministic. A derived key that changed between two runs over unchanged
input would move products between rollup groups on every reindex.
"""

from __future__ import annotations

import hashlib

from csearch.enrich.normalise import normalise_key, normalise_value
from csearch.model.document import CPD

# How many ratings a product needs before its own average is trusted outright.
# 50 is the conventional starting point; it is a business dial, not a constant of
# nature, and a catalogue of high-volume electronics would set it higher.
BAYES_PRIOR_COUNT = 50


def bayesian_rating(rating_avg: float | None, rating_count: int,
                    catalogue_mean: float,
                    prior_count: int = BAYES_PRIOR_COUNT) -> float | None:
    """Shrink a product's rating towards the catalogue mean by how little
    evidence supports it.

    A raw average cannot be sorted on. One 5-star review beats four hundred
    4.8-star reviews, so `sort by rating` puts the least-known product in the
    catalogue first -- and that is the one position where being wrong is most
    expensive. Every large retailer shrinks instead:

        (v/(v+m)) * R  +  (m/(v+m)) * C

    v = this product's rating count, R = its average, m = prior_count,
    C = the catalogue mean. With no ratings the answer is exactly C, so an
    unrated product sorts mid-catalogue rather than first or last -- both of
    which are lies.

    🔴 `rating_bayesian` has been on the model, in the mapping and named by the
    Endeca `static` sort module since the beginning, and nothing ever computed
    it: the assembler falls back to `rating_avg`, so "sort by rating" has always
    been a raw average wearing a Bayesian name.
    """
    if rating_avg is None:
        return None
    v = max(0, rating_count)
    if v == 0:
        return catalogue_mean
    return (v / (v + prior_count)) * rating_avg + (
        prior_count / (v + prior_count)
    ) * catalogue_mean


def rollup_key(doc: CPD, variant_axes: list[str] | None = None) -> str:
    """Which products collapse to one row on a results page.

    Uses the product_id plus every NON-axis attribute: two variants differing
    only along a variant axis are the same rollup, and two products differing in
    anything else are not. Falls back to product_id when no axes are configured,
    which is the correct answer for a catalogue with no variants at all.
    """
    if doc.identity.rollup_key:
        return doc.identity.rollup_key  # a source claimed it; sources win
    if not variant_axes:
        return doc.identity.product_id
    axes = {normalise_key(a) for a in variant_axes}
    rest = sorted(
        f"{normalise_key(a.key)}={normalise_value(a.value)}"
        for a in doc.attributes
        if normalise_key(a.key) not in axes
    )
    return _digest(doc.identity.product_id, *rest)


def dedup_key(doc: CPD) -> str:
    """Near-duplicate detection across SOURCES, not across variants.

    Brand plus normalised title plus the strongest identifier available. GTIN
    first because it is globally unique; MPN with brand next; SKU last, since a
    SKU is only unique within one supplier and two suppliers listing the same
    product is exactly the case this exists to catch.
    """
    identifier = doc.identity.gtin or (
        f"{doc.content.brand}:{doc.identity.mpn}" if doc.identity.mpn else None
    ) or doc.identity.sku
    title = next(iter(doc.content.title.values()), "")
    return _digest(str(doc.content.brand or ""), str(normalise_value(title)),
                   str(identifier))


def completeness_score(doc: CPD) -> float:
    """How much of a product is actually filled in, 0.0 to 1.0.

    A merchandiser's triage list, not a ranking signal. Ranking on completeness
    would boost verbose suppliers over good products, and nobody would be able
    to tell that was happening from the results.
    """
    checks = (
        bool(doc.content.title),
        bool(doc.content.short_desc or doc.content.long_desc),
        bool(doc.content.brand),
        bool(doc.taxonomy.primary_category),
        bool(doc.attributes),
        bool(doc.images),
        bool(doc.prices),
        doc.identity.gtin is not None or doc.identity.mpn is not None,
    )
    return round(sum(checks) / len(checks), 3)


def _digest(*parts: str) -> str:
    """Truncated to 16 hex characters: 64 bits, which is ample for grouping a
    catalogue and short enough to read in a support ticket."""
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]
