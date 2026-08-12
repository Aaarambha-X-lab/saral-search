from csearch.model.document import CPD, Content, Identity, Price, Scope
from csearch.model.enums import Availability, Domain, RecordType


def test_record_types_cover_enterprise_catalog_shapes():
    assert RecordType.SIMPLE.value == "simple"
    assert RecordType.BUNDLE.value == "bundle"
    assert RecordType.CONFIGURABLE.value == "configurable"


def test_domains_match_fragment_store_partitions():
    assert {d.value for d in Domain} == {
        "catalog", "price", "inventory", "reviews", "content", "media", "entitlement",
    }


def test_availability_is_not_a_boolean():
    assert Availability.BACKORDER.value == "backorder"
    assert Availability.DISCONTINUED.value == "discontinued"


def test_cpd_requires_identity_and_scope():
    doc = CPD(
        identity=Identity(
            record_type=RecordType.VARIANT, product_id="p1", variant_id="v1", sku="SKU1"
        ),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": "Running Shoe"}, brand="Nike"),
    )
    assert doc.identity.sku == "SKU1"
    assert doc.content.title["en-US"] == "Running Shoe"
    assert doc.availability.status == Availability.IN_STOCK


def test_price_is_scoped_not_scalar():
    p = Price(price_group="grp_default", currency="USD", list_price=99.0, sale_price=79.0)
    assert p.discount_pct == 20.2


def test_discount_is_zero_when_no_sale_price():
    p = Price(price_group="grp_default", currency="USD", list_price=99.0)
    assert p.discount_pct == 0.0


def test_discount_is_zero_when_list_price_is_zero():
    """Guard against divide-by-zero on free or misconfigured items."""
    p = Price(price_group="grp_default", currency="USD", list_price=0.0, sale_price=0.0)
    assert p.discount_pct == 0.0


def test_entitlement_defaults_to_public():
    doc = CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id="p2", sku="SKU2"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": "Widget"}),
    )
    assert doc.eligibility.entitlement_tokens == ["public"]
