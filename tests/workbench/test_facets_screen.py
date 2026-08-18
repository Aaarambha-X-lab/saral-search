"""S11 · Facet recommendations, checked against what the registry actually does.

🔴 Not a standalone report. The value is the three-way comparison on one screen:
what the recommender says, what the registry is configured to do, and where they
disagree. A recommendation that cannot be checked against the live configuration
is an opinion.
"""

import pytest

from csearch.registry.model import AttributeDef, FacetKind
from csearch.registry.store import AttributeRegistryStore

pytestmark = [pytest.mark.django_db, pytest.mark.live]


@pytest.fixture(autouse=True)
def scoreable_catalogue():
    """Products carrying attributes, or there is nothing to score and every
    assertion below passes vacuously.

    Deliberately three shapes: one that should be recommended (even split), one
    lopsided, one on too few products -- so the screen has a real verdict of each
    kind to render.
    """
    from csearch.api.deps import get_services
    from csearch.model.document import (
        CPD,
        Attribute,
        Content,
        Identity,
        Scope,
        Taxonomy,
    )
    from csearch.model.enums import RecordType

    svc = get_services()
    collection = svc.settings.collection

    def product(i: int) -> CPD:
        attrs = [
            # Even 3-way split on every product -> recommended.
            Attribute(key="material", value=["wool", "silk", "linen"][i % 3]),
            # TWO values, 19 to 1. One value is a different rejection
            # ("separates nothing"); lopsided means there IS a choice and it is
            # not worth offering. 19/1 sits below MIN_BALANCE, 18/2 does not.
            Attribute(key="lopsided", value="common" if i < 19 else "rare"),
        ]
        # One product in twenty: 5% coverage, under MIN_COVERAGE.
        if i == 0:
            attrs.append(Attribute(key="rareish", value="only"))
        # The same value as `brand` on every product, so this field and
        # `brand_exact` are one fact under two names -- the shape the ESCI feed
        # really produces by projecting brand as an attribute as well.
        #
        # SEVEN brands, not one. Duplicate detection ignores fields with a
        # handful of values, because at that size agreement is coincidence: on
        # the real corpus two unrelated yes/no attributes were grouped as one
        # facet for both holding "No". A one-value mirror could not exercise
        # this gate, and the fixture that used one passed while proving nothing.
        brand = f"Brand{i % 7}"
        attrs.append(Attribute(key="mirror", value=brand))
        return CPD(
            identity=Identity(record_type=RecordType.SIMPLE,
                              product_id=f"FS{i}", sku=f"FS{i}"),
            scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                        locale="en-US"),
            content=Content(title={"en-US": f"Facet fixture {i}"}, brand=brand),
            taxonomy=Taxonomy(primary_category="cat"),
            attributes=attrs,
        )

    svc.adapter.delete_by_query(collection, "tenant_id:acme")
    svc.adapter.upsert([product(i) for i in range(20)], collection)
    svc.adapter.commit(collection)
    yield
    svc.adapter.delete_by_query(collection, "tenant_id:acme")


def test_the_screen_renders(merchandiser):
    assert merchandiser.get("/facets/").status_code == 200


def test_every_candidate_carries_its_REASONING(merchandiser):
    """A score with no explanation is the black box these competitors ship."""
    rows = merchandiser.get("/facets/").context["rows"]
    assert rows, "no candidates scored — the fixture proves nothing"
    assert all(r["why"] for r in rows)


def test_PRODUCT_ATTRIBUTES_are_candidates_at_all(merchandiser):
    """🔴 The regression this screen shipped with. `attr_s_material` is an
    instance of a DYNAMIC field, so the schema does not list it; the screen
    filtered schema fields by an `attr_s_` prefix and therefore matched nothing,
    ever. It scored the three statically-declared fields and could not see a
    single product attribute -- in a feature that exists to judge product
    attributes.

    The fixture above had seeded three deliberate shapes since the day it was
    written and none of them were being scored, so every assertion here was
    passing on `brand_exact` alone. Trap #9, self-inflicted: a fixture that
    cannot discriminate is not a fixture.
    """
    fields = {r["field"] for r in merchandiser.get("/facets/").context["rows"]}
    assert "attr_s_material" in fields


