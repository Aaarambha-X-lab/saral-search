"""component -> bundles, for Lane C.

Ordered by bundle_id so a report of what was patched is stable between runs;
an unordered result makes two identical rebuilds look different.
"""

from __future__ import annotations

from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.feed.schema import bundle_dependencies


class BundleDependencyStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def link(self, tenant_id: str, component_id: str, bundle_id: str) -> None:
        stmt = (
            insert(bundle_dependencies)
            .values(tenant_id=tenant_id, component_id=component_id,
                    bundle_id=bundle_id)
            .on_conflict_do_nothing()
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def bundles_for(self, tenant_id: str, component_id: str) -> list[str]:
        stmt = (
            select(bundle_dependencies.c.bundle_id)
            .where(bundle_dependencies.c.tenant_id == tenant_id,
                   bundle_dependencies.c.component_id == component_id)
            .order_by(bundle_dependencies.c.bundle_id)
        )
        with self._engine.connect() as conn:
            return list(conn.execute(stmt).scalars())
