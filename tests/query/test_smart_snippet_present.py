import json

from csearch.model.context import QueryContext
from csearch.model.plan import Hit, ResultSet
from csearch.query.stages.present import PresentStage


def test_present_stage_inserts_smart_snippet_for_question_queries():
    stage = PresentStage()
    ctx = QueryContext.new("does this battery work with v11 vacuum?", "acme", "US", "en-US")

    doc_text = (
        "Cordless vacuum battery. "
        "This quick release battery is 100% compatible with V11 vacuum cleaners."
    )
    hit = Hit(
        doc_id="acme!US!bat_99",
        score=22.5,
        fields={
            "desc_en": doc_text,
            "display_min_s": json.dumps({"title": "V11 Vacuum Battery", "price": 49.99}),
        },
    )
    ctx.output.results = ResultSet(hits=[hit], total=1, facets={})

    stage.run(ctx)

    # First slot should be the smart snippet
    assert len(ctx.output.layout) >= 2
    snippet_slot = ctx.output.layout[0]
    assert snippet_slot["slot"] == "top"
    assert snippet_slot["type"] == "smart_snippet"
    assert snippet_slot["snippet"]["source_doc_id"] == "acme!US!bat_99"
    assert "compatible with V11" in snippet_slot["snippet"]["answer"]
    assert "smart_snippet" in ctx.diag.notes


def test_present_stage_skips_smart_snippet_for_standard_queries():
    stage = PresentStage()
    ctx = QueryContext.new("running shoes", "acme", "US", "en-US")

    hit = Hit(
        doc_id="acme!US!shoe_1",
        score=15.0,
        fields={"desc_en": "Lightweight running shoes."},
    )
    ctx.output.results = ResultSet(hits=[hit], total=1, facets={})

    stage.run(ctx)

    # No smart snippet slot should be emitted
    slots = [s["type"] for s in ctx.output.layout]
    assert "smart_snippet" not in slots
    assert "smart_snippet" not in ctx.diag.notes
