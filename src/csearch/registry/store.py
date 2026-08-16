from sqlalchemy import Engine, delete, select
from sqlalchemy.dialects.postgresql import insert

from csearch.audit.log import NullAuditLog, record_change
from csearch.audit.model import Actor
from csearch.registry.model import AttributeDef, AttributePolicy
from csearch.registry.schema import attribute_registry


class AttributeRegistryStore:
    """Attribute definitions. Postgres is the source of truth.

    Uncached, for the same reason RuleStore is uncached: a merchandiser expects
    marking an attribute non-facetable to take effect on the next query, not on
    the next deploy. When that becomes a latency problem, cache with an explicit
    TTL and say what the TTL is -- do not let staleness arrive by accident.
    """

    def __init__(self, engine: Engine, audit=None) -> None:
        self._engine = engine
        # Audits inside this store's own transaction. A separate connection
        # would leave records of changes that rolled back.
        self._audit = audit or NullAuditLog()

    def put(self, definition: AttributeDef, actor: Actor | None = None) -> None:
        payload = definition.model_dump(mode="json")
        # Read before writing so the audit row records what changed, not just
        # what it became. An audit trail without a `before` cannot answer "who
        # turned this facet off".
        existing = self.get(definition.tenant_id, definition.key)
        before = existing.model_dump(mode="json") if existing else None
        stmt = (
            insert(attribute_registry)
            .values(
                tenant_id=definition.tenant_id,
                key=definition.key,
                payload=payload,
                enabled=definition.enabled,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "key"],
                set_={"payload": payload, "enabled": definition.enabled},
            )
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)
            record_change(
                self._audit, conn, actor=actor,
                tenant_id=definition.tenant_id,
                object_type="attribute", object_id=definition.key,
                before=before, after=payload,
            )

    def get(self, tenant_id: str, key: str) -> AttributeDef | None:
        stmt = select(attribute_registry.c.payload).where(
            attribute_registry.c.tenant_id == tenant_id,
            attribute_registry.c.key == key,
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).scalar()
        return AttributeDef.model_validate(row) if row else None

    def list_all(self, tenant_id: str) -> list[AttributeDef]:
        # Filtered by tenant in SQL, not after. Removing this filter is exactly
        # the defect tests/test_tenant_scoping.py exists to catch: the route
        # tests could not see it, because the workbench uses an in-memory repo.
        stmt = (
            select(attribute_registry.c.payload)
            .where(attribute_registry.c.tenant_id == tenant_id)
            .order_by(attribute_registry.c.key)
        )
        with self._engine.connect() as conn:
            return [AttributeDef.model_validate(r) for r in conn.execute(stmt).scalars()]

    def delete(self, tenant_id: str, key: str, actor: Actor | None = None) -> None:
        existing = self.get(tenant_id, key)
        before = existing.model_dump(mode="json") if existing else None
        stmt = delete(attribute_registry).where(
            attribute_registry.c.tenant_id == tenant_id,
            attribute_registry.c.key == key,
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)
            record_change(
                self._audit, conn, actor=actor, tenant_id=tenant_id,
                object_type="attribute", object_id=key,
                before=before, after=None,
            )

    def policy_for(self, tenant_id: str, product_type: str | None = None,
                   category_paths: list[str] | None = None) -> AttributePolicy:
        """Lane A step 8: resolve the registry down to THIS product's policy."""
        return AttributePolicy(definitions={
            d.key: d
            for d in self.list_all(tenant_id)
            if d.applies_to(product_type, category_paths)
        })
