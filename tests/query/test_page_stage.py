from datetime import UTC, datetime

from csearch.experience.model import Page, PageStatus
from csearch.experience.trigger import PageTrigger
from csearch.model.context import QueryContext
from csearch.query.stages.page import PageStage

NOW = datetime(2026, 8, 12, 12, 0, tzinfo=UTC)


def _ctx(nav=("mens", "shoes"), profile=None) -> QueryContext:
    ctx = QueryContext.new(raw="shoes", tenant_id="acme", site_id="US", locale="en-US")
    ctx.input.page_type = "category"
    ctx.input.nav_state = nav
    ctx.input.profile = profile
    return ctx


def _put(repo, nav, **over):
    fields = dict(
        tenant_id="acme",
        site_id="US",
        trigger=PageTrigger(page_type="category", nav_state=nav),
        status=PageStatus.ACTIVE,
        zones={"top": [{"type": "banner", "headline": "|".join(nav) or "default"}]},
    )
    fields.update(over)
    repo.put(Page(**fields))


def _run(repo, ctx=None):
    return PageStage(repo, lambda: NOW).run(ctx or _ctx())


def test_the_resolved_page_is_composed_into_zones(pages_repo):
    _put(pages_repo, ("mens", "shoes"))
    out = _run(pages_repo)
    assert out.output.zones["top"][0]["payload"]["headline"] == "mens|shoes"


def test_the_walk_falls_back_and_composes_the_ancestor(pages_repo):
    _put(pages_repo, ("mens",))
    assert _run(pages_repo).output.zones["top"][0]["payload"]["headline"] == "mens"


def test_resolution_is_recorded_in_diag(pages_repo):
    _put(pages_repo, ("mens",))
    diag = _run(pages_repo).diag.notes["page_resolution"]
    assert diag["matched"] == "category:mens@"
    assert diag["considered"][0] == "category:mens>shoes@"
    assert diag["reason"]


def test_no_page_is_not_an_error_and_is_still_explained(pages_repo):
    out = _run(pages_repo)
    assert out.output.zones == {}
    assert out.diag.notes["page_resolution"]["matched"] is None


def test_a_draft_page_is_never_shown_to_a_shopper(pages_repo):
    _put(pages_repo, ("mens", "shoes"), status=PageStatus.DRAFT)
    assert _run(pages_repo).output.zones == {}


def test_another_tenants_page_is_not_rendered(pages_repo):
    pages_repo.put(
        Page(
            tenant_id="rival",
            site_id="US",
            trigger=PageTrigger(page_type="category", nav_state=("mens",)),
            status=PageStatus.ACTIVE,
            zones={"top": [{"type": "banner", "headline": "x"}]},
        )
    )
    assert _run(pages_repo).output.zones == {}


def test_provenance_names_the_page_that_placed_the_widget(pages_repo):
    _put(pages_repo, ("mens",))
    assert _run(pages_repo).output.zones["top"][0]["rule_id"] == "page:category:mens@"


def test_rule_content_still_appears_before_page_content(pages_repo):
    """Pages are the baseline; rules layer on top."""
    _put(pages_repo, ("mens",))
    ctx = _ctx()
    ctx.output.zones["top"] = [{"rule_id": "r1", "style": "banner", "payload": {}}]
    out = _run(pages_repo, ctx)
    assert [i["rule_id"] for i in out.output.zones["top"]] == ["r1", "page:category:mens@"]


# --- behavioural widgets must reach the PLAN ---------------------------------
#
# Found 2026-08-13: PageStage appended every widget to output.zones and never
# touched ctx.plan, so a `boost_bury` or `pinned_products` widget was stored,
# validated, shown in the editor -- and had ZERO effect on ranking. It looked
# configured, raised nothing, and did nothing.
#
# RulesStage already turns a pin into plan.elevate_ids and a boost into
# plan.boosts. Pages must use the SAME plan fields, not a parallel mechanism:
# retrieve.py already copies merchandising intent onto both fusion branches, and
# a second path would have to duplicate that.


def _boost(field="brand_exact", value="Nike", factor=2.0):
    return {"type": "boost_bury", "field": field, "value": value, "factor": factor}


def _pin(*doc_ids):
    return {"type": "pinned_products", "doc_ids": list(doc_ids)}


def test_a_boost_widget_reaches_the_query_plan(pages_repo):
    _put(pages_repo, ("mens",), zones={"main": [_boost()]})
    ctx = _run(pages_repo)
    assert [(b.field, b.value, b.factor) for b in ctx.plan.boosts] == [
        ("brand_exact", "Nike", 2.0)
    ], "a boost_bury widget did not reach the plan, so it changes no ranking"


