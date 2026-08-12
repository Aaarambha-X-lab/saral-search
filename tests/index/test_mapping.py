import json

from csearch.index.mapping import cpd_to_solr_doc
from csearch.model.document import (
    CPD,
    Attribute,
    AvailabilityBlock,
    Content,
    Identity,
    Image,
    Price,
    Scope,
    Taxonomy,
)
from csearch.model.enums import Availability, RecordType


def _doc() -> CPD:
    return CPD(
        identity=Identity(
            record_type=RecordType.VARIANT, product_id="p1", variant_id="v1",
            sku="S1", rollup_key="p1", gtin="0001",
        ),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": "Running Shoe", "es-US": "Zapato"}, brand="Nike"),
        attributes=[
            Attribute(key="color", value="red", is_variant_axis=True),
            Attribute(key="weight_g", value=320),
        ],
        taxonomy=Taxonomy(category_paths=["0/Apparel", "1/Apparel/Shoes"]),
        prices=[Price(price_group="default", currency="USD", list_price=100.0)],
        availability=AvailabilityBlock(status=Availability.IN_STOCK, inventory_total=7),
        images=[Image(url="https://x/1.jpg", role="hero")],
    )


def test_doc_id_uses_composite_route_key():
    assert cpd_to_solr_doc(_doc())["id"] == "acme!US!v1"


def test_locale_fields_are_separate():
    d = cpd_to_solr_doc(_doc())
    assert d["title_en"] == "Running Shoe"
    assert d["title_es"] == "Zapato"


def test_attributes_map_to_typed_dynamic_fields():
    d = cpd_to_solr_doc(_doc())
    assert d["attr_s_color"] == "red"
    assert d["attr_i_weight_g"] == 320


def test_price_maps_to_price_group_field():
    assert cpd_to_solr_doc(_doc())["price_grp_f_default"] == 100.0


def test_fast_lane_fields_are_present():
    d = cpd_to_solr_doc(_doc())
    assert d["inv_total_i"] == 7
    assert d["availability_s"] == "in_stock"


def test_display_min_is_json_for_degraded_mode():
    payload = json.loads(cpd_to_solr_doc(_doc())["display_min_s"])
    assert payload["title"] == "Running Shoe"
    assert payload["image"] == "https://x/1.jpg"


def test_long_description_is_not_indexed():
    """Strategy D: display-only content is hydrated at read, never indexed."""
    doc = _doc()
    doc.content.long_desc = {"en-US": "x" * 5000}
    assert "long_desc" not in cpd_to_solr_doc(doc)
