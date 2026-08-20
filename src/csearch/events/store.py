from datetime import UTC, datetime, timedelta

from sqlalchemy import (
    Column,
    DateTime,
    Engine,
    Index,
    Integer,
    String,
    Table,
    delete,
    func,
    select,
)

from csearch.events.model import Event
from csearch.fragments.schema import metadata

# Postgres ONLY. Behavioural events are never projected into Solr, and that is a
# design constraint rather than an omission:
#
#   Solr is a DISPOSABLE PROJECTION, rebuilt from Postgres by a blue/green
#   reindex. A subject erasure that deleted from Postgres would be silently
#   undone by the next rebuild if the data also lived in Solr -- so "we deleted
#   it" would be true for a few hours and then quietly false.
#
# When a reranker eventually needs these signals, it must consume AGGREGATES
# (per-document click-through rates), never per-subject rows.
events = Table(
    "events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String, nullable=False),
    Column("site_id", String, nullable=False),
    # The HMAC, never a raw identifier. Indexed because erasure and export are
    # both lookups by it, and a DSAR has a legal clock on it.
    Column("subject_id", String, nullable=False),
    Column("event_type", String, nullable=False),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("query", String, nullable=False, default=""),
    Column("doc_id", String, nullable=False, default=""),
    Column("position", Integer),
    # Join key to query_impressions. See events/model.py for why it is
    # nullable.
    Column("query_id", String),
)

Index("ix_events_subject", events.c.tenant_id, events.c.subject_id)
Index("ix_events_doc", events.c.tenant_id, events.c.doc_id, events.c.event_type)
# The training extractor joins clicks to impressions on this.
Index("ix_events_query", events.c.tenant_id, events.c.query_id)


class PostgresEventStore:
    """Behavioural events, and the subject-rights operations over them."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        """Exposed so EventService can build a SubjectLedger over the SAME
        database. Reaching through `_engine` would work and would also mean the
        ledger could silently end up on a different connection from the events
        it is supposed to key -- which no test would catch, because both would
        be valid engines."""
        return self._engine

    def record(self, event: Event) -> bool:
        """Append one event. Never raises.

        Telemetry, like query_log and unlike audit_log: a shopper's interaction
        must not fail because an analytics table is unavailable. The boolean lets
        a test tell "wrote nothing" from "wrote something", which a swallowed
        exception would hide.
        """
        try:
            with self._engine.begin() as conn:
                conn.execute(
                    events.insert().values(
                        tenant_id=event.tenant_id,
                        site_id=event.site_id,
                        subject_id=event.subject_id,
                        event_type=event.event_type.value,
                        at=event.at,
                        query=event.query,
                        doc_id=event.doc_id,
                        position=event.position,
                        query_id=event.query_id,
                    )
                )
            return True
        except Exception:
            return False

    # --- subject rights ------------------------------------------------------

    def export_subject(self, tenant_id: str, subject_id: str) -> list[dict]:
        """Everything held about one person, machine-readable.

        GDPR Art. 15 / DPDP access. Returns rows rather than a file so the
        caller decides the format -- a customer's DSAR tooling has its own.
        """
        stmt = (
            select(events)
            .where(events.c.tenant_id == tenant_id, events.c.subject_id == subject_id)
            .order_by(events.c.at)
        )
        with self._engine.connect() as conn:
            return [
                {k: (v.isoformat() if isinstance(v, datetime) else v)
                 for k, v in row.items() if k != "id"}
                for row in conn.execute(stmt).mappings()
            ]

    def erase_subject(self, tenant_id: str, subject_id: str) -> int:
        """Delete everything about one person. Returns the row count.

        A real DELETE, not a soft flag. "Erased" that leaves the data readable is
        the finding an auditor writes up, and a soft-deleted row is still
        personal data under every regime that has an opinion.

        Tenant-scoped, so one customer's erasure cannot reach another's data --
        the same boundary as everything else here.
        """
        stmt = delete(events).where(
            events.c.tenant_id == tenant_id, events.c.subject_id == subject_id
        )
        with self._engine.begin() as conn:
            return conn.execute(stmt).rowcount

    def purge_older_than(self, days: int) -> int:
        """Retention, enforced. An unenforced policy is a sentence, not a
        control."""
        cutoff = datetime.now(UTC) - timedelta(days=days)
        with self._engine.begin() as conn:
            return conn.execute(delete(events).where(events.c.at < cutoff)).rowcount

    # --- what the data is FOR ------------------------------------------------

    def click_through_rates(self, tenant_id: str, since: datetime) -> list[dict]:
        """Per-document impressions, clicks and CTR.

        AGGREGATE, deliberately: this is the shape a reranker may consume, and it
        carries no subject_id at all. Anything learning from behaviour should
        read this rather than the raw table, so a model can never memorise an
        individual.
        """
        impressions = func.count().filter(events.c.event_type == "impression")
        clicks = func.count().filter(events.c.event_type == "click")
        stmt = (
            select(
                events.c.doc_id,
                impressions.label("impressions"),
                clicks.label("clicks"),
            )
            .where(
                events.c.tenant_id == tenant_id,
                events.c.at >= since,
                events.c.doc_id != "",
            )
            .group_by(events.c.doc_id)
            .order_by(clicks.desc())
        )
        with self._engine.connect() as conn:
            rows = [dict(r) for r in conn.execute(stmt).mappings()]
        for row in rows:
            shown = row["impressions"]
            row["ctr"] = (row["clicks"] / shown) if shown else 0.0
        return rows


__all__ = ["PostgresEventStore", "events"]
