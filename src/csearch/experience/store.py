from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.audit.log import NullAuditLog, now
from csearch.audit.model import Action, Actor, AuditEvent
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

    def __init__(self, engine: Engine, audit=None) -> None:
        self._engine = engine
        # The audit sink writes INSIDE this store's transaction, which is the
        # only way a change and its record commit together.
        self._audit = audit or NullAuditLog()

    def put(self, page: Page, actor: Actor | None = None) -> None:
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
            # Read the previous state INSIDE the transaction, so "before" is
            # what this write actually replaced rather than whatever happened to
            # be there a moment earlier.
            before = self._payload_of(conn, page.tenant_id, page.site_id, page.trigger.key())
            conn.execute(stmt)
            if actor is not None:
                self._audit.record(
                    conn,
                    AuditEvent.of(
                        actor=actor,
                        tenant_id=page.tenant_id,
                        action=Action.UPDATE if before else Action.CREATE,
                        object_type="page",
                        object_id=page.trigger.key(),
                        at=now(),
                        before=before,
                        after=payload,
                        note=f"site={page.site_id}",
                    ),
                )

    @staticmethod
    def _payload_of(conn, tenant_id: str, site_id: str, trigger_key: str) -> dict | None:
        row = conn.execute(
            select(pages.c.payload).where(
                pages.c.tenant_id == tenant_id,
                pages.c.site_id == site_id,
                pages.c.trigger_key == trigger_key,
            )
        ).first()
        return row[0] if row else None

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

    def delete(
        self, tenant_id: str, site_id: str, trigger: PageTrigger, actor: Actor | None = None
    ) -> None:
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
            before = self._payload_of(conn, tenant_id, site_id, trigger.key())
            conn.execute(stmt)
            # Only when something was actually removed: a delete of a page that
            # was never there is not an event, and logging it would fill the
            # trail with noise that hides the real deletions.
            if actor is not None and before is not None:
                self._audit.record(
                    conn,
                    AuditEvent.of(
                        actor=actor,
                        tenant_id=tenant_id,
                        action=Action.DELETE,
                        object_type="page",
                        object_id=trigger.key(),
                        at=now(),
                        before=before,
                        note=f"site={site_id}",
                    ),
                )
