import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from csearch.model.document import CPD, Price
from csearch.registry.model import AttributePolicy

_LOCALE_SUFFIX = {"en-US": "en", "en": "en", "es-US": "es", "es": "es"}

_TERM = re.compile(r"[a-z0-9]+")


def _term_count(doc: CPD) -> int:
    """Searchable term count, for the Endeca Nterms ranking module.

    Counts the FIRST title locale plus the brand. Summing every locale would
    make a translated product outrank a monolingual one for no editorial
    reason, which is the opposite of what Nterms is for.

    Deliberately approximate: this is a document-side proxy computed at index
    time, not the per-query matched-term count Endeca computed. Solr cannot
    sort on a query-dependent count without a custom value source, and an
    approximate module that is honest about being approximate beats one that
    silently sorts every document to zero -- which is what this field did
    before, having been indexed and mapped but never populated.
    """
    title = next(iter(doc.content.title.values()), "")
    text = f"{title} {doc.content.brand or ''}".lower()
    return len(_TERM.findall(text))


def _solr_date(value: datetime) -> str:
    """Solr's date literal: UTC, second precision, a literal Z.

    `.isoformat()` alone emits `+00:00`, which Solr rejects.
    """
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# The group a shopper with no contract is quoted. Everything else -- trade,
# wholesale, a named account -- is privileged pricing that must never be the
# public default.
PUBLIC_PRICE_GROUP = "default"


def _effective(price: Price) -> float:
    """What the product actually costs. The ONE definition; filters and display
    both read it, because they disagreeing is what this function exists to
    stop."""
    return price.sale_price or price.list_price


def _display_price(prices: list[Price]) -> dict[str, Any]:
    """The price a shopper is SHOWN, which must be the price that filtered them
    onto the page.

    Until 2026-08-16 this was `prices[0].list_price`, which was wrong twice:

    * `list_price` ignored the sale, so a product filtered into a 20-120 band at
      its sale price of 50 and then rendered "100".
    * `prices[0]` is whichever group the FEED happened to serialise first, so a
      catalogue carrying trade terms showed the trade price to the public --
      a contract-pricing leak decided by JSON ordering.

    Both were user-visible through `query/stages/present.py` and agent-visible
    through `capability/tools.py`, and no test asserted a display price at all.

    The fallback is the alphabetically-first group rather than the first in the
    list, so a catalogue with no `default` group is at least DETERMINISTIC. It
    is still a guess, and a tenant whose public group is named something else
    should say so -- the alternative, emitting no price, breaks every storefront.
    """
    if not prices:
        return {"price": None}
    chosen = next(
        (p for p in prices if p.price_group == PUBLIC_PRICE_GROUP),
        min(prices, key=lambda p: p.price_group),
    )
    out: dict[str, Any] = {"price": _effective(chosen)}
    # Only when it differs, so a storefront can treat its presence as "show a
    # strikethrough" without comparing numbers itself.
    if chosen.sale_price is not None and chosen.sale_price != chosen.list_price:
        out["list_price"] = chosen.list_price
    if chosen.currency:
        out["currency"] = chosen.currency
    return out


def _attr_prefix(value: Any) -> str:
    """The dynamic-field prefix a value implies.

    ⚠️ bool BEFORE int: `isinstance(True, int)` is True in Python, so reversing
    these two files every boolean under attr_i_ and nothing complains.
    """
    if isinstance(value, bool):
        return "attr_b_"
    if isinstance(value, int):
        return "attr_i_"
    if isinstance(value, float):
        return "attr_f_"
    return "attr_s_"


def _attr_field(key: str, value: Any, known: Mapping[str, str] | None = None) -> str:
    """The Solr field for one attribute value.

    🔴 `known` is the per-tenant FIRST-SEEN type for each attribute key. Without it
    this function types by the value of THIS document alone, so `size = 10` and
    `size = "10.5"` land in attr_i_size and attr_s_size -- one attribute split
    across two fields, with the facet showing half the catalogue, a range filter
    matching half the documents, and no error anywhere.
    """
    prefix = (known or {}).get(key) or _attr_prefix(value)
    return f"{prefix}{key}"


@dataclass(frozen=True)
class TypeConflict:
    """One attribute whose observed type disagreed with its first-seen type."""

    key: str
    kept: str
    saw: str


