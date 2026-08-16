"""When a query returns nothing, say WHICH constraint emptied it.

The resolution inspector answers "why is this page showing?" for merchandisers.
This answers "why is nothing showing?" for agents.
"""

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.context import QueryContext
from csearch.model.document import CPD, Attribute, Content, Identity, Scope
from csearch.model.enums import RecordType
from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan
from csearch.query.stages.constraints import ConstraintStage

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"
TENANT = "negot"


def boot(sku: str, waterproof: str, size: int) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id=TENANT, site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "Hiking Boot"}, brand="Acme"),
        attributes=[Attribute(key="waterproof", value=waterproof),
                    Attribute(key="size", value=size)],
    )


@pytest.fixture
def stage(solr_url):
    adapter = SolrAdapter(solr_url)
    try:
        adapter.build_projection(COLLECTION, "catalog")
    except Exception:
        pass
    # Waterproof boots exist in sizes 9 and 11; size 10 exists but is not
    # waterproof. So "waterproof AND size 10" is empty and each constraint
    # alone is not.
    adapter.upsert([boot("B1", "true", 9), boot("B2", "true", 11),
                    boot("B3", "false", 10)], COLLECTION)
    adapter.commit(COLLECTION)
    yield ConstraintStage(adapter, COLLECTION), adapter
    adapter.delete_by_query(COLLECTION, f"tenant_id:{TENANT}")


def _context(adapter, filters, rows=10):
    ctx = QueryContext.new(raw="hiking boot", tenant_id=TENANT, site_id="US",
                           locale="en-US")
    ctx.plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="hiking boot")],
        filters=[Filter(field="tenant_id", eq=TENANT), *filters],
        match_mode="any", rows=rows)
    ctx.output.results = adapter.query(ctx.plan, COLLECTION)
    return ctx


def test_a_satisfiable_query_gets_no_diagnosis(stage):
    """It must cost NOTHING on the success path. Paying extra queries to explain
    a failure that did not happen is how a good idea becomes a latency
    regression."""
    st, adapter = stage
    ctx = _context(adapter, [Filter(field="attr_s_waterproof", eq="true")])
    assert ctx.output.results.total > 0
    st.run(ctx)
    assert "constraints" not in ctx.diag.notes


def test_an_unsatisfiable_query_names_the_binding_constraint(stage):
    """Not "no results". WHICH one."""
    st, adapter = stage
    ctx = _context(adapter, [Filter(field="attr_s_waterproof", eq="true"),
                             Filter(field="attr_i_size", eq="10")])
    assert ctx.output.results.total == 0
    st.run(ctx)
    assert ctx.diag.notes["constraints"]["binding"] in (
        "attr_s_waterproof", "attr_i_size")


def test_it_reports_what_relaxing_each_constraint_would_return(stage):
    """🔴 The negotiation. An agent can then choose: size 11 waterproof now, or
    size 10 not waterproof. Without the counts it is guessing."""
    st, adapter = stage
    ctx = _context(adapter, [Filter(field="attr_s_waterproof", eq="true"),
                             Filter(field="attr_i_size", eq="10")])
    st.run(ctx)
    relax = ctx.diag.notes["constraints"]["relaxations"]
    assert relax["attr_i_size"] == 2, "dropping size should leave both waterproof boots"
    assert relax["attr_s_waterproof"] == 1, "dropping waterproof should leave the size 10"


def test_the_relaxation_counts_are_REAL_not_estimated(stage):
    """The discriminator. An estimate that is wrong sends the agent to a dead
    end and it does not come back, so each count is an actual query."""
    st, adapter = stage
    ctx = _context(adapter, [Filter(field="attr_s_waterproof", eq="true"),
                             Filter(field="attr_i_size", eq="10")])
    st.run(ctx)
    predicted = ctx.diag.notes["constraints"]["relaxations"]["attr_i_size"]

    actual = adapter.query(RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="hiking boot")],
        filters=[Filter(field="tenant_id", eq=TENANT),
                 Filter(field="attr_s_waterproof", eq="true")],
        match_mode="any", rows=0), COLLECTION).total
    assert predicted == actual


def test_HARD_constraints_are_never_offered_for_relaxation(stage):
    """🔴 Prescription, age, hazmat, region and entitlements are
    non-overridable. Offering to relax one is offering to break the law, and an
    agent would take the offer."""
    st, adapter = stage
    ctx = _context(adapter, [Filter(field="attr_s_waterproof", eq="true"),
                             Filter(field="attr_i_size", eq="10")])
    st.run(ctx)
    relax = ctx.diag.notes["constraints"]["relaxations"]
    assert "tenant_id" not in relax
    assert "entitlement_tokens" not in relax


def test_zero_results_with_NO_refinements_is_left_to_the_speller(stage):
    """Saying "no constraint is binding" would be true and useless. An empty
    result with no filters is a vocabulary problem, which is SpellStage's job."""
    st, adapter = stage
    ctx = _context(adapter, [])
    ctx.output.results = adapter.query(RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0},
                                    query="zzzznothingatall")],
        filters=[Filter(field="tenant_id", eq=TENANT)],
        match_mode="any", rows=0), COLLECTION)
    st.run(ctx)
    assert "constraints" not in ctx.diag.notes


def test_the_binding_constraint_is_the_one_whose_removal_RETURNS_THE_MOST(stage):
    """Relaxing it is the cheapest thing the agent can offer the shopper."""
    st, adapter = stage
    ctx = _context(adapter, [Filter(field="attr_s_waterproof", eq="true"),
                             Filter(field="attr_i_size", eq="10")])
    st.run(ctx)
    d = ctx.diag.notes["constraints"]
    assert d["binding"] == "attr_i_size"
    assert d["relaxations"][d["binding"]] == max(d["relaxations"].values())
