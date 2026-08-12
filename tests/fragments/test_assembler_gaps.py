"""Domains and fields the assembler silently dropped.

Found 2026-08-12 by asking a simple question of real ingested data: "do facets
work?" brand_exact did. attr_s_color was empty on all 4,998 documents, and so
was primary_category -- because the assembler never read them off the catalog
payload. The feed spec documents seven domains; the assembler implemented four.

Nothing errored. The documents indexed cleanly, search worked, and every facet
that depended on this returned an empty list.
"""

from csearch.fragments.assembler import Assembler
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import Fragment
from csearch.index.mapping import cpd_to_solr_doc
from csearch.model.enums import Domain

PRECEDENCE = PrecedenceConfig(order={d: ["pim", "erp"] for d in Domain})


def _frag(domain: Domain, payload: dict, source: str = "pim") -> Fragment:
    return Fragment(tenant_id="acme", resolution_key="GTIN:1", source_id=source,
                    domain=domain, payload=payload, source_version=1)


def _catalog(**extra) -> Fragment:
    return _frag(Domain.CATALOG, {
        "record_type": "simple", "product_id": "P1", "sku": "P1",
        "site_id": "US", "catalog_id": "master", "locale": "en-US",
        "title": {"en-US": "Ceiling Fan"}, "brand": "Hunter", **extra,
    })


def _assemble(*frags):
    return Assembler(PRECEDENCE).assemble("acme", "GTIN:1", list(frags))


def test_attributes_reach_the_document_and_the_index():
    """Without this, attr_s_* facets are empty on every document."""
    doc = _assemble(_catalog(attributes=[
        {"key": "color", "value": "White", "is_variant_axis": True},
        {"key": "length_ft", "value": 12},
    ]))
    assert len(doc.attributes) == 2
    out = cpd_to_solr_doc(doc)
    assert out["attr_s_color"] == "White"
    assert out["attr_i_length_ft"] == 12


def test_the_variant_axis_flag_survives():
    """It is what lets a colour become a refinement instead of free text."""
    doc = _assemble(_catalog(attributes=[
        {"key": "color", "value": "White", "is_variant_axis": True}]))
    assert doc.attributes[0].is_variant_axis is True


def test_taxonomy_reaches_the_document_and_the_index():
    doc = _assemble(_catalog(primary_category="Home > Fans",
                             category_paths=["Home > Fans", "Home > Cooling"]))
    assert doc.taxonomy.primary_category == "Home > Fans"
    out = cpd_to_solr_doc(doc)
    assert out["primary_category"] == "Home > Fans"
    assert len(out["category_paths"]) == 2


def test_reviews_are_assembled():
    """rating_bayes_f is what the Endeca `static` sort module sorts on. Without
    this it is 0 for every document and the module ranks nothing."""
    doc = _assemble(_catalog(), _frag(Domain.REVIEWS, {
        "rating_avg": 4.8, "rating_bayesian": 4.4, "rating_count": 4956}))
    assert doc.signals.rating_bayesian == 4.4
    assert doc.signals.rating_count == 4956
    assert cpd_to_solr_doc(doc)["rating_bayes_f"] == 4.4


def test_media_is_assembled_and_reaches_the_display_payload():
    """The hero image was null in every API response."""
    import json

    doc = _assemble(_catalog(), _frag(Domain.MEDIA, {"images": [
        {"url": "https://img/hero.jpg", "role": "hero"},
        {"url": "https://img/alt.jpg", "role": "alternate"}]}))
    assert len(doc.images) == 2
    display = json.loads(cpd_to_solr_doc(doc)["display_min_s"])
    assert display["image"] == "https://img/hero.jpg"


def test_content_domain_enriches_without_replacing_the_catalog_title():
    """A CONTENT fragment owns long copy. It must not be able to rename a
    product -- that is the catalog's claim."""
    doc = _assemble(
        _catalog(),
        _frag(Domain.CONTENT, {
            "long_desc": {"en-US": "Full marketing copy"},
            "features": ["Quiet", "Reversible"],
            "title": {"en-US": "HIJACKED"},
        }),
    )
    assert doc.content.title["en-US"] == "Ceiling Fan"
    assert doc.content.long_desc["en-US"] == "Full marketing copy"
    assert doc.content.features == ["Quiet", "Reversible"]


def test_provenance_records_every_domain_that_contributed():
    """Explainability: 'why does this product say 4.8 stars' must be answerable."""
    doc = _assemble(_catalog(), _frag(Domain.REVIEWS, {"rating_avg": 4.8}, source="erp"),
                    _frag(Domain.MEDIA, {"images": [{"url": "u", "role": "hero"}]}))
    assert doc.meta.provenance["reviews"] == "erp"
    assert doc.meta.provenance["media"] == "pim"


def test_a_missing_optional_domain_is_not_an_error():
    doc = _assemble(_catalog())
    assert doc.attributes == [] and doc.images == []
    assert doc.signals.rating_bayesian is None
