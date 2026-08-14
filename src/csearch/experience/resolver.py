from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from csearch.experience.model import Page, PageStatus
from csearch.experience.repository import PageRepository
from csearch.experience.trigger import PageTrigger, candidates

# Why a candidate did not win. Each value maps to a DIFFERENT action by the
# merchandiser, which is the only reason to distinguish them:
#
#   absent         no page here                  -> create one
#   draft          exists, never published       -> publish it
#   expired        its end_time has passed       -> extend or archive it
#   not_yet        its start_time is in future   -> expected, or bring it forward
#   archived       deliberately retired          -> nothing; not a mistake
#   exact_skipped  an exact page, wrong depth    -> nothing; working as designed
#   matched        this one renders
#   never_reached  the walk stopped above this   -> nothing to fix here
#
# `expired` and `not_yet` are split rather than collapsed into one "not live"
# because they are the two halves of a scheduling mistake and have opposite
# fixes. `archived` is split from `draft` because reporting a deliberately
# retired page as a draft sends someone to publish it.
Verdict = Literal[
    "absent",
    "draft",
    "expired",
    "not_yet",
    "archived",
    "exact_skipped",
    "matched",
    "never_reached",
]


@dataclass(frozen=True)
class Candidate:
    """One step of the walk, and why it did not win.

    The resolver always knew the difference between "no page here" and "a page
    that is not live" -- it simply reported both as a bare key in a flat list, so
    the Inspector could only say "not configured, or not live". That either/or is
    unactionable: one is fixed by creating a page, the other by publishing the
    one that exists.
    """

    key: str
    depth: int
    verdict: Verdict


@dataclass(frozen=True)
class Resolution:
    """The selected page AND the reasoning behind it.

    `considered` and `reason` are not debugging extras. "Why is this page
    showing?" is the question a merchandiser asks every day, and a resolver that
    cannot answer it is unusable however correct it is (design §2.3).
    """

    page: Page | None
    considered: list[Candidate]
    matched: str | None
    reason: str


def _not_live_verdict(page: Page, when: datetime) -> Verdict:
    """Why a page that exists is nonetheless not a candidate.

    Order matters: status is checked before schedule, because a draft with an
    expired end date is a draft -- publishing it is still the first thing that
    has to happen.
    """
    if page.status is PageStatus.DRAFT:
        return "draft"
    if page.status is PageStatus.ARCHIVED:
        return "archived"
    if page.start_time is not None and when < page.start_time:
        return "not_yet"
    return "expired"


class PageResolver:
    """Selects exactly ONE page for a trigger.

    Composition happens WITHIN the winning page, never across pages -- that one
    sentence is the whole Endeca model (behaviour model §4). This class is
    therefore a first-match walk, not a merge.

    Takes a PageRepository rather than a concrete store, so a CMS-backed page
    source can replace Postgres without touching resolution.
    """

    def __init__(self, pages: PageRepository) -> None:
        self._pages = pages

    def resolve(
        self,
        tenant_id: str,
        site_id: str,
        trigger: PageTrigger,
        when: datetime,
        include_drafts: bool = False,
    ) -> Resolution:
        """Walk the candidates and return the first live page, with reasoning.

        🔴 `include_drafts` is for the workbench PREVIEW and nothing else. It
        defaults to False so every path that does not deliberately opt in --
        above all the query pipeline -- keeps the property that a draft can never
        reach a shopper. It is an argument rather than a constructor flag so a
        resolver cannot be built once in "drafts visible" mode and then reused.
        """
        walk = candidates(trigger)
        considered: list[Candidate] = []
        skipped_exact: list[str] = []
        winner: Page | None = None
        matched: str | None = None

        for candidate in walk:
            # Once something has won, the rest of the walk was never looked at.
            # Saying so is the point: "never reached" and "not configured" are
            # different answers to "why is my page not applying".
            if winner is not None:
                considered.append(
                    Candidate(candidate.key(), candidate.depth, "never_reached")
                )
                continue

            page = self._pages.get_by_trigger(tenant_id, site_id, candidate)
            if page is None:
                considered.append(Candidate(candidate.key(), candidate.depth, "absent"))
                continue

            # Status and schedule filter CANDIDACY, so an unpublished or
            # not-yet-live page simply loses and the walk continues to the next
            # candidate. No special casing, and no way for a draft to reach a
            # shopper.
            if not page.is_live_at(when) and not include_drafts:
                considered.append(
                    Candidate(
                        candidate.key(), candidate.depth, _not_live_verdict(page, when)
                    )
                )
                continue

            # An `exact` page applies to its own path and nothing beneath it. It
            # must be SKIPPED rather than block the walk, so a shallower page
            # still wins -- otherwise authoring an exact page would silently
            # blank every descendant.
            if page.trigger.match_mode == "exact" and candidate.depth != trigger.depth:
                skipped_exact.append(candidate.key())
                considered.append(
                    Candidate(candidate.key(), candidate.depth, "exact_skipped")
                )
                continue

            winner = page
            matched = candidate.key()
            considered.append(Candidate(candidate.key(), candidate.depth, "matched"))

        skipped_note = (
            f"; skipped {len(skipped_exact)} exact-only page(s): "
            + ", ".join(skipped_exact)
            if skipped_exact
            else ""
        )
        if winner is not None:
            depth = next(c.depth for c in considered if c.verdict == "matched")
            reason = f"first live page in the walk, at depth {depth}" + skipped_note
        else:
            reason = (
                "no configured page matched; a default page should exist" + skipped_note
            )

        return Resolution(
            page=winner, considered=considered, matched=matched, reason=reason
        )
