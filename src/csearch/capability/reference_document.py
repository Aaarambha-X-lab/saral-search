"""One canonical document with every field populated.

Moved out of `tools/gen_capability_manifest.py` on 2026-08-16 so the manifest and
the machine-readable capability contract are generated from the SAME input. Two
fixtures would be two descriptions of the system, which is the drift this whole
area exists to prevent.

🔴 EVERY leaf must carry a value, and every value must be unique.

  Unset leaves are SKIPPED, not reported. Five were unset until 2026-08-15, and
  two of them -- scope.effective_from and effective_to -- are declared in the
  Solr schema and populated by nothing, so product-level scheduling looked
  supported at every layer and did nothing at any of them.

  Duplicate values make fields undetectable. Survival is judged by matching
  values, and the earlier fixture reused them: "US" was both site_id and
  country_of_origin, 5 was both inventory_total and a per-location quantity, 10
  was both the size attribute and rating_count, "Red" was both the colour
  attribute and the image swatch. Five real gaps were invisible for that reason
  alone.

Three values are deliberately NOT sentinels:
  role="hero"    -- cpd_to_solr_doc looks for exactly that string
  locale="en-US" -- must parse as a locale, and collides with nothing
  the attribute keys -- they become the field NAMES (attr_s_colour)
"""

from __future__ import annotations

from datetime import UTC, datetime

from csearch.model.document import (
    CPD,
    Attribute,
    AvailabilityBlock,
    Content,
    Derived,
    Eligibility,
    Identity,
    Image,
    Merchandising,
    Meta,
    Price,
    Relationships,
    Scope,
    Signals,
    Taxonomy,
)
from csearch.model.enums import Availability, RecordType


def reference_cpd() -> CPD:
    """A product carrying every field the model has, each with a unique value."""
    return CPD(
        identity=Identity(
            record_type=RecordType.VARIANT, product_id="idprod",
            variant_id="idvar", sku="idsku", rollup_key="idroll",
            gtin="idgtin", upc="idupc", mpn="idmpn", legacy_id="idlegacy",
        ),
        scope=Scope(
            tenant_id="scptenant", site_id="scpsite", catalog_id="scpcat",
            locale="en-US", channel="scpchan", market="scpmkt",
            effective_from=datetime(2001, 1, 1, tzinfo=UTC),
            effective_to=datetime(2002, 2, 2, tzinfo=UTC),
        ),
        content=Content(
            title={"en-US": "cntitle"}, short_desc={"en-US": "cnshort"},
            long_desc={"en-US": "cnlong"}, brand="cnbrand",
            manufacturer="cnmaker", features=["cnfeat"],
        ),
        attributes=[
            Attribute(key="colour", value="atcolour", is_variant_axis=True),
            Attribute(key="size", value=4242, is_variant_axis=True),
            Attribute(key="weight", value=42.42),
            Attribute(key="boxed", value=True),
        ],
        taxonomy=Taxonomy(primary_category="txprim", category_paths=["txpath"],
                          position_in_category={"txcat": 3737}),
        prices=[Price(price_group="default", currency="prcurr",
                      list_price=11.11, sale_price=22.22),
                Price(price_group="trade", currency="prcurr2",
                      list_price=33.33)],
        availability=AvailabilityBlock(status=Availability.IN_STOCK,
                                       inventory_total=4444,
                                       inventory_by_location={"avloc": 5555},
                                       lead_time_days=6666),
        eligibility=Eligibility(entitlement_tokens=["eltok"],
                                channel_visibility=["elchan"],
                                embargo_until=datetime(2003, 3, 3, tzinfo=UTC),
                                state_restrictions=["elstate"],
                                country_of_origin="elcountry"),
        images=[Image(url="imurl", role="hero", variant_axis_value="imaxis",
                      alt_text="imalt")],
        merchandising=Merchandising(badges=["mdbadge"], manual_boost=1.23,
                                    pinned_for_queries=["mdpin"],
                                    buried_for_queries=["mdbury"]),
        signals=Signals(views_30d=7777, purchases_30d=8888, rating_avg=4.51,
                        rating_bayesian=4.42, rating_count=9999),
        relationships=Relationships(parent_id="rlparent", children=["rlchild"],
                                    bundle_components=["rlbundle"],
                                    accessories=["rlacc"],
                                    substitutes=["rlsub"], replaced_by="rlrepl",
                                    variant_rank=1212,
                                    parent_rep_score=0.8787),
        derived=Derived(text_vector=[0.1] * 384, image_vector=[0.1] * 384,
                        auto_tags=["dvtag"], completeness_score=0.91),
        meta=Meta(content_hash="mtchash", media_hash="mtmhash",
                  enrichment={"mtenrichk": "mtenrichv"},
                  provenance={"mtprovk": "mtprovv"}),
    )
