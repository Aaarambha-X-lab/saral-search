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
