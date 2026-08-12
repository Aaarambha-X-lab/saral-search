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


def test_merchandising_fields_reach_the_index_document():
    """Spec 5: CPD.Merchandising was modelled but the mapper never wrote it.

    exclude_from_search is the sharpest case -- a merchandiser could set it and
    the product kept appearing, with no error anywhere.
    """
    doc = _doc()
    doc.merchandising.badges = ["new", "sale"]
    doc.merchandising.manual_boost = 2.5
    doc.merchandising.exclude_from_search = True

    out = cpd_to_solr_doc(doc)
    assert out["badges"] == ["new", "sale"]
    assert out["manual_boost_f"] == 2.5
    assert out["exclude_from_search_b"] is True


def test_exclude_from_search_defaults_to_false_not_missing():
    """A missing boolean would make fq=-exclude_from_search_b:true behave
    differently for documents indexed before and after this change."""
    assert cpd_to_solr_doc(_doc())["exclude_from_search_b"] is False


def test_nterms_counts_the_searchable_terms():
    """The Endeca Nterms ranking module sorts by how many query terms a document
    matched. Solr cannot compute that at query time from a sortable field, so
    the closest honest proxy is the document's own term count: shorter titles
    that match are more likely to be exact-ish matches.

    This field was mapped by the adapter and indexed in the schema but NOTHING
    populated it, so sorting by module="nterms" silently sorted everything to 0.
    """
    doc = _doc()
    doc.content.title = {"en-US": "Nike Air Zoom Running Shoe"}
    doc.content.brand = "Nike"
    out = cpd_to_solr_doc(doc)
    # 5 title terms + 1 brand term
    assert out["nterms_i"] == 6


def test_nterms_is_never_missing():
    """A document without a title must still carry the field, or it sorts into
    an undefined position rather than last."""
    doc = _doc()
    doc.content.title = {}
    doc.content.brand = None
    assert cpd_to_solr_doc(doc)["nterms_i"] == 0


def test_nterms_ignores_punctuation_and_case():
    doc = _doc()
    doc.content.title = {"en-US": "Men's  RUNNING-shoe,  size 10"}
    doc.content.brand = None
    # men, s, running, shoe, size, 10
    assert cpd_to_solr_doc(doc)["nterms_i"] == 6