def test_a_factor_below_one_is_the_BURY(pages_repo):
    """One widget, both directions. Boost is multiplicative, so <1 demotes --
    there is no separate bury mechanism to keep in step."""
    _put(pages_repo, ("mens",), zones={"main": [_boost(factor=0.5)]})
    assert _run(pages_repo).plan.boosts[0].factor == 0.5


def test_a_pin_widget_reaches_the_plan_in_authored_order(pages_repo):
    """Order is the merchandiser's intent, and elevate_ids is ordered."""
    _put(pages_repo, ("mens",), zones={"main": [_pin("acme!US!S2", "acme!US!S1")]})
    assert _run(pages_repo).plan.elevate_ids == ["acme!US!S2", "acme!US!S1"]


def test_several_behavioural_widgets_on_one_page_all_apply(pages_repo):
    """Composition WITHIN the winning page -- a page may carry several, and that
    is the composition Endeca had (behaviour model §4)."""
    _put(
        pages_repo,
        ("mens",),
        zones={"main": [_boost(value="Nike"), _boost(value="Adidas", factor=0.3)]},
    )
    assert {b.value: b.factor for b in _run(pages_repo).plan.boosts} == {
        "Nike": 2.0,
        "Adidas": 0.3,
    }


def test_behavioural_widgets_do_not_render_as_layout(pages_repo):
    """A boost is not content. Emitting it into a zone would put an
    unrenderable item in the layout PresentStage builds."""
    _put(pages_repo, ("mens",), zones={"main": [_boost()]})
    ctx = _run(pages_repo)
    styles = [item["style"] for items in ctx.output.zones.values() for item in items]
    assert "boost_bury" not in styles


def test_content_widgets_still_render(pages_repo):
    """The change must not stop banners appearing."""
    _put(pages_repo, ("mens",), zones={"top": [{"type": "banner", "headline": "Sale"}]})
    styles = [
        item["style"] for items in _run(pages_repo).output.zones.values() for item in items
    ]
    assert "banner" in styles


# --- personalisation ---------------------------------------------------------


def test_a_PROFILE_variant_page_applies_DIFFERENT_boosts(pages_repo):
    """This is personalised merchandising, and it needs no second mechanism.

    The segment is part of the TRIGGER, so resolution already picks the variant
    (profile beats generic at the same depth). Once behavioural widgets reach
    the plan, a per-segment boost is simply a variant page carrying different
    widgets.
    """
    _put(pages_repo, ("mens",), zones={"main": [_boost(value="Nike")]})
    pages_repo.put(
        Page(
            tenant_id="acme",
            site_id="US",
            status=PageStatus.ACTIVE,
            trigger=PageTrigger(
                page_type="category", nav_state=("mens",), profile="test_a"
            ),
            zones={"main": [_boost(value="Adidas", factor=3.0)]},
        )
    )

    generic = _run(pages_repo, _ctx(nav=("mens",)))
    segment = _run(pages_repo, _ctx(nav=("mens",), profile="test_a"))

    assert [(b.value, b.factor) for b in generic.plan.boosts] == [("Nike", 2.0)]
    assert [(b.value, b.factor) for b in segment.plan.boosts] == [("Adidas", 3.0)]


def test_a_segment_with_no_variant_falls_back_to_the_generic_boosts(pages_repo):
    """Personalisation must not mean 'no merchandising for everyone else'."""
    _put(pages_repo, ("mens",), zones={"main": [_boost(value="Nike")]})
    segment = _run(pages_repo, _ctx(nav=("mens",), profile="unknown_segment"))
    assert [b.value for b in segment.plan.boosts] == ["Nike"]


def test_a_page_boost_SURVIVES_the_rules_stage(pages_repo):
    """The ordering claim, tested rather than asserted.

    PageStage runs before RulesStage and now creates the plan. RulesStage
    creates one too -- guarded by `if ctx.plan is None` -- and if that guard ever
    goes, every page boost is silently discarded between the two stages and the
    unit tests above still pass. This is the test that would catch it.
    """
    from csearch.query.stages.rules import RulesStage

    class _NoRules:
        def list_active(self, tenant_id):
            return []

    _put(pages_repo, ("mens",), zones={"main": [_boost(value="Nike")]})
    ctx = _run(pages_repo, _ctx(nav=("mens",)))
    ctx = RulesStage(_NoRules()).run(ctx)

    assert [b.value for b in ctx.plan.boosts] == ["Nike"], (
        "RulesStage discarded the page's boost; a merchandiser's boost would "
        "silently do nothing"
    )


def test_a_page_pin_survives_the_rules_stage(pages_repo):
    from csearch.query.stages.rules import RulesStage

    class _NoRules:
        def list_active(self, tenant_id):
            return []

    _put(pages_repo, ("mens",), zones={"main": [_pin("acme!US!S1")]})
    ctx = RulesStage(_NoRules()).run(_run(pages_repo, _ctx(nav=("mens",))))
    assert ctx.plan.elevate_ids == ["acme!US!S1"]
