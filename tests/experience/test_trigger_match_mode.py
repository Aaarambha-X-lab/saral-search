"""Trigger match modes: how far a page's trigger reaches DOWN the hierarchy.

Not to be confused with query match modes (all/any/partial on terms). These
traverse the category path (behaviour model §5.1a, §7.1).

    page authored at mens>shoes, request at mens>shoes>running

      partial   the page applies       (inherits downward -- today's behaviour)
      exact     the page does NOT      (it is for mens>shoes and nothing beneath)

`any` -- segments matching anywhere rather than as a prefix -- cannot be
enumerated from the request and needs a store query. Deliberately not here.
"""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from csearch.experience.model import Page, PageStatus
from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger

NOW = datetime(2026, 8, 13, 12, 0, tzinfo=UTC)


def _put(repo, nav, match_mode="partial"):
    repo.put(
        Page(
            tenant_id="acme",
            site_id="US",
            trigger=PageTrigger(
                page_type="category", nav_state=nav, match_mode=match_mode
            ),
            status=PageStatus.ACTIVE,
        )
    )


def _resolve(repo, nav):
    return PageResolver(repo).resolve(
        "acme", "US", PageTrigger(page_type="category", nav_state=nav), NOW
    )


def test_partial_is_the_default():
    """Today's shipped behaviour, now named. Changing the default would silently
    stop every existing page from inheriting downward."""
    assert PageTrigger(page_type="category").match_mode == "partial"


def test_partial_reaches_descendants(pages_repo):
    _put(pages_repo, ("mens", "shoes"), "partial")
    got = _resolve(pages_repo, ("mens", "shoes", "running"))
    assert got.matched == "category:mens>shoes@"


def test_exact_does_not_reach_descendants(pages_repo):
    _put(pages_repo, ("mens", "shoes"), "exact")
    assert _resolve(pages_repo, ("mens", "shoes", "running")).page is None


def test_exact_still_matches_its_own_path(pages_repo):
    _put(pages_repo, ("mens", "shoes"), "exact")
    assert _resolve(pages_repo, ("mens", "shoes")).matched == "category:mens>shoes@"


def test_an_exact_page_is_skipped_and_the_walk_continues(pages_repo):
    """The whole point: an exact page that does not apply must not block the
    fallback. `mens` should still win."""
    _put(pages_repo, ("mens", "shoes"), "exact")
    _put(pages_repo, ("mens",), "partial")
    assert _resolve(pages_repo, ("mens", "shoes", "running")).matched == "category:mens@"


def test_the_reason_says_why_an_exact_page_was_skipped(pages_repo):
    _put(pages_repo, ("mens", "shoes"), "exact")
    _put(pages_repo, ("mens",))
    assert "exact" in _resolve(pages_repo, ("mens", "shoes", "running")).reason.lower()


def test_any_is_rejected_until_it_is_implemented():
    """Accepting `any` and silently treating it as partial would be worse than
    refusing it: pages would be authored that quietly do not do what they say."""
    with pytest.raises(ValidationError):
        PageTrigger(page_type="category", match_mode="any")
