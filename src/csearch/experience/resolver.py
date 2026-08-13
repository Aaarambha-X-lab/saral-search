from dataclasses import dataclass
from datetime import datetime

from csearch.experience.model import Page
from csearch.experience.repository import PageRepository
from csearch.experience.trigger import PageTrigger, candidates


@dataclass(frozen=True)
class Resolution:
    """The selected page AND the reasoning behind it.

    `considered` and `reason` are not debugging extras. "Why is this page
    showing?" is the question a merchandiser asks every day, and a resolver that
    cannot answer it is unusable however correct it is (design §2.3).
    """

    page: Page | None
    considered: list[str]
    matched: str | None
    reason: str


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
        self, tenant_id: str, site_id: str, trigger: PageTrigger, when: datetime
    ) -> Resolution:
        walk = candidates(trigger)
        considered = [c.key() for c in walk]

        for candidate in walk:
            page = self._pages.get_by_trigger(tenant_id, site_id, candidate)
            if page is None:
                continue
            # Status and schedule filter CANDIDACY, so an unpublished or
            # not-yet-live page simply loses and the walk continues to the next
            # candidate. No special casing, and no way for a draft to reach a
            # shopper.
            if not page.is_live_at(when):
                continue
            return Resolution(
                page=page,
                considered=considered,
                matched=candidate.key(),
                reason=f"first live page in the walk, at depth {candidate.depth}",
            )

        return Resolution(
            page=None,
            considered=considered,
            matched=None,
            reason="no configured page matched; a default page should exist",
        )
