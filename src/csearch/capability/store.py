"""The only module in capability/ allowed to speak SQL.

The same arrangement as rules/store.py and experience/store.py: tests/test_layering.py
forbids sqlalchemy across this package and exempts exactly this file and schema.py,
which is what makes "the resolver knows nothing about storage" a checked statement
rather than a hope.
"""

from __future__ import annotations

from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.capability.resolve import PipelineKey
from csearch.capability.schema import tenant_capability, tenant_privacy_ack


class TenantCapabilityStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def enabled_for(self, key: PipelineKey) -> set[str]:
        """🔴 ABSENT means OFF. A tenant with no rows gets NOTHING.

        Defaulting to ON would enable the optional tier -- including behavioural
        capture -- on every existing tenant the moment this shipped.
        """
        stmt = select(tenant_capability.c.name).where(
            tenant_capability.c.tenant_id == key.tenant_id,
            tenant_capability.c.pipeline == key.pipeline,
            tenant_capability.c.enabled.is_(True),
        )
        with self._engine.connect() as conn:
            return {row[0] for row in conn.execute(stmt)}

    def set(self, key: PipelineKey, name: str, enabled: bool, *, actor: str) -> None:
        """`actor` is keyword-only and has NO default -- "we could not determine
        who" must never look like a real actor."""
        stmt = insert(tenant_capability).values(
            tenant_id=key.tenant_id,
            pipeline=key.pipeline,
            name=name,
            enabled=enabled,
            updated_by=actor,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["tenant_id", "pipeline", "name"],
            set_={"enabled": enabled, "updated_by": actor},
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def privacy_acked(self, tenant_id: str) -> set[str]:
        """Which privacy-sensitive capabilities this tenant has acknowledged.

        Deliberately keyed on tenant ALONE, not on pipeline: a DPIA is a decision
        about an organisation's data, not about one search surface. Acknowledging it
        for `b2b` and not for `default` would be meaningless.
        """
        stmt = select(tenant_privacy_ack.c.capability).where(
            tenant_privacy_ack.c.tenant_id == tenant_id
        )
        with self._engine.connect() as conn:
            return {row[0] for row in conn.execute(stmt)}

    def acknowledge(self, tenant_id: str, capability: str, *, actor: str) -> None:
        stmt = insert(tenant_privacy_ack).values(
            tenant_id=tenant_id, capability=capability, acknowledged_by=actor
        )
        stmt = stmt.on_conflict_do_nothing(
            index_elements=["tenant_id", "capability"]
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)
