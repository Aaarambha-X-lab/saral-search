from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.rules.model import Rule, SynonymSet
from csearch.rules.schema import rules, synonyms


class RuleStore:
    """Merchandiser rules. Postgres is the source of truth.

    Nothing is cached here on purpose: a merchandiser expects a pin to take
    effect on the next query, not on the next deploy. When this becomes a
    latency problem, cache with an explicit TTL and say what the TTL is --
    do not let staleness arrive by accident.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def put(self, rule: Rule) -> None:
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
            conn.execute(stmt)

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


class SynonymStore:
    """Merchandiser-managed synonym sets.

    Shares the store pattern with RuleStore for the same reason: a synonym edit
    must take effect on the next query, not on the next reindex. That is the
    whole argument for query-side expansion (see rules/synonyms.py).
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def put(self, syn: SynonymSet) -> None:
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
            conn.execute(stmt)

    def list_active(self, tenant_id: str) -> list[SynonymSet]:
        stmt = (
            select(synonyms.c.payload)
            .where(synonyms.c.tenant_id == tenant_id, synonyms.c.enabled.is_(True))
            .order_by(synonyms.c.set_id)
        )
        with self._engine.connect() as conn:
            return [SynonymSet.model_validate(r[0]) for r in conn.execute(stmt)]