def test_each_seeded_SHAPE_gets_the_verdict_it_was_built_for(merchandiser):
    """The fixture seeds an even split, a lopsided one and a too-sparse one so
    the screen has a real verdict of each kind to render. Naming the expected
    verdict per shape is what stops the fixture quietly ceasing to discriminate
    again."""
    rows = {r["field"]: r for r in merchandiser.get("/facets/").context["rows"]}

    assert rows["attr_s_material"]["recommended"], "even 3-way split, 100% covered"
    assert not rows["attr_s_lopsided"]["recommended"]
    assert "lopsided" in rows["attr_s_lopsided"]["why"]
    assert not rows["attr_s_rareish"]["recommended"]
    assert "too few" in rows["attr_s_rareish"]["why"]


def test_it_names_attributes_CONFIGURED_but_not_recommended(merchandiser, db):
    """The disagreement that matters most: a facet a merchandiser turned on that
    the data says separates nothing."""
    AttributeRegistryStore(db).put(AttributeDef(
        tenant_id="acme", key="pointless", facetable=True,
        facet_kind=FacetKind.TERMS))
    ctx = merchandiser.get("/facets/").context
    assert "attr_s_pointless" in ctx["unexpected"]


def test_it_names_attributes_RECOMMENDED_but_not_configured(merchandiser):
    ctx = merchandiser.get("/facets/").context
    recommended = {r["field"] for r in ctx["rows"] if r["recommended"]}
    assert set(ctx["missing"]) == recommended - set(ctx["configured"])


def test_agreement_is_reported_as_agreement_not_silence(merchandiser):
    """An empty page and 'we agree' look identical, and only one is useful."""
    body = merchandiser.get("/facets/").content.decode()
    ctx = merchandiser.get("/facets/").context
    if not ctx["missing"] and not ctx["unexpected"]:
        assert "agree" in body


def test_the_verdict_and_the_sentence_never_disagree(merchandiser):
    """The property that makes this not a black box, asserted on live data --
    the same invariant the unit tests pin on synthetic distributions."""
    for r in merchandiser.get("/facets/").context["rows"]:
        rejecting = ("too few" in r["why"] or "separates nothing" in r["why"]
                     or "barely narrows" in r["why"]
                     or "same distinction as" in r["why"])
        assert rejecting is (not r["recommended"]), r


def test_a_field_DUPLICATING_another_is_not_recommended_alongside_it(merchandiser):
    """The fixture gives every product `brand="Acme"` and `attr_s_mirror` with
    the same single value, so the two carry one fact under two names -- the
    shape `brand_exact` and `attr_s_brand` really have on the ESCI corpus, where
    the screen recommended both.

    Both are single-valued here so neither is recommended anyway; what this
    pins is that the SENTENCE names the redundancy rather than reporting them as
    two unrelated rejects.
    """
    rows = {r["field"]: r for r in merchandiser.get("/facets/").context["rows"]}
    mirror = rows["attr_s_mirror"]
    assert mirror["duplicate_of"] == "brand_exact"
    assert "brand_exact" in mirror["why"]


def test_the_screen_is_tenant_scoped(merchandiser, rival, db):
    AttributeRegistryStore(db).put(AttributeDef(
        tenant_id="acme", key="private", facetable=True,
        facet_kind=FacetKind.TERMS))
    assert "attr_s_private" in merchandiser.get("/facets/").context["configured"]
    assert "attr_s_private" not in rival.get("/facets/").context["configured"]


def test_it_is_reachable_from_the_navigation(merchandiser):
    assert "/facets/" in merchandiser.get("/health/").content.decode()
