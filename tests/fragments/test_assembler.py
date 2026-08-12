import pytest
from pydantic import ValidationError

from csearch.fragments.assembler import Assembler
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import Fragment
from csearch.model.enums import Domain, RecordType

pytestmark = pytest.mark.live


PRECEDENCE = PrecedenceConfig(
    order={
        Domain.CATALOG: ["atg", "csv"],
        Domain.PRICE: ["erp", "atg"],      # ERP wins over ATG for price
        Domain.INVENTORY: ["erp"],
        Domain.REVIEWS: ["bazaarvoice"],
    }
)


def _catalog(source: str, title: str) -> Fragment:
    return Fragment(
        tenant_id="acme", resolution_key="GTIN:001", source_id=source,
        domain=Domain.CATALOG, source_version=1,
        payload={
            "record_type": "simple", "product_id": "p1", "sku": "S1",
            "site_id": "US", "catalog_id": "master", "locale": "en-US",
            "title": {"en-US": title}, "brand": "Nike",
        },
    )


def _price(source: str, amount: float) -> Fragment:
    return Fragment(
        tenant_id="acme", resolution_key="GTIN:001", source_id=source,
        domain=Domain.PRICE, source_version=1,
        payload={"prices": [
            {"price_group": "default", "currency": "USD", "list_price": amount}
        ]},
    )


def test_assembles_a_cpd_from_multiple_domains():
    doc = Assembler(PRECEDENCE).assemble(
        "acme", "GTIN:001", [_catalog("atg", "Shoe"), _price("erp", 99.0)]
    )
    assert doc.identity.sku == "S1"
    assert doc.identity.record_type == RecordType.SIMPLE
    assert doc.prices[0].list_price == 99.0


def test_precedence_decides_the_winner():
    """ERP outranks ATG for price."""
    doc = Assembler(PRECEDENCE).assemble(
        "acme", "GTIN:001",
        [_catalog("atg", "Shoe"), _price("atg", 120.0), _price("erp", 99.0)],
    )
    assert doc.prices[0].list_price == 99.0


def test_unknown_source_loses_to_configured_source():
    doc = Assembler(PRECEDENCE).assemble(
        "acme", "GTIN:001", [_catalog("atg", "Shoe"), _catalog("mystery", "Wrong")]
    )
    assert doc.content.title["en-US"] == "Shoe"


def test_returns_none_without_a_catalog_fragment():
    """Price without catalog is an orphan, not a document."""
    assert Assembler(PRECEDENCE).assemble("acme", "GTIN:001", [_price("erp", 99.0)]) is None


def test_assembler_sets_hashes():
    doc = Assembler(PRECEDENCE).assemble("acme", "GTIN:001", [_catalog("atg", "Shoe")])
    assert doc.meta.content_hash is not None
    assert doc.meta.media_hash is not None


def test_provenance_records_which_source_supplied_each_domain():
    doc = Assembler(PRECEDENCE).assemble(
        "acme", "GTIN:001", [_catalog("atg", "Shoe"), _price("erp", 99.0)]
    )
    assert doc.meta.provenance["price"] == "erp"
    assert doc.meta.provenance["catalog"] == "atg"


def test_malformed_price_payload_fails_the_whole_document():
    """DOCUMENTED CURRENT BEHAVIOUR, not necessarily desired behaviour.

    A price fragment missing a required field raises ValidationError out of
    assemble(), losing the document entirely even though the catalog data is
    valid. Whether ingest should skip the bad domain instead is a decision for
    the ingest orchestrator (a later plan). This test exists so that decision
    is made deliberately rather than discovered in production.
    """
    bad_price = Fragment(
        tenant_id="acme", resolution_key="GTIN:001", source_id="erp",
        domain=Domain.PRICE, source_version=1,
        payload={"prices": [{"currency": "USD", "list_price": 99.0}]},  # no price_group
    )
    with pytest.raises(ValidationError):
        Assembler(PRECEDENCE).assemble("acme", "GTIN:001", [_catalog("atg", "Shoe"), bad_price])


def test_assembler_consumes_every_domain():
    """CLOSED 2026-08-12. This test previously pinned a KNOWN GAP: the assembler
    read 4 of the 7 Domain values, and REVIEWS, CONTENT and MEDIA were stored in
    Postgres correctly while producing no downstream effect, no error and
    nothing in diagnostics.

    The gap was real and it was found the way the old docstring predicted -- by
    asking "do facets work?" of real data. attr_s_color and primary_category
    were empty on all 4,998 ingested products, rating_bayes_f was 0 for every
    document (so the Endeca `static` sort module ranked nothing while appearing
    to work), and every API response carried "image": null.

    Keep this assertion exact. If a Domain is ever added, this fails and forces
    a deliberate decision instead of a silent omission.
    """
    import inspect

    from csearch.fragments import assembler as assembler_module

    source = inspect.getsource(assembler_module.Assembler.assemble)
    consumed = {d for d in Domain if f"Domain.{d.name}" in source}
    assert consumed == set(Domain), f"unconsumed domains: {sorted(set(Domain) - consumed)}"
