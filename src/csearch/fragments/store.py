from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.fragments.schema import fragments
from csearch.model.enums import Domain


class UnknownDomainError(ValueError):
    """A stored fragment has a domain this build does not recognise."""


@dataclass
class Fragment:
    tenant_id: str
    resolution_key: str
    source_id: str
    domain: Domain
    payload: dict[str, Any]
    source_version: int
    content_hash: str | None = None


class FragmentStore:
    """Source of truth. Solr is a disposable projection of this."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def put(self, frag: Fragment) -> bool:
        """Insert or update. Returns False if rejected by the monotonic guard.

        Each call is its own committed transaction. Callers needing multi-fragment
        atomicity (e.g. catalog + price from one feed batch) must coordinate that
        themselves — this method does not accept an external Connection.
        """
        stmt = (
            insert(fragments)
            .values(
                tenant_id=frag.tenant_id,
                resolution_key=frag.resolution_key,
                source_id=frag.source_id,
                domain=frag.domain.value,
                payload=frag.payload,
                source_version=frag.source_version,
                content_hash=frag.content_hash,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "resolution_key", "source_id", "domain"],
                set_={
                    "payload": frag.payload,
                    "source_version": frag.source_version,
                    "content_hash": frag.content_hash,
                },
                # THE MONOTONIC GUARD — stale events are silently dropped
                where=fragments.c.source_version < frag.source_version,
            )
            # NOTE: cursor.rowcount is unusable here. SQLAlchemy's psycopg3
            # dialect attaches an implicit RETURNING clause to this INSERT
            # (to populate server-generated defaults, e.g. received_at), and
            # once RETURNING is present, CursorResult.rowcount comes back -1
            # unconditionally on this driver/dialect combo — verified against
            # live Postgres 17 for the insert, accepted-update, and
            # rejected-update cases alike. Checking for a returned row is the
            # reliable substitute for "did this write take effect".
            .returning(fragments.c.source_version)
        )
        with self._engine.begin() as conn:
            result = conn.execute(stmt)
            return result.first() is not None

    def get(
        self, tenant_id: str, resolution_key: str, source_id: str, domain: Domain
    ) -> Fragment | None:
        stmt = select(fragments).where(
            fragments.c.tenant_id == tenant_id,
            fragments.c.resolution_key == resolution_key,
            fragments.c.source_id == source_id,
            fragments.c.domain == domain.value,
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()
        return self._to_fragment(row) if row else None

    def fragments_for_record(self, tenant_id: str, resolution_key: str) -> list[Fragment]:
        """Returns all domain fragments for one record, deterministically ordered.

        The ORDER BY is load-bearing, not cosmetic: Assembler tie-breaks equally
        ranked sources by taking the first match, so an unordered read would let
        two rebuilds from identical fragments produce different documents.
        """
        stmt = (
            select(fragments)
            .where(
                fragments.c.tenant_id == tenant_id,
                fragments.c.resolution_key == resolution_key,
            )
            .order_by(fragments.c.domain, fragments.c.source_id)
        )
        with self._engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        return [self._to_fragment(r) for r in rows]

    @staticmethod
    def _to_fragment(row: Mapping[str, Any]) -> Fragment:
        raw_domain = row["domain"]
        try:
            domain = Domain(raw_domain)
        except ValueError as exc:
            raise UnknownDomainError(
                f"fragment {row['tenant_id']}/{row['resolution_key']}"
                f"/{row['source_id']} has unknown domain {raw_domain!r}; "
                "written by a newer build?"
            ) from exc
        return Fragment(
            tenant_id=row["tenant_id"],
            resolution_key=row["resolution_key"],
            source_id=row["source_id"],
            domain=domain,
            payload=row["payload"],
            source_version=row["source_version"],
            content_hash=row["content_hash"],
        )

    def resolution_keys(self, tenant_id: str) -> list[str]:
        """Every record this tenant has, sorted.

        Needed by reindex: without it there is no way to enumerate a catalogue,
        which is why blue/green rebuild had no caller outside the test suite.
        Sorted so two rebuilds visit records in the same order -- an unordered
        walk makes a partial failure impossible to reason about.
        """
        stmt = (
            select(fragments.c.resolution_key)
            .where(fragments.c.tenant_id == tenant_id)
            .distinct()
            .order_by(fragments.c.resolution_key)
        )
        with self._engine.connect() as conn:
            return [r[0] for r in conn.execute(stmt)]
