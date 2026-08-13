"""Every candidate in the walk carries WHY it did not win.

The Inspector exists to answer "why is this page showing?", and its one known
defect was that a skipped candidate read "not configured, or not live" -- an
either/or the merchandiser cannot act on. One is fixed by creating a page, the
other by publishing the page that already exists.

The resolver always knew the difference and threw it away into a flat list of
keys. These tests pin that it no longer does.
"""

from datetime import UTC, datetime, timedelta

from tests.conftest import InMemoryPageRepository

from csearch.experience.model import Page, PageStatus
from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger

NOW = datetime(2026, 8, 13, 12, 0, tzinfo=UTC)


def _page(nav, **over) -> Page:
    base = dict(
        tenant_id="acme",
        site_id="US",
        status=PageStatus.ACTIVE,
        trigger=PageTrigger(page_type="category", nav_state=nav),
    )
    base.update(over)
    return Page(**base)


def _resolve(repo, nav, profile=None):
    return PageResolver(repo).resolve(
        "acme",
        "US",
        PageTrigger(page_type="category", nav_state=nav, profile=profile),
        NOW,
    )


def _verdicts(resolution) -> dict[str, str]:
    return {c.key: c.verdict for c in resolution.considered}


def test_absent_draft_matched_and_never_reached_are_four_DIFFERENT_answers():
    """The whole point of the screen. Collapsing any two of these is the
    confusion it exists to remove."""
    repo = InMemoryPageRepository()
    repo.put(_page(("mens", "shoes"), status=PageStatus.DRAFT))
    repo.put(_page(("mens",)))

    verdicts = _verdicts(_resolve(repo, ("mens", "shoes", "running")))

    assert verdicts["category:mens>shoes>running@"] == "absent"
    assert verdicts["category:mens>shoes@"] == "draft"
    assert verdicts["category:mens@"] == "matched"
    assert verdicts["category:@"] == "never_reached"


def test_expired_and_not_yet_are_split_not_collapsed_into_not_live():
    """Two halves of a scheduling mistake with OPPOSITE fixes: extend the one
    that ended, or wait for / bring forward the one that has not started."""
    repo = InMemoryPageRepository()
    repo.put(_page(("mens", "shoes"), end_time=NOW - timedelta(days=1)))
    repo.put(_page(("mens",), start_time=NOW + timedelta(days=1)))

    verdicts = _verdicts(_resolve(repo, ("mens", "shoes")))

    assert verdicts["category:mens>shoes@"] == "expired"
    assert verdicts["category:mens@"] == "not_yet"


def test_archived_is_not_reported_as_draft():
    """An archived page reported as a draft would send a merchandiser to publish
    something that was deliberately retired."""
    repo = InMemoryPageRepository()
    repo.put(_page(("mens",), status=PageStatus.ARCHIVED))
    assert _verdicts(_resolve(repo, ("mens",)))["category:mens@"] == "archived"


def test_exact_skipped_is_its_own_verdict():
    """An `exact` page that does not apply at this depth is working as designed,
    not a mistake -- so it must not read like one."""
    repo = InMemoryPageRepository()
    repo.put(
        Page(
            tenant_id="acme",
            site_id="US",
            status=PageStatus.ACTIVE,
            trigger=PageTrigger(
                page_type="category", nav_state=("mens",), match_mode="exact"
            ),
        )
    )
    verdicts = _verdicts(_resolve(repo, ("mens", "shoes")))
    assert verdicts["category:mens@"] == "exact_skipped"


def test_every_candidate_carries_its_depth():
    """The screen shows depth because depth IS the specificity, and a
    merchandiser reasoning about why a deeper page lost needs to see it."""
    repo = InMemoryPageRepository()
    resolution = _resolve(repo, ("mens", "shoes"))
    assert [(c.key, c.depth) for c in resolution.considered] == [
        ("category:mens>shoes@", 2),
        ("category:mens@", 1),
        ("category:@", 0),
    ]


def test_profile_candidates_appear_before_generic_at_the_same_depth():
    """Profile before generic, at the same depth ONLY. This is what makes A/B
    testing and personalisation one mechanism rather than two subsystems."""
    repo = InMemoryPageRepository()
    keys = [c.key for c in _resolve(repo, ("mens",), profile="test_a").considered]
    assert keys == [
        "category:mens@test_a",
        "category:mens@",
        "category:@test_a",
        "category:@",
    ]


def test_the_shape_change_did_not_change_WHICH_page_renders():
    """A refactor of the explanation must not touch the decision."""
    repo = InMemoryPageRepository()
    repo.put(_page(("mens",)))
    resolution = _resolve(repo, ("mens", "shoes"))
    assert resolution.matched == "category:mens@"
    assert resolution.page is not None
    assert resolution.page.trigger.nav_state == ("mens",)


def test_nothing_configured_still_reports_every_candidate_as_absent():
    """A deployment with no default page is a configuration error, and the
    screen must say so rather than showing an empty walk."""
    repo = InMemoryPageRepository()
    resolution = _resolve(repo, ("mens",))
    assert resolution.matched is None
    assert {c.verdict for c in resolution.considered} == {"absent"}
    assert "default page should exist" in resolution.reason


def test_exactly_one_candidate_can_be_matched():
    repo = InMemoryPageRepository()
    repo.put(_page(("mens", "shoes")))
    repo.put(_page(("mens",)))
    resolution = _resolve(repo, ("mens", "shoes"))
    assert [c.verdict for c in resolution.considered].count("matched") == 1
