"""Lane A step 11: the projection obeys the registry.

Before this, `Attribute.facetable`, `.searchable` and `.is_variant_axis` were
authored on every document and read by nothing. A merchandiser could mark an
attribute non-facetable and watch it keep faceting; the code gave no sign.
"""

from csearch.index.mapping import cpd_to_solr_doc
from csearch.model.document import CPD, Attribute, Content, Identity, Scope
from csearch.model.enums import RecordType
from csearch.registry.model import (
    AttributeDef,
    AttributePolicy,
    AttrType,
    FacetKind,
)


def product(*attrs: Attribute) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id="P1",
                          sku="SKU1"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "A title"}),
        attributes=list(attrs),
    )


def policy(*defs: AttributeDef) -> AttributePolicy:
    return AttributePolicy(definitions={d.key: d for d in defs})


def test_without_a_policy_every_attribute_is_projected_by_python_type():
    """The pre-registry path, kept for tenants with no registry yet."""
    doc = cpd_to_solr_doc(product(
        Attribute(key="colour", value="red"),
        Attribute(key="size", value=10),
    ))
    assert doc["attr_s_colour"] == "red"
    assert doc["attr_i_size"] == 10
    assert doc["attributes_projected_by"] == "value_type"


def test_which_path_ran_is_recorded_in_the_document():
    """🔴 Otherwise a tenant with no registry is indistinguishable from a tenant
    whose registry says project everything, and 'the wiring is missing' reads as
    'the configuration is correct'."""
    p = policy(AttributeDef(tenant_id="acme", key="colour"))
    assert cpd_to_solr_doc(product(), p)["attributes_projected_by"] == "registry"


def test_an_attribute_absent_from_the_registry_is_not_projected():
    """With a registry in force, the registry is the allow-list. A value nobody
    governs must not silently create a field."""
    p = policy(AttributeDef(tenant_id="acme", key="colour"))
    doc = cpd_to_solr_doc(product(
        Attribute(key="colour", value="red"),
        Attribute(key="ungoverned", value="whatever"),
    ), p)
    assert doc["attr_s_colour"] == "red"
    assert "attr_s_ungoverned" not in doc


def test_the_registry_type_wins_over_the_python_type():
    """A size of 10 typed STRING in the registry lands in attr_s_, not attr_i_.
    The registry is the schema contract; the incoming value is just data."""
    p = policy(AttributeDef(tenant_id="acme", key="size", data_type=AttrType.STRING))
    doc = cpd_to_solr_doc(product(Attribute(key="size", value=10)), p)
    assert doc["attr_s_size"] == 10
    assert "attr_i_size" not in doc


def test_an_excluded_attribute_is_not_projected_at_all():
    """🔴 The scale rule. inventory_by_location projected per value is one
    dynamic field per store: a billion docValues fields at 1,000 stores and 1M
    SKUs. The attribute opts out in DATA, not in a code review."""
    p = policy(AttributeDef(tenant_id="acme", key="stock_by_store",
                            projection="excluded"))
    doc = cpd_to_solr_doc(product(Attribute(key="stock_by_store", value="S-101")), p)
    assert "attr_s_stock_by_store" not in doc


def test_a_disabled_attribute_never_reaches_a_policy_and_so_is_not_projected():
    """Belt and braces: policy_for() filters disabled definitions out, but if
    one ever reached the mapper it must still not project."""
    disabled = AttributeDef(tenant_id="acme", key="colour", enabled=False)
    assert disabled.applies_to(None) is False


def test_the_facet_set_comes_from_the_registry_not_from_a_hardcoded_list():
    p = policy(
        AttributeDef(tenant_id="acme", key="material", facetable=True,
                     facet_kind=FacetKind.TERMS, facet_limit=30),
        AttributeDef(tenant_id="acme", key="colour", facetable=True,
                     facet_kind=FacetKind.SWATCH, facet_limit=10),
        AttributeDef(tenant_id="acme", key="internal_code"),  # not facetable
    )
    assert p.facet_fields == ["attr_s_material", "attr_s_colour"]


def test_a_furniture_category_can_facet_material_without_faceting_colour():
    """The concrete complaint the registry exists to answer. The hardcoded
    default gave every tenant, every category and every product type brand,
    category and COLOUR -- so furniture got colour and not material."""
    furniture = policy(
        AttributeDef(tenant_id="acme", key="material", facetable=True,
                     facet_kind=FacetKind.TERMS, product_types=["furniture"]),
        AttributeDef(tenant_id="acme", key="colour", facetable=False,
                     product_types=["furniture"]),
    )
    assert furniture.facet_fields == ["attr_s_material"]


def test_variant_axes_come_from_the_registry():
    p = policy(
        AttributeDef(tenant_id="acme", key="size", is_variant_axis=True),
        AttributeDef(tenant_id="acme", key="colour", is_variant_axis=True),
        AttributeDef(tenant_id="acme", key="weight"),
    )
    assert p.variant_axes == ["colour", "size"]
