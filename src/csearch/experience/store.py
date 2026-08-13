from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.experience.model import Page
from csearch.experience.schema import pages
from csearch.experience.trigger import PageTrigger


class PostgresPageStore:
    """A PageRepository backed by Postgres.

    Named for its backing store rather than as "the" PageStore, because the
    Protocol expects a second implementation and a name that claims to be the
    only one ages badly.

    Uncached, for the same reason as RuleStore: a merchandiser expects a page
    edit to take effect on the next query, not on the next deploy. When this
    becomes a latency problem, cache with an explicit TTL and say what the TTL
    is -- do not let staleness arrive by accident.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def put(self, page: Page) -> None:
        payload = page.model_dump(mode="json")
        stmt = (
            insert(pages)
            .values(
                tenant_id=page.tenant_id,
                site_id=page.site_id,
                trigger_key=page.trigger.key(),
                payload=payload,
                status=page.status.value,
                start_time=page.start_time,
                end_time=page.end_time,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "site_id", "trigger_key"],
                set_={
                    "payload": payload,
                    "status": page.status.value,
                    "start_time": page.start_time,
                    "end_time": page.end_time,
                },
            )
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def get_by_trigger(
        self, tenant_id: str, site_id: str, trigger: PageTrigger
    ) -> Page | None:
        stmt = select(pages.c.payload).where(
            pages.c.tenant_id == tenant_id,
            pages.c.site_id == site_id,
            pages.c.trigger_key == trigger.key(),
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).first()
        return Page.model_validate(row[0]) if row else None

    def list_active(self, tenant_id: str, site_id: str) -> list[Page]:
        """Enabled pages, ordered by id so two requests never disagree.

        This is what the QUERY PIPELINE calls. It must never widen to include
        drafts: a pipeline that started seeing them would serve unpublished
        pages to shoppers. The workbench wants `list_all` instead.
        """
        stmt = (
            select(pages.c.payload)
            .where(
                pages.c.tenant_id == tenant_id,
                pages.c.site_id == site_id,
                pages.c.status == "active",
            )
            .order_by(pages.c.trigger_key)
        )
        with self._engine.connect() as conn:
            return [Page.model_validate(r[0]) for r in conn.execute(stmt)]

    def list_all(self, tenant_id: str, site_id: str) -> list[Page]:
        """EVERY page, whatever its status. For the WORKBENCH only.

        A separate method rather than a flag on list_active, deliberately. A
        boolean argument would put "should this caller see drafts?" at every call
        site, and the one call site that gets it wrong is the query pipeline
        showing an unpublished page to a shopper.

        The tree needs this because 'configured but never published' is one of
        the two states it exists to make visible.
        """
        stmt = (
            select(pages.c.payload)
            .where(pages.c.tenant_id == tenant_id, pages.c.site_id == site_id)
            .order_by(pages.c.trigger_key)
        )
        with self._engine.connect() as conn:
            return [Page.model_validate(r[0]) for r in conn.execute(stmt)]

    def delete(self, tenant_id: str, site_id: str, trigger: PageTrigger) -> None:
        """Hard delete, and idempotent.

        Unlike a RULE, which is disabled rather than deleted so an audit trail
        of what was live survives, a page HAS a status: archiving one is
        `status=archived`, which the resolver already skips. So a caller reaching
        for delete has genuinely finished with it, and leaving a tombstone would
        only make the trigger key unavailable for a page that replaces it.
        """
        stmt = pages.delete().where(
            pages.c.tenant_id == tenant_id,
            pages.c.site_id == site_id,
            pages.c.trigger_key == trigger.key(),
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)
