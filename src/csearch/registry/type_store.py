"""Read and write the attribute-type ledger.

One of the two modules in registry/ allowed to speak SQL, the same arrangement as
registry/store.py. See tests/test_layering.py.
"""

from __future__ import annotations

from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.sql import func

from csearch.index.mapping import TypeConflict
from csearch.registry.type_schema import attribute_type_ledger


class AttributeTypeLedger:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def known(self, tenant_id: str) -> dict[str, str]:
        """attribute key -> its FIRST-SEEN Solr prefix."""
        stmt = select(
            attribute_type_ledger.c.attr_key, attribute_type_ledger.c.solr_prefix
        ).where(attribute_type_ledger.c.tenant_id == tenant_id)
        with self._engine.connect() as conn:
            return {row[0]: row[1] for row in conn.execute(stmt)}

    def record(
        self, tenant_id: str, resolved: dict[str, str],
        conflicts: list[TypeConflict],
    ) -> None:
        """Persist newly-seen types, then mark conflicts.

        `DO NOTHING` on the type insert is the whole point: the FIRST-SEEN prefix
        must never be overwritten, or two concurrent workers could each decide the
        type and the catalogue would split anyway.
        """
        if not resolved:
            return
        rows = [
            {"tenant_id": tenant_id, "attr_key": key, "solr_prefix": prefix}
            for key, prefix in sorted(resolved.items())
        ]
        with self._engine.begin() as conn:
            conn.execute(
                insert(attribute_type_ledger)
                .values(rows)
                .on_conflict_do_nothing(index_elements=["tenant_id", "attr_key"])
            )
            for c in conflicts:
                conn.execute(
                    attribute_type_ledger.update()
                    .where(
                        attribute_type_ledger.c.tenant_id == tenant_id,
                        attribute_type_ledger.c.attr_key == c.key,
                    )
                    .values(
                        conflict_saw=c.saw,
                        conflict_at=func.now(),
                        conflict_count=attribute_type_ledger.c.conflict_count + 1,
                    )
                )

    def report(self, tenant_id: str) -> list[dict]:
        """Every attribute this tenant has pushed, and where it disagreed."""
        stmt = select(attribute_type_ledger).where(
            attribute_type_ledger.c.tenant_id == tenant_id
        ).order_by(attribute_type_ledger.c.attr_key)
        with self._engine.connect() as conn:
            return [
                {
                    "attribute": r.attr_key,
                    "solr_field": f"{r.solr_prefix}{r.attr_key}",
                    "type": r.solr_prefix.rstrip("_").removeprefix("attr_"),
                    "first_seen_at": r.first_seen_at.isoformat()
                    if r.first_seen_at else None,
                    "conflict": None if r.conflict_saw is None else {
                        "kept": r.solr_prefix,
                        "saw": r.conflict_saw,
                        "occurrences": r.conflict_count,
                        "at": r.conflict_at.isoformat() if r.conflict_at else None,
                    },
                }
                for r in conn.execute(stmt).mappings()
            ]
