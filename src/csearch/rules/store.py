from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.audit.log import NullAuditLog, record_change
from csearch.audit.model import Actor
from csearch.rules.model import Rule, SynonymSet
from csearch.rules.schema import rules, synonyms


class RuleStore:
    """Merchandiser rules. Postgres is the source of truth.

    Nothing is cached here on purpose: a merchandiser expects a pin to take
    effect on the next query, not on the next deploy. When this becomes a
    latency problem, cache with an explicit TTL and say what the TTL is --
    do not let staleness arrive by accident.
    """

    def __init__(self, engine: Engine, audit=None) -> None:
        self._engine = engine
        # Writes its audit row inside this store's own transaction -- see
        # PostgresAuditLog. A separate connection would leave records of changes
        # that rolled back.
        self._audit = audit or NullAuditLog()

    def put(self, rule: Rule, actor: Actor | None = None) -> None:
        payload = rule.model_dump(mode="json")
        stmt = (
            insert(rules)
            .values(
                tenant_id=rule.tenant_id,
                rule_id=rule.rule_id,
                payload=payload,
                priority=rule.priority,
                enabled=rule.enabled,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "rule_id"],
                set_={
                    "payload": payload,
                    "priority": rule.priority,
                    "enabled": rule.enabled,
                },
            )
        )
        with self._engine.begin() as conn:
            # Read inside the transaction, so `before` is what this write
            # actually replaced.
            row = conn.execute(
                select(rules.c.payload).where(
                    rules.c.tenant_id == rule.tenant_id, rules.c.rule_id == rule.rule_id
                )
            ).first()
            conn.execute(stmt)
            record_change(
                self._audit, conn, actor=actor, tenant_id=rule.tenant_id,
                object_type="rule", object_id=rule.rule_id,
                before=row[0] if row else None, after=payload,
                # A disable arrives here as an ordinary update, so the note is
                # what makes "who turned this off" findable in the trail.
                note="disabled" if not rule.enabled else "",
            )

    def get(self, tenant_id: str, rule_id: str) -> Rule | None:
        stmt = select(rules.c.payload).where(
            rules.c.tenant_id == tenant_id, rules.c.rule_id == rule_id
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).first()
        return Rule.model_validate(row[0]) if row else None

    def list_active(self, tenant_id: str) -> list[Rule]:
        """Enabled rules, lowest priority number first.

        Ordering is the store's job so the engine never re-sorts and never
        disagrees with itself. `rule_id` breaks ties, because two rules at the
        same priority must not swap order between requests -- a pin that moves
        depending on row order is the kind of bug nobody can reproduce.
        """
        stmt = (
            select(rules.c.payload)
            .where(rules.c.tenant_id == tenant_id, rules.c.enabled.is_(True))
            .order_by(rules.c.priority, rules.c.rule_id)
        )
        with self._engine.connect() as conn:
            return [Rule.model_validate(r[0]) for r in conn.execute(stmt)]

    def rollback(self, tenant_id: str, rule_id: str, actor: Actor) -> Rule:
        """Restore `rule_id` to the `before` snapshot of its most recent mutation.

        Uses the atomic `audit_log` trail directly (R29–R32) and records the
        rollback itself as an audited mutation in the same transaction.
        """
        entries = self._audit.history(
            tenant_id=tenant_id, object_type="rule", object_id=rule_id, limit=20
        )
        target_snapshot = next(
            (ev.before for ev in entries if ev.before is not None), None
        )
        if target_snapshot is None:
            raise LookupError(
                f"no previous revision with a 'before' snapshot for rule {rule_id!r}"
            )
        restored = Rule.model_validate({**target_snapshot, "tenant_id": tenant_id})
        payload = restored.model_dump(mode="json")
        stmt = (
            insert(rules)
            .values(
                tenant_id=tenant_id,
                rule_id=restored.rule_id,
                payload=payload,
                priority=restored.priority,
                enabled=restored.enabled,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "rule_id"],
                set_={
                    "payload": payload,
                    "priority": restored.priority,
                    "enabled": restored.enabled,
                },
            )
        )
        with self._engine.begin() as conn:
            current_row = conn.execute(
                select(rules.c.payload).where(
                    rules.c.tenant_id == tenant_id, rules.c.rule_id == rule_id
                )
            ).first()
            conn.execute(stmt)
            record_change(
                self._audit,
                conn,
                actor=actor,
                tenant_id=tenant_id,
                object_type="rule",
                object_id=rule_id,
                before=current_row[0] if current_row else None,
                after=payload,
                note="rollback",
            )
        return restored


class SynonymStore:
    """Merchandiser-managed synonym sets.

    Shares the store pattern with RuleStore for the same reason: a synonym edit
    must take effect on the next query, not on the next reindex. That is the
    whole argument for query-side expansion (see rules/synonyms.py).
    """

    def __init__(self, engine: Engine, audit=None) -> None:
        self._engine = engine
        self._audit = audit or NullAuditLog()

    def put(self, syn: SynonymSet, actor: Actor | None = None) -> None:
        payload = syn.model_dump(mode="json")
        stmt = (
            insert(synonyms)
            .values(
                tenant_id=syn.tenant_id,
                set_id=syn.set_id,
                payload=payload,
                enabled=syn.enabled,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "set_id"],
                set_={"payload": payload, "enabled": syn.enabled},
            )
        )
        with self._engine.begin() as conn:
            row = conn.execute(
                select(synonyms.c.payload).where(
                    synonyms.c.tenant_id == syn.tenant_id, synonyms.c.set_id == syn.set_id
                )
            ).first()
            conn.execute(stmt)
            record_change(
                self._audit, conn, actor=actor, tenant_id=syn.tenant_id,
                object_type="synonym_set", object_id=syn.set_id,
                before=row[0] if row else None, after=payload,
                note="disabled" if not syn.enabled else "",
            )

    def list_active(self, tenant_id: str) -> list[SynonymSet]:
        """Enabled sets. What the QUERY PIPELINE calls.

        Must never widen to include disabled ones: a merchandiser who turned a
        synonym off expects it to stop expanding queries immediately.
        """
        stmt = (
            select(synonyms.c.payload)
            .where(synonyms.c.tenant_id == tenant_id, synonyms.c.enabled.is_(True))
            .order_by(synonyms.c.set_id)
        )
        with self._engine.connect() as conn:
            return [SynonymSet.model_validate(r[0]) for r in conn.execute(stmt)]

    def list_all(self, tenant_id: str) -> list[SynonymSet]:
        """EVERY set, enabled or not. For the WORKBENCH only.

        A separate method rather than a flag, the same arrangement as
        PostgresPageStore: a boolean argument puts "should this caller see
        disabled ones?" at every call site, and the site that gets it wrong
        silently expands queries a merchandiser had switched off.

        The editor needs this because a disabled set is invisible to
        list_active, so there would be no way to find it and turn it back on.
        """
        stmt = (
            select(synonyms.c.payload)
            .where(synonyms.c.tenant_id == tenant_id)
            .order_by(synonyms.c.set_id)
        )
        with self._engine.connect() as conn:
            return [SynonymSet.model_validate(r[0]) for r in conn.execute(stmt)]

    def get(self, tenant_id: str, set_id: str) -> SynonymSet | None:
        stmt = select(synonyms.c.payload).where(
            synonyms.c.tenant_id == tenant_id, synonyms.c.set_id == set_id
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).first()
        return SynonymSet.model_validate(row[0]) if row else None
