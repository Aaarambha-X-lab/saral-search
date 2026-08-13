from datetime import UTC, datetime

from sqlalchemy import Connection, Engine, select

from csearch.audit.model import AuditEvent
from csearch.audit.schema import audit_log


class PostgresAuditLog:
    """The audit trail.

    `record` takes a CONNECTION rather than opening its own. That is the whole
    design: the audit row is written inside the same transaction as the change
    it describes, so the two commit or roll back together.

    Written any other way, a crash between them produces one of two lies -- a
    change nobody made, or a record of a change that never happened -- and an
    auditor cannot tell which log entries to trust. "Best effort" is not a
    property an audit trail may have.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def record(self, conn: Connection, event: AuditEvent) -> None:
        """Append one event, using the CALLER's transaction."""
        conn.execute(audit_log.insert().values(**event.model_dump(mode="json")))

    def history(
        self,
        tenant_id: str,
        object_type: str | None = None,
        object_id: str | None = None,
        actor_id: str | None = None,
        limit: int = 100,
    ) -> list[AuditEvent]:
        """Read the trail. Newest first -- the last change is what someone is
        usually asking about."""
        stmt = select(audit_log).where(audit_log.c.tenant_id == tenant_id)
        if object_type is not None:
            stmt = stmt.where(audit_log.c.object_type == object_type)
        if object_id is not None:
            stmt = stmt.where(audit_log.c.object_id == object_id)
        if actor_id is not None:
            stmt = stmt.where(audit_log.c.actor_id == actor_id)
        stmt = stmt.order_by(audit_log.c.at.desc(), audit_log.c.id.desc()).limit(limit)
        with self._engine.connect() as conn:
            return [
                AuditEvent.model_validate({k: v for k, v in row.items() if k != "id"})
                for row in conn.execute(stmt).mappings()
            ]


class NullAuditLog:
    """Records nothing.

    Exists so a store can be constructed without an audit sink in tests that are
    not about auditing -- NOT as a production default. The composition root
    always wires the real one; see tests/audit/test_append_only.py, which fails
    if this is ever what api/deps.py hands to a store.
    """

    def record(self, conn, event: AuditEvent) -> None:
        return None

    def history(self, *args, **kwargs) -> list[AuditEvent]:
        return []


def now() -> datetime:
    return datetime.now(UTC)
