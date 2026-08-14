"""S5 Preview and S6 Timeline."""

from datetime import UTC, datetime, timedelta

import pytest
from tests.conftest import InMemoryPageRepository

from csearch.experience.model import Page, PageStatus
from csearch.experience.registry import default_registry
from csearch.experience.service import PageService
from csearch.experience.trigger import PageTrigger

pytestmark = [pytest.mark.django_db, pytest.mark.live]

DEC = datetime(2026, 12, 12, tzinfo=UTC)


@pytest.fixture()
def pages(db, monkeypatch):
    from csearch.api import deps

    repo = InMemoryPageRepository()
    services = deps.get_services()
    monkeypatch.setattr(services, "pages", repo)
    monkeypatch.setattr(services, "page_service", PageService(repo, default_registry()))
    return repo


def _page(nav=("mens",), status=PageStatus.ACTIVE, profile=None, headline="Live", **over):
    fields = dict(
        tenant_id="acme", site_id="US", status=status,
        trigger=PageTrigger(page_type="category", nav_state=nav, profile=profile),
        zones={"header": [{"type": "banner", "headline": headline}]},
    )
    fields.update(over)
    return Page(**fields)


# --- S5 preview --------------------------------------------------------------


def test_preview_renders_the_resolved_pages_widgets(merchandiser, pages):
    pages.put(_page(headline="Winter sale"))
    body = merchandiser.get("/preview/", {"nav_state": "mens"}).content.decode()
    assert "Winter sale" in body


def test_a_DRAFT_is_hidden_by_default_because_a_shopper_cannot_see_it(merchandiser, pages):
    pages.put(_page(status=PageStatus.DRAFT, headline="Not published"))
    response = merchandiser.get("/preview/", {"nav_state": "mens"})
    assert response.context["page"] is None
    assert "Not published" not in response.content.decode()


def test_the_toggle_shows_the_draft_AND_warns_it_is_unpublished(merchandiser, pages):
    """Seeing unpublished work is the point of the toggle; not being told is how
    someone signs off a campaign that is not live."""
    pages.put(_page(status=PageStatus.DRAFT, headline="Not published"))
    response = merchandiser.get("/preview/", {"nav_state": "mens", "drafts": "1"})
    assert response.context["page"] is not None
    assert response.context["showing_unpublished"] is True
    assert "a shopper cannot see this" in response.content.decode().lower()


def test_as_of_changes_what_the_preview_shows(merchandiser, pages):
    """A scheduled campaign is verified by moving the date -- that is the whole
    feature."""
    pages.put(_page(headline="Xmas", start_time=DEC - timedelta(days=1),
                    end_time=DEC + timedelta(days=1)))
    during = merchandiser.get("/preview/", {"nav_state": "mens", "as_of": "2026-12-12T00:00"})
    after = merchandiser.get("/preview/", {"nav_state": "mens", "as_of": "2027-01-01T00:00"})
    assert during.context["page"] is not None
    assert after.context["page"] is None


def test_a_PROFILE_variant_previews_differently(merchandiser, pages):
    """Segment and schedule are the same mechanism, so one screen verifies an
    A/B variant and a campaign both."""
    pages.put(_page(headline="Everyone"))
    pages.put(_page(profile="test_a", headline="Segment A"))
    generic = merchandiser.get("/preview/", {"nav_state": "mens"}).content.decode()
    segment = merchandiser.get(
        "/preview/", {"nav_state": "mens", "profile": "test_a"}
    ).content.decode()
    assert "Everyone" in generic and "Segment A" not in generic
    assert "Segment A" in segment


def test_a_BEHAVIOURAL_widget_says_it_has_no_visual_form(merchandiser, pages):
    """A merchandiser who placed a boost and sees nothing must be told it
    affects ranking, not that it failed to save."""
    pages.put(_page(zones={"main": [
        {"type": "boost_bury", "field": "brand", "value": "acme", "factor": 2.0}
    ]}))
    body = merchandiser.get("/preview/", {"nav_state": "mens"}).content.decode()
    assert "affects RANKING" in body


def test_the_side_panel_uses_THE_SAME_component_as_the_inspector(merchandiser, pages):
    """The screens spec asks for this explicitly. Two screens disagreeing about
    why a page won would be the most confusing possible pair."""
    pages.put(_page())
    preview_rows = merchandiser.get("/preview/", {"nav_state": "mens>shoes"}).context["rows"]
    inspector_rows = merchandiser.get(
        "/inspector/", {"nav_state": "mens>shoes"}
    ).context["rows"]
    assert preview_rows == inspector_rows


def test_preview_is_tenant_scoped(merchandiser, rival, pages):
    pages.put(_page(headline="Ours"))
    assert rival.get("/preview/", {"nav_state": "mens"}).context["page"] is None


# --- S6 timeline -------------------------------------------------------------


def test_a_scheduled_page_appears_as_a_bar(merchandiser, pages):
    pages.put(_page(start_time=DEC - timedelta(days=5), end_time=DEC + timedelta(days=5)))
    rows = merchandiser.get("/timeline/", {"as_of": "2026-12-12T00:00"}).context["rows"]
    assert len(rows) == 1
    assert 0 <= rows[0]["offset_pct"] <= 100
    assert rows[0]["width_pct"] > 0


def test_a_page_with_no_dates_spans_the_whole_window(merchandiser, pages):
    pages.put(_page())
    row = merchandiser.get("/timeline/").context["rows"][0]
    assert row["always"] is True
    assert row["width_pct"] == pytest.approx(100, abs=1)


def test_a_page_entirely_outside_the_window_is_NOT_drawn(merchandiser, pages):
    """Drawn, it would be a zero-width sliver that looks like a rendering bug."""
    pages.put(_page(start_time=DEC + timedelta(days=900), end_time=DEC + timedelta(days=901)))
    assert merchandiser.get("/timeline/", {"as_of": "2026-12-12T00:00"}).context["rows"] == []


def test_a_one_day_campaign_still_has_a_clickable_width(merchandiser, pages):
    pages.put(_page(start_time=DEC, end_time=DEC + timedelta(hours=12)))
    row = merchandiser.get(
        "/timeline/", {"as_of": "2026-12-12T00:00", "span": "1y"}
    ).context["rows"][0]
    assert row["width_pct"] >= 0.5


def test_the_window_is_centred_on_AS_OF_not_on_today(merchandiser, pages):
    """A window fixed to now would hide a future campaign at exactly the moment
    someone is checking it."""
    pages.put(_page(start_time=DEC, end_time=DEC + timedelta(days=2)))
    assert merchandiser.get("/timeline/", {"as_of": "2026-12-12T00:00"}).context["rows"] != []


def test_live_now_reflects_the_selected_date(merchandiser, pages):
    pages.put(_page(start_time=DEC - timedelta(days=1), end_time=DEC + timedelta(days=1)))
    during = merchandiser.get("/timeline/", {"as_of": "2026-12-12T00:00"}).context["rows"][0]
    assert during["live_now"] is True


def test_the_timeline_is_tenant_scoped(merchandiser, rival, pages):
    pages.put(_page())
    assert rival.get("/timeline/").context["rows"] == []


def test_profile_variants_are_shown_as_their_own_rows(merchandiser, pages):
    """Unlike the tree, where a variant is a badge on one node: here they are
    different bars because they can be scheduled differently."""
    pages.put(_page())
    pages.put(_page(profile="test_a", start_time=DEC, end_time=DEC + timedelta(days=3)))
    rows = merchandiser.get("/timeline/", {"as_of": "2026-12-12T00:00"}).context["rows"]
    assert {r["profile"] for r in rows} == {None, "test_a"}
