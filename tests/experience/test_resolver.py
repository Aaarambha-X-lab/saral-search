from datetime import UTC, datetime, timedelta

from csearch.experience.model import Page, PageStatus
from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger

NOW = datetime(2026, 8, 12, 12, 0, tzinfo=UTC)


def _put(repo, nav, profile=None, status=PageStatus.ACTIVE, **over):
    repo.put(
        Page(
            tenant_id="acme",
            site_id="US",
            trigger=PageTrigger(page_type="category", nav_state=nav, profile=profile),
            status=status,
            **over,
        )
    )


def _resolve(repo, nav=("mens", "shoes"), profile=None, when=NOW):
    return PageResolver(repo).resolve(
        "acme",
        "US",
        PageTrigger(page_type="category", nav_state=nav, profile=profile),
        when,
    )


def test_deepest_configured_page_wins(pages_repo):
    _put(pages_repo, ())
    _put(pages_repo, ("mens",))
    _put(pages_repo, ("mens", "shoes"))
    assert _resolve(pages_repo).page.trigger.nav_state == ("mens", "shoes")


def test_walk_falls_back_up_the_hierarchy(pages_repo):
    _put(pages_repo, ())
    _put(pages_repo, ("mens",))
    assert _resolve(pages_repo).page.trigger.nav_state == ("mens",)


def test_default_page_is_the_last_resort(pages_repo):
    _put(pages_repo, ())
    assert _resolve(pages_repo).page.trigger.nav_state == ()


def test_no_page_at_all_resolves_to_nothing(pages_repo):
    """A deployment with no default page is a configuration error, but it must
    not raise on a shopper's request."""
    assert _resolve(pages_repo).page is None


def test_profile_page_beats_generic_at_the_same_depth(pages_repo):
    _put(pages_repo, ("mens", "shoes"))
    _put(pages_repo, ("mens", "shoes"), profile="test_a")
    assert _resolve(pages_repo, profile="test_a").page.trigger.profile == "test_a"


def test_depth_beats_profile_across_levels(pages_repo):
    """A generic page at depth 2 beats a profile page at depth 1. This is the
    ordering that keeps A/B from silently overriding a more specific page."""
    _put(pages_repo, ("mens", "shoes"))
    _put(pages_repo, ("mens",), profile="test_a")
    got = _resolve(pages_repo, profile="test_a").page
    assert got.trigger.nav_state == ("mens", "shoes")
    assert got.trigger.profile is None


def test_a_draft_page_is_skipped_and_the_next_candidate_wins(pages_repo):
    _put(pages_repo, ("mens",))
    _put(pages_repo, ("mens", "shoes"), status=PageStatus.DRAFT)
    assert _resolve(pages_repo).page.trigger.nav_state == ("mens",)


def test_a_page_outside_its_schedule_is_skipped(pages_repo):
    _put(pages_repo, ("mens",))
    _put(pages_repo, ("mens", "shoes"), start_time=NOW + timedelta(days=1))
    assert _resolve(pages_repo).page.trigger.nav_state == ("mens",)


def test_diag_records_every_candidate_considered_and_the_winner(pages_repo):
    _put(pages_repo, ("mens",))
    r = _resolve(pages_repo)
    assert [c.key for c in r.considered] == [
        "category:mens>shoes@",
        "category:mens@",
        "category:@",
    ]
    assert r.matched == "category:mens@"
    assert r.reason


def test_diag_explains_a_miss(pages_repo):
    r = _resolve(pages_repo)
    assert r.matched is None
    assert "no configured page" in r.reason
