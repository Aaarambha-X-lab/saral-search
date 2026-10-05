from csearch.model.context import QueryContext
from csearch.model.plan import ResultSet
from csearch.query.art import ARTEngine
from csearch.query.personalize import PersonalizationEngine
from csearch.query.stages.retrieve import RetrieveStage


class MockAdapter:
    def __init__(self) -> None:
        self.last_plan = None

    def query(self, plan, collection):
        self.last_plan = plan
        return ResultSet(hits=[], total=0, facets={})


def test_retrieve_stage_applies_art_boosts_without_affecting_pinned_ids():
    adapter = MockAdapter()
    art = ARTEngine(
        rules={
            "running shoes": [
                ("pinned_item", 2.8),
                ("art_item_1", 1.9),
            ]
        }
    )
    stage = RetrieveStage(adapter=adapter, collection="catalog", art=art)

    ctx = QueryContext.new("running shoes", "acme", "US", "en-US")
    # Simulate a prior RulesStage pinning 'pinned_item'
    ctx.plan = ctx.plan or None
    from csearch.model.plan import RetrievalPlan
    ctx.plan = RetrievalPlan(elevate_ids=["pinned_item"])

    stage.run(ctx)

    assert adapter.last_plan is not None
    # elevate_ids still contains pinned_item
    assert adapter.last_plan.elevate_ids == ["pinned_item"]

    # ART boost applied ONLY to art_item_1, NOT pinned_item
    boost_values = [b.value for b in adapter.last_plan.boosts]
    assert "art_item_1" in boost_values
    assert "pinned_item" not in boost_values
    assert "art_applied" in ctx.diag.notes


def test_retrieve_stage_applies_in_journey_personalization_boosts():
    adapter = MockAdapter()
    pers = PersonalizationEngine(category_boost=1.3)
    stage = RetrieveStage(adapter=adapter, collection="catalog", personalize=pers)

    ctx = QueryContext.new("shoes", "acme", "US", "en-US")
    ctx.input.context = {"recent_categories": ["mens>shoes"]}

    stage.run(ctx)

    assert adapter.last_plan is not None
    boosts = adapter.last_plan.boosts
    matching = [b for b in boosts if b.field == "primary_category" and b.value == "mens>shoes"]
    assert len(matching) == 1
    assert matching[0].factor == 1.3
    assert ctx.diag.notes.get("personalized") is True