def resolve_attribute_types(
    attribute_maps: Iterable[Mapping[str, Any]],
    known: Mapping[str, str],
) -> tuple[dict[str, str], list[TypeConflict]]:
    """First-seen type wins, and every disagreement is reported ONCE per key.

    Pure: no I/O, no database. The LEDGER lives in registry/ and is passed in, the
    same arrangement as `policy` -- index/ is forbidden from speaking SQL, and a
    mapper that read a table could not be reasoned about per document.

    Reported once per key rather than once per document because a 400k push with one
    bad attribute would otherwise produce 400k rows, which is a second outage rather
    than a report.
    """
    resolved = dict(known)
    conflicts: dict[str, TypeConflict] = {}
    for attributes in attribute_maps:
        for key, value in attributes.items():
            saw = _attr_prefix(value)
            first = resolved.get(key)
            if first is None:
                resolved[key] = saw
            elif first != saw and key not in conflicts:
                conflicts[key] = TypeConflict(key=key, kept=first, saw=saw)
    return resolved, list(conflicts.values())


def cpd_to_solr_doc(
    doc: CPD,
    policy: AttributePolicy | None = None,
    known_types: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Strategy D: only fields used to filter, facet, sort or match are indexed.

    Display-only content (marketing copy, per-currency display prices) is
    deliberately excluded and hydrated at read time.

    `policy` is Lane A step 8 resolved for THIS product: the registry's answer to
    which attributes apply and how. Passing None keeps the pre-registry
    behaviour -- every attribute projected, typed by its Python value -- which is
    what the feed does until a tenant has a registry. That fallback is
    deliberate and NOT a silent default: `attributes_projected_by` records which
    path ran, so "the registry is not wired up" can never look like "the
    registry says project everything".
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
    if doc.availability.inventory_by_location:
        for loc, qty in doc.availability.inventory_by_location.items():
            out[f"inv_loc_i_{loc}"] = qty
        in_stock = [loc for loc, qty in doc.availability.inventory_by_location.items() if qty > 0]
        if in_stock:
            out["locations_in_stock"] = in_stock
    if doc.availability.lead_time_days is not None:
        out["lead_time_days_i"] = doc.availability.lead_time_days

    if doc.eligibility.country_of_origin:
        out["country_of_origin_s"] = doc.eligibility.country_of_origin
    if doc.eligibility.state_restrictions:
        out["state_restrictions"] = doc.eligibility.state_restrictions
    if doc.eligibility.channel_visibility:
        out["channel_visibility"] = doc.eligibility.channel_visibility
    # These two were DECLARED in the schema and populated by nothing, so
    # product-level effectivity looked supported at the model, the mapper and
    # the schema while doing nothing at any of them.
    # 🔴 Serialised, not handed over raw. A datetime is not JSON-serialisable,
    # so emitting the object breaks the upsert for ANY product that actually
    # uses scheduling -- and it went unnoticed because no ESCI product and no
    # test set the field, so the path was never exercised. Solr wants
    # 1970-01-01T00:00:00Z: UTC, seconds, literal Z.
    if doc.scope.effective_from:
        out["effective_from"] = _solr_date(doc.scope.effective_from)
    if doc.scope.effective_to:
        out["effective_to"] = _solr_date(doc.scope.effective_to)

    if doc.identity.variant_id:
        out["variant_id"] = doc.identity.variant_id
    if doc.identity.rollup_key:
        out["rollup_key"] = doc.identity.rollup_key
    # 🔴 Every identifier a customer can FEED must reach the index. Until
    # 2026-08-26 the mapper wrote product_id, sku and gtin and dropped mpn, upc
    # and legacy_id -- the feed accepted them, Postgres stored them, and they
    # were unsearchable with nothing anywhere reporting it. Two of them are also
    # copyField sources for `identifiers`, so identifier search had dead inputs.
    #
    # legacy_id matters most of the three: this product is an ENDECA MIGRATION
    # instrument, and a retailer moving across has years of old identifiers in
    # emails, invoices and call-centre scripts. "Search the old id" is exactly
    # the continuity that makes the migration survivable.
    #
    # tests/index/test_fed_but_not_indexed.py fails the build if a future
    # Identity field is added and not projected.
    for field in ("gtin", "upc", "mpn", "legacy_id"):
        value = getattr(doc.identity, field)
        if value:
            out[field] = value

    for locale, title in doc.content.title.items():
        suffix = _LOCALE_SUFFIX.get(locale)
        if suffix:
            out[f"title_{suffix}"] = title

    # Descriptions. MEASURED 2026-08-16: title-only scored 0.1801 nDCG@10 on
    # 5,482 human judgements; adding this field took it to 0.2178. The reranker,
    # which the repo already judged worth wiring, earns +0.035 for 150ms.
    # short_desc and long_desc are joined: both are description prose, and ESCI
    # supplies only the first, so a corpus with real long copy gains more.
    for locale in doc.content.short_desc.keys() | doc.content.long_desc.keys():
        if locale.split("-")[0] != "en":
            continue
        # multiValued rather than one joined string: positionIncrementGap then
        # stops a phrase matching across the seam between two descriptions, and
        # each piece stays individually traceable in the capability manifest.
        parts = [doc.content.short_desc.get(locale), doc.content.long_desc.get(locale)]
        texts = [p for p in parts if p]
        if texts:
            out["desc_en"] = texts

    if doc.content.brand:
        out["brand_exact"] = doc.content.brand
        out["brand_text"] = doc.content.brand

    if doc.content.manufacturer:
        out["manufacturer_exact"] = doc.content.manufacturer
        out["manufacturer_text"] = doc.content.manufacturer

    if doc.taxonomy.category_paths:
        out["category_paths"] = doc.taxonomy.category_paths
    if doc.taxonomy.primary_category:
        out["primary_category"] = doc.taxonomy.primary_category
    for cat_id, position in doc.taxonomy.position_in_category.items():
        out[f"pos_i_{cat_id}"] = position

    # Lane A step 11: policy-driven mapping. Before this, `Attribute.facetable`,
    # `.searchable` and `.is_variant_axis` were authored by a merchandiser and
    # read by NOTHING -- marking an attribute non-facetable changed nothing
    # anywhere, and the capability manifest wrongly reported all three as
    # reaching the index.
    for attr in doc.attributes:
        definition = policy.for_key(attr.key) if policy else None
        if policy is not None:
            if definition is None:
                continue  # not in the registry for this product type: not projected
            if definition.projection == "excluded":
                # 🔴 The scale rule, enforced. An attribute whose per-value
                # projection would explode the field count opts out here rather
                # than in a code review nobody runs.
                continue
            out[definition.solr_field] = attr.value
        else:
            out[_attr_field(attr.key, attr.value, known_types)] = attr.value
    out["attributes_projected_by"] = "registry" if policy is not None else "value_type"

    for price in doc.prices:
        effective = _effective(price)
        # The fast-lane half: in-place updatable, therefore NOT indexed.
        out[f"price_grp_f_{price.price_group}"] = effective
        # The derived half: indexed, so a range filter is an index lookup rather
        # than a linear docValues scan. Lags the fast lane by one Lane A cycle,
        # so DISPLAY must read price_grp_f_* and FILTERS must read this.
        out[f"price_flt_f_{price.price_group}"] = effective

    # Currency belongs to the price group, so a document with groups in
    # different currencies carries both. Without it a multi-currency catalogue
    # cannot be filtered at all.
    currencies = sorted({p.currency for p in doc.prices if p.currency})
    if currencies:
        out["currency"] = currencies

    # No default: an absent rank must sort as unranked, not as first.
    if doc.relationships.variant_rank is not None:
        out["variant_rank_i"] = doc.relationships.variant_rank
    if doc.relationships.parent_rep_score is not None:
        out["parent_rep_score_f"] = doc.relationships.parent_rep_score
    if doc.relationships.parent_id:
        out["parent_id"] = doc.relationships.parent_id
    if doc.relationships.replaced_by:
        out["replaced_by"] = doc.relationships.replaced_by
    if doc.relationships.children:
        out["children"] = doc.relationships.children
    if doc.relationships.bundle_components:
        out["bundle_components"] = doc.relationships.bundle_components
    if doc.relationships.accessories:
        out["accessories"] = doc.relationships.accessories
    if doc.relationships.substitutes:
        out["substitutes"] = doc.relationships.substitutes

    if doc.signals.rating_bayesian is not None:
        out["rating_bayes_f"] = doc.signals.rating_bayesian

    # Endeca's Nterms ranking module. Written unconditionally for the same
    # reason as the merchandising fields below: a document missing the field
    # sorts into an undefined position rather than last.
    out["nterms_i"] = _term_count(doc)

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
    out["display_min_s"] = json.dumps(
        {
            "title": next(iter(doc.content.title.values()), None),
            "image": hero,
            **_display_price(doc.prices),
        }
    )
    return out
