import enum
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from csearch.experience.trigger import PageTrigger


class BannerCartridge(BaseModel):
    """A promotional banner placed in a zone.

    `type` is a Literal with a default rather than a plain string: it makes the
    class self-describing when dumped to JSONB, and it is what the registry
    dispatches on when the payload is read back.
    """

    type: Literal["banner"] = "banner"
    headline: str = Field(min_length=1)
    image_url: str | None = None
    cta_url: str | None = None
    cta_label: str | None = None


class RichTextCartridge(BaseModel):
    type: Literal["rich_text"] = "rich_text"
    html: str = Field(min_length=1)


class ProductCarouselCartridge(BaseModel):
    """A hand-picked strip of products.

    `min_length=1` is deliberate. An empty carousel renders an empty box, which
    looks like a styling bug rather than a merchandising mistake, so nobody
    reports it. Failing at write time puts the error in front of the person who
    caused it.
    """

    type: Literal["product_carousel"] = "product_carousel"
    title: str = Field(min_length=1)
    doc_ids: list[str] = Field(min_length=1)


class PageStatus(enum.StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class Page(BaseModel):
    """An authored page, selected by its trigger.

    There is NO separate page_id: the trigger IS the identity. Two pages with
    the same trigger would make resolution ambiguous, so the store's primary key
    forbids them from existing.

    Widgets are plain dicts, not typed instances, so a page round-trips through
    JSONB unchanged and this module stays free of any registry import. They are
    still checked -- by `registry.validate_page` at every boundary that writes
    one -- so "stored as a dict" never means "unchecked".

    Status defaults to DRAFT. Saving a page must never publish it; publishing is
    a deliberate act, and this is the whole of "draft state" for now.

    Status and schedule are filters on CANDIDACY, applied before resolution
    (design §2.6). A page that is not live simply does not take part in the
    walk, so the next-deepest candidate wins with no special casing -- and a
    draft can never reach a shopper.

    Order WITHIN a zone is the merchandiser's intent and is preserved. Order
    ACROSS zones is decided by _ZONE_ORDER in PresentStage.
    """

    tenant_id: str
    site_id: str
    trigger: PageTrigger
    zones: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    status: PageStatus = PageStatus.DRAFT
    start_time: datetime | None = None
    end_time: datetime | None = None

    @property
    def page_id(self) -> str:
        return self.trigger.key()

    def is_live_at(self, when: datetime) -> bool:
        """Active, and inside its schedule. Bounds are inclusive; absent bounds
        are open-ended."""
        if self.status is not PageStatus.ACTIVE:
            return False
        if self.start_time is not None and when < self.start_time:
            return False
        if self.end_time is not None and when > self.end_time:
            return False
        return True
