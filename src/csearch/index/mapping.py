import json
from typing import Any

from csearch.model.document import CPD

_LOCALE_SUFFIX = {"en-US": "en", "en": "en", "es-US": "es", "es": "es"}


def _attr_field(key: str, value: Any) -> str:
    if isinstance(value, bool):
        return f"attr_b_{key}"
    if isinstance(value, int):
        return f"attr_i_{key}"
    if isinstance(value, float):
        return f"attr_f_{key}"
    return f"attr_s_{key}"


def cpd_to_solr_doc(doc: CPD) -> dict[str, Any]:
    """Strategy D: only fields used to filter, facet, sort or match are indexed.

    Display-only content (long_desc, marketing copy, per-currency display prices)
    is deliberately excluded and hydrated at read time.
    """
    out: dict[str, Any] = {
        "id": doc.doc_id,
        "tenant_id": doc.scope.tenant_id,
        "site_id": doc.scope.site_id,
        "catalog_id": doc.scope.catalog_id,
        "channel": doc.scope.channel,
        "market": doc.scope.market,
        "record_type": doc.identity.record_type.value,
        "product_id": doc.identity.product_id,
        "sku": doc.identity.sku,
        "entitlement_tokens": doc.eligibility.entitlement_tokens,
        "availability_s": doc.availability.status.value,
        "inv_total_i": doc.availability.inventory_total,
        "views_30d_i": doc.signals.views_30d,
        "content_hash": doc.meta.content_hash,
    }
    if doc.identity.variant_id:
        out["variant_id"] = doc.identity.variant_id
    if doc.identity.rollup_key:
        out["rollup_key"] = doc.identity.rollup_key
    if doc.identity.gtin:
        out["gtin"] = doc.identity.gtin

    for locale, title in doc.content.title.items():
        suffix = _LOCALE_SUFFIX.get(locale)
        if suffix:
            out[f"title_{suffix}"] = title

    if doc.content.brand:
        out["brand_exact"] = doc.content.brand
        out["brand_text"] = doc.content.brand

    if doc.taxonomy.category_paths:
        out["category_paths"] = doc.taxonomy.category_paths
    if doc.taxonomy.primary_category:
        out["primary_category"] = doc.taxonomy.primary_category
    for cat_id, position in doc.taxonomy.position_in_category.items():
        out[f"pos_i_{cat_id}"] = position

    for attr in doc.attributes:
        out[_attr_field(attr.key, attr.value)] = attr.value

    for price in doc.prices:
        out[f"price_grp_f_{price.price_group}"] = price.sale_price or price.list_price

    if doc.signals.rating_bayesian is not None:
        out["rating_bayes_f"] = doc.signals.rating_bayesian

    # Merchandising is written UNCONDITIONALLY, unlike rating above. A missing
    # exclude_from_search_b would make fq=-exclude_from_search_b:true treat
    # old and new documents differently, so the default must be on every doc.
    out["badges"] = list(doc.merchandising.badges)
    out["manual_boost_f"] = doc.merchandising.manual_boost
    out["exclude_from_search_b"] = doc.merchandising.exclude_from_search

    if doc.derived.text_vector:
        out["text_vector"] = doc.derived.text_vector
    if doc.derived.image_vector:
        out["image_vector"] = doc.derived.image_vector

    hero = next((i.url for i in doc.images if i.role == "hero"), None)
    base_price = doc.prices[0].list_price if doc.prices else None
    out["display_min_s"] = json.dumps(
        {
            "title": next(iter(doc.content.title.values()), None),
            "image": hero,
            "price": base_price,
        }
    )
    return out
