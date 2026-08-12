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
