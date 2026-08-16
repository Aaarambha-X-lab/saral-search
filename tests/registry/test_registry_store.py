"""The registry, against live Postgres. No mocks -- that is how the core found
~14 defects.

What this is protecting: `Attribute.facetable`, `.searchable` and
`.is_variant_axis` existed on the canonical document from day one and were read
NOWHERE. A merchandiser could mark an attribute non-facetable and watch it keep
faceting, and the capability manifest reported all three as reaching the index
because a boolean cannot be traced by value.
"""

import pytest
from pydantic import ValidationError

from csearch.registry.model import AttributeDef, AttrType, FacetKind
from csearch.registry.store import AttributeRegistryStore


def colour(tenant="acme", **kw) -> AttributeDef:
    base = dict(tenant_id=tenant, key="colour", data_type=AttrType.STRING,
                facetable=True, facet_kind=FacetKind.SWATCH, is_variant_axis=True)
    return AttributeDef(**{**base, **kw})


@pytest.fixture
def store(db):
    return AttributeRegistryStore(db)


def test_a_definition_round_trips(store):
    store.put(colour())
    got = store.get("acme", "colour")
    assert got is not None
    assert got.facetable is True
    assert got.facet_kind is FacetKind.SWATCH
    assert got.is_variant_axis is True


def test_put_is_an_upsert_not_a_duplicate(store):
    store.put(colour())
    store.put(colour(facet_limit=25))
    assert len(store.list_all("acme")) == 1
    assert store.get("acme", "colour").facet_limit == 25


def test_list_all_is_scoped_to_the_tenant(store):
    """The tenant filter is a security boundary, applied in SQL. Removing it
    from PostgresPageStore.list_all once left all 17 route tests green."""
    store.put(colour(tenant="acme"))
    store.put(colour(tenant="globex"))
    assert [d.tenant_id for d in store.list_all("acme")] == ["acme"]
    assert [d.tenant_id for d in store.list_all("globex")] == ["globex"]


def test_delete_removes_only_the_named_tenants_row(store):
    store.put(colour(tenant="acme"))
    store.put(colour(tenant="globex"))
    store.delete("acme", "colour")
    assert store.get("acme", "colour") is None
    assert store.get("globex", "colour") is not None


def test_an_unknown_key_is_none_not_an_exception(store):
    assert store.get("acme", "nope") is None


# ---------- policy resolution (Lane A step 8) ----------

def test_policy_includes_universally_applicable_attributes(store):
    store.put(colour())
    policy = store.policy_for("acme", product_type="anything")
    assert policy.for_key("colour") is not None


def test_policy_excludes_attributes_scoped_to_another_product_type(store):
    store.put(colour(product_types=["apparel"]))
    assert store.policy_for("acme", "electronics").for_key("colour") is None
    assert store.policy_for("acme", "apparel").for_key("colour") is not None


def test_policy_excludes_disabled_attributes(store):
    store.put(colour(enabled=False))
    assert store.policy_for("acme").for_key("colour") is None


def test_policy_matches_on_any_overlapping_category_path(store):
    store.put(colour(category_paths=["apparel>tops", "apparel>knitwear"]))
    assert store.policy_for("acme", None, ["apparel>tops"]).for_key("colour")
    assert store.policy_for("acme", None, ["home>rugs"]).for_key("colour") is None


def test_facet_fields_are_stably_ordered(store):
    """A facet list that reshuffles between requests makes the refinement panel
    jump under the shopper's cursor."""
    store.put(colour(facet_limit=10))
    store.put(AttributeDef(tenant_id="acme", key="material", facetable=True,
                           facet_kind=FacetKind.TERMS, facet_limit=30))
    store.put(AttributeDef(tenant_id="acme", key="size", data_type=AttrType.INT,
                           facetable=True, facet_kind=FacetKind.RANGE,
                           facet_limit=20))
    first = store.policy_for("acme").facet_fields
    assert first == store.policy_for("acme").facet_fields
    assert first == ["attr_s_material", "attr_i_size", "attr_s_colour"]


def test_search_fields_carry_their_weights(store):
    store.put(AttributeDef(tenant_id="acme", key="material", searchable=True,
                           search_weight=2.5))
    assert store.policy_for("acme").search_fields == {"attr_s_material": 2.5}


def test_an_excluded_attribute_is_neither_faceted_nor_searched(store):
    """🔴 The scale rule. An attribute that must not be projected one field per
    value says so in data, not in a code review."""
    store.put(colour(projection="excluded", searchable=True))
    policy = store.policy_for("acme")
    assert policy.facet_fields == []
    assert policy.search_fields == {}


def test_the_solr_field_name_comes_from_the_type(store):
    for dtype, expected in (
        (AttrType.STRING, "attr_s_x"), (AttrType.INT, "attr_i_x"),
        (AttrType.FLOAT, "attr_f_x"), (AttrType.BOOL, "attr_b_x"),
        (AttrType.TEXT, "attr_t_x"),
    ):
        assert AttributeDef(tenant_id="acme", key="x",
                            data_type=dtype).solr_field == expected


# ---------- refusing configuration that looks set and does nothing ----------

def test_a_facetable_attribute_with_no_facet_kind_is_refused():
    """It would be offered as a facet and render nothing -- so nobody reports
    it, exactly like the empty carousel the page editor already refuses."""
    with pytest.raises(ValidationError, match="render nothing"):
        AttributeDef(tenant_id="acme", key="colour", facetable=True)


def test_a_searchable_attribute_with_zero_weight_is_refused():
    with pytest.raises(ValidationError, match="excludes it from the query"):
        AttributeDef(tenant_id="acme", key="colour", searchable=True,
                     search_weight=0)


def test_a_facet_limit_of_zero_is_refused():
    with pytest.raises(ValidationError, match="zero values"):
        AttributeDef(tenant_id="acme", key="colour", facetable=True,
                     facet_kind=FacetKind.TERMS, facet_limit=0)


def test_faceting_on_analysed_text_is_refused():
    """It groups by TOKEN, not by value: 'stainless steel' becomes two facet
    entries. It looks configured and returns nonsense."""
    with pytest.raises(ValidationError, match="groups by TOKEN"):
        AttributeDef(tenant_id="acme", key="notes", data_type=AttrType.TEXT,
                     facetable=True, facet_kind=FacetKind.TERMS)
