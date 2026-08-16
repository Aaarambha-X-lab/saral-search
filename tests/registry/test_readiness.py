"""Agent readiness: WHICH attribute is missing, not how complete the product is.

'0.62' tells a merchandiser nothing they can act on. 'This SKU cannot be
recommended for "waterproof size 10" because waterproof and size are absent' is
a work item.
"""

from csearch.model.document import CPD, Attribute, Content, Identity, Scope
from csearch.model.enums import RecordType
from csearch.registry.model import AttributeDef, AttributePolicy, FacetKind
from csearch.registry.readiness import catalogue_gaps, readiness_for


def product(sku: str, *attrs: Attribute) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "A Title"}),
        attributes=list(attrs),
    )


def policy(*defs: AttributeDef) -> AttributePolicy:
    return AttributePolicy(definitions={d.key: d for d in defs})


FACETED = dict(facetable=True, facet_kind=FacetKind.TERMS)


def test_a_complete_product_is_ready():
    p = policy(AttributeDef(tenant_id="acme", key="colour", **FACETED))
    report = readiness_for(product("S1", Attribute(key="colour", value="red")), p)
    assert report.ready is True
    assert report.missing == []


def test_an_incomplete_product_NAMES_the_missing_attributes():
    """🔴 The whole feature. A score without the names is the score we had."""
    p = policy(
        AttributeDef(tenant_id="acme", key="waterproof", **FACETED),
        AttributeDef(tenant_id="acme", key="size", **FACETED),
        AttributeDef(tenant_id="acme", key="colour", **FACETED),
    )
    report = readiness_for(product("S1", Attribute(key="colour", value="red")), p)
    assert report.missing == ["size", "waterproof"]
    assert report.present == ["colour"]
    assert report.ready is False


def test_only_attributes_the_REGISTRY_requires_are_counted():
    """A books tenant is not penalised for missing `waterproof`. Applicability
    comes from the registry, which is why this could not be built before it."""
    books = policy(AttributeDef(tenant_id="acme", key="author", **FACETED))
    report = readiness_for(product("S1", Attribute(key="author", value="Woolf")),
                           books)
    assert report.ready is True


def test_a_DISPLAY_ONLY_attribute_being_absent_does_not_block_a_citation():
    """An agent filters and facets; it does not read a display-only attribute.
    Counting those produces busywork, and busywork trains merchandisers to
    ignore the score."""
    p = policy(AttributeDef(tenant_id="acme", key="care_instructions",
                            filterable=False, facetable=False,
                            displayable=True))
    assert readiness_for(product("S1"), p).ready is True


def test_an_EXCLUDED_attribute_is_not_required():
    """The scale rule again: an attribute that must not be projected cannot be
    a reason a product is unciteable."""
    p = policy(AttributeDef(tenant_id="acme", key="stock_by_store",
                            projection="excluded"))
    assert readiness_for(product("S1"), p).ready is True


def test_the_score_exists_but_is_never_the_whole_answer():
    p = policy(
        AttributeDef(tenant_id="acme", key="a", **FACETED),
        AttributeDef(tenant_id="acme", key="b", **FACETED),
    )
    report = readiness_for(product("S1", Attribute(key="a", value="x")), p)
    assert report.score == 0.5
    assert report.missing == ["b"], "the names must accompany the number"


def test_a_product_with_no_governed_attributes_scores_one_not_zero():
    """An empty registry means nothing is required, so nothing is missing.
    Scoring 0 would flag every product in an unconfigured tenant."""
    assert readiness_for(product("S1"), policy()).score == 1.0


# ---------- catalogue-level ----------

def test_gaps_are_ranked_by_how_many_products_they_block():
    """One attribute missing from 4,000 products is one registry-driven import;
    4,000 attributes each missing from one product is a year of manual work."""
    p = policy(
        AttributeDef(tenant_id="acme", key="size", **FACETED),
        AttributeDef(tenant_id="acme", key="colour", **FACETED),
    )
    reports = [
        readiness_for(product("S1", Attribute(key="colour", value="red")), p),
        readiness_for(product("S2", Attribute(key="colour", value="blue")), p),
        readiness_for(product("S3"), p),
    ]
    gaps = catalogue_gaps(reports)
    assert gaps[0].key == "size"
    assert gaps[0].missing_from == 3
    assert gaps[1].key == "colour"
    assert gaps[1].missing_from == 1


def test_each_gap_reports_the_SHARE_of_the_catalogue_it_affects():
    """A count with no denominator cannot be prioritised: 400 missing is urgent
    in a catalogue of 500 and noise in one of 4,000,000."""
    p = policy(AttributeDef(tenant_id="acme", key="size", **FACETED))
    reports = [readiness_for(product(f"S{i}"), p) for i in range(4)]
    assert catalogue_gaps(reports)[0].share == 1.0


def test_a_fully_ready_catalogue_reports_no_gaps():
    p = policy(AttributeDef(tenant_id="acme", key="colour", **FACETED))
    reports = [readiness_for(product("S1", Attribute(key="colour", value="r")), p)]
    assert catalogue_gaps(reports) == []
