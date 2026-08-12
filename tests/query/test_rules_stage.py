from csearch.model.context import QueryContext
from csearch.model.plan import RetrievalPlan
from csearch.query.stages.rules import RulesStage
from csearch.rules.model import Condition, Effect, Rule


class _StaticStore:
    def __init__(self, rules: list[Rule]) -> None:
        self._rules = rules
        self.tenants_asked: list[str] = []

    def list_active(self, tenant_id: str) -> list[Rule]:
        self.tenants_asked.append(tenant_id)
        return self._rules


def _ctx(raw: str = "shoes") -> QueryContext:
    ctx = QueryContext.new(raw=raw, tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = raw
    ctx.plan = RetrievalPlan()
    return ctx


def _pin_rule() -> Rule:
    return Rule(
        rule_id="pin-shoes", tenant_id="acme",
        conditions=[Condition(kind="query_is", value="shoes")],
        effects=[Effect(kind="pin", doc_ids=["acme!US!S1"])],
    )


def test_stage_applies_a_matching_rule():
    ctx = RulesStage(_StaticStore([_pin_rule()])).run(_ctx("shoes"))
    assert ctx.plan.elevate_ids == ["acme!US!S1"]
    assert ctx.diag.rules_fired == ["pin-shoes"]


def test_stage_leaves_a_non_matching_query_alone():
    ctx = RulesStage(_StaticStore([_pin_rule()])).run(_ctx("boots"))
    assert ctx.plan.elevate_ids == []
    assert ctx.diag.rules_fired == []


def test_stage_asks_the_store_for_this_tenant_only():
    store = _StaticStore([_pin_rule()])
    RulesStage(store).run(_ctx("shoes"))
    assert store.tenants_asked == ["acme"]


def test_stage_builds_a_plan_if_none_exists_yet():
    """RulesStage runs before RetrieveStage, so ctx.plan is usually None."""
    ctx = QueryContext.new(raw="shoes", tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = "shoes"
    out = RulesStage(_StaticStore([_pin_rule()])).run(ctx)
    assert out.plan is not None and out.plan.elevate_ids == ["acme!US!S1"]


# --- Phase 2 exit criterion, against the real stack (spec 7: no mocks) ---

import pytest  # noqa: E402

from csearch.index.solr import SolrAdapter  # noqa: E402
from csearch.model.document import CPD, Content, Identity, Scope  # noqa: E402
from csearch.model.enums import RecordType  # noqa: E402
from csearch.query.runner import PipelineRunner  # noqa: E402
from csearch.query.stages.parse import ParseStage  # noqa: E402
from csearch.query.stages.present import PresentStage  # noqa: E402
from csearch.query.stages.retrieve import RetrieveStage  # noqa: E402
from csearch.rules.store import RuleStore  # noqa: E402

COLLECTION = "catalog_test_v1"


def _product(sku: str, title: str) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": title}, brand="Generic"),
    )


@pytest.mark.live
def test_a_merchandiser_pin_reaches_the_layout_and_is_named_in_diag(db, solr_url):
    """THE Phase 2 exit criterion.

    A merchandiser pins a product for a query through the rule store, and it
    shows up first in the layout response with the rule recorded in diag.
    Real Postgres, real Solr, real pipeline -- spec 7 forbids mocks here.
    """
    adapter = SolrAdapter(solr_url)
    adapter.delete_by_query(COLLECTION, "*:*")
    adapter.upsert(
        [_product("S1", "Running Shoe"), _product("S2", "Running Shoe Pro")], COLLECTION
    )
    adapter.commit(COLLECTION)

    store = RuleStore(db)
    stages = [
        ParseStage(),
        RulesStage(store),
        RetrieveStage(adapter, COLLECTION),
        PresentStage(),
    ]

    def run() -> QueryContext:
        return PipelineRunner(stages).run(
            QueryContext.new(
                raw="running", tenant_id="acme", site_id="US", locale="en-US"
            )
        )

    # 1. Without a rule, natural relevance decides. Measured: S1 scores 0.2708
    #    and S2 0.2298 (shorter title, higher fieldNorm), so the natural order
    #    is S1 first. Asserting that explicitly is the point -- if a future
    #    fixture change made S2 rank first anyway, step 2 below would pass
    #    without the pin doing anything at all.
    baseline = [r["doc_id"] for r in run().output.layout[0]["results"]]
    assert baseline == ["acme!US!S1", "acme!US!S2"], (
        "fixture no longer discriminates: the product about to be pinned is "
        f"already at the top, so this test would prove nothing. Got {baseline}"
    )

    # 2. The merchandiser pins S2.
    store.put(
        Rule(
            rule_id="pin-pro",
            tenant_id="acme",
            conditions=[Condition(kind="query_is", value="running")],
            effects=[Effect(kind="pin", doc_ids=["acme!US!S2"])],
        )
    )
    ctx = run()
    assert ctx.output.layout[0]["results"][0]["doc_id"] == "acme!US!S2"
    assert ctx.diag.rules_fired == ["pin-pro"], "the pin must be explainable, not magic"
    assert not [s for s in ctx.diag.stages if "error" in s], ctx.diag.stages

    # 3. Disable the rule and the original order returns -- proving the pin,
    #    not some incidental scoring change, was responsible.
    disabled = store.get("acme", "pin-pro")
    disabled.enabled = False
    store.put(disabled)
    after = [r["doc_id"] for r in run().output.layout[0]["results"]]
    assert after == baseline

    adapter.delete_by_query(COLLECTION, "*:*")
