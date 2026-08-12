from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import delete, func, insert, select

from csearch.fragments.assembler import Assembler
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.schema import orphans
from csearch.fragments.store import Fragment, FragmentStore
from csearch.model.document import CPD
from csearch.model.enums import Domain


class UnknownSourceError(ValueError):
    """A feed named a source that is not in the tenant's precedence config.

    Refused rather than accepted, because an unconfigured source ranks below
    every configured one: it would lose every tie, its data would never appear,
    and the feed would report success the whole time.
    """


class IngestReport(BaseModel):
    batch_id: str
    accepted: int = 0
    # Reported, never inferred from silence. A source replaying an old export
    # would otherwise see "accepted" and believe it had updated everything while
    # the monotonic guard discarded the lot.
    dropped_stale: int = 0
    orphaned: int = 0
    replayed_orphans: int = 0
    projected: int = 0
    rejected: list[dict[str, str]] = Field(default_factory=list)


class IngestService:
    """Feed ingestion: claims in, canonical documents out.

    Accept and project are separate steps on purpose. A claim is durable in
    Postgres before anything is sent to Solr, because Postgres is the source of
    truth and Solr is a disposable projection -- a Solr outage must not reject a
    valid feed.
    """

    def __init__(
        self,
        store: FragmentStore,
        adapter,
        collection: str,
        precedence: PrecedenceConfig,
        enrichers: list | None = None,
    ) -> None:
        self._store = store
        self._engine = store._engine
        self._adapter = adapter
        self._collection = collection
        self._precedence = precedence
        self._assembler = Assembler(precedence)
        self._enrichers = enrichers or []
        self._reports: dict[str, IngestReport] = {}

    # ---------- ingestion ----------

    def ingest(
        self,
        tenant_id: str,
        source_id: str,
        domain: Domain,
        batch_id: str,
        records: list[dict[str, Any]],
    ) -> IngestReport:
        if self._precedence.rank(domain, source_id) > len(
            self._precedence.order.get(domain, [])
        ):
            raise UnknownSourceError(
                f"source {source_id!r} is not configured for domain {domain.value!r}; "
                "it would rank below every configured source and silently never win"
            )

        report = IngestReport(batch_id=batch_id)
        touched: set[str] = set()

        for record in records:
            key = record.get("resolution_key")
            try:
                version = int(record["source_version"])
                payload = record["payload"]
                if not isinstance(payload, dict) or not payload:
                    raise ValueError("payload must be a non-empty object")
                if domain is Domain.CATALOG:
                    # Validate here, at write time. A catalog fragment that
                    # cannot assemble would otherwise fail later, during a
                    # projection nobody is watching, with no clue which feed
                    # produced it.
                    self._validate_catalog(payload)
            except (KeyError, TypeError, ValueError) as exc:
                # Per RECORD, not per batch: one bad row must not lose the
                # good rows sitting next to it in the same push.
                report.rejected.append({"resolution_key": str(key), "reason": str(exc)})
                continue

            fragment = Fragment(
                tenant_id=tenant_id,
                resolution_key=key,
                source_id=source_id,
                domain=domain,
                payload=payload,
                source_version=version,
            )

            if domain is not Domain.CATALOG and not self._has_catalog(tenant_id, key):
                # Out-of-order arrival is normal during backfill. Dropping this
                # is data loss; failing the batch makes backfill impossible.
                self._park_orphan(fragment)
                report.orphaned += 1
                continue

            if self._store.put(fragment):
                report.accepted += 1
                touched.add(key)
            else:
                report.dropped_stale += 1

            if domain is Domain.CATALOG:
                report.replayed_orphans += self._replay_orphans(tenant_id, key)

        report.projected = self._project(tenant_id, sorted(touched))
        self._reports[batch_id] = report
        return report

    @staticmethod
    def _validate_catalog(payload: dict) -> None:
        missing = {"record_type", "product_id", "sku", "title"} - set(payload)
        if missing:
            raise ValueError(f"catalog payload missing {sorted(missing)}")

    def _has_catalog(self, tenant_id: str, key: str) -> bool:
        return any(
            f.domain is Domain.CATALOG
            for f in self._store.fragments_for_record(tenant_id, key)
        )

    # ---------- orphans ----------

    def _park_orphan(self, fragment: Fragment) -> None:
        stmt = insert(orphans).values(
            tenant_id=fragment.tenant_id,
            resolution_key=fragment.resolution_key,
            source_id=fragment.source_id,
            domain=fragment.domain.value,
            payload=fragment.payload,
            source_version=fragment.source_version,
        )
        with self._engine.begin() as conn:
            conn.execute(stmt.on_conflict_do_update(
                index_elements=["tenant_id", "resolution_key", "source_id", "domain"],
                set_={"payload": fragment.payload,
                      "source_version": fragment.source_version},
            ) if hasattr(stmt, "on_conflict_do_update") else stmt)

    def _replay_orphans(self, tenant_id: str, key: str) -> int:
        """Move parked fragments into the store now their catalog has arrived."""
        sel = select(orphans).where(
            orphans.c.tenant_id == tenant_id, orphans.c.resolution_key == key
        )
        with self._engine.connect() as conn:
            rows = conn.execute(sel).mappings().all()
        if not rows:
            return 0
        for row in rows:
            self._store.put(
                Fragment(
                    tenant_id=row["tenant_id"],
                    resolution_key=row["resolution_key"],
                    source_id=row["source_id"],
                    domain=Domain(row["domain"]),
                    payload=row["payload"],
                    source_version=row["source_version"],
                )
            )
        with self._engine.begin() as conn:
            conn.execute(
                delete(orphans).where(
                    orphans.c.tenant_id == tenant_id, orphans.c.resolution_key == key
                )
            )
        return len(rows)

    def orphan_count(self, tenant_id: str) -> int:
        """A HEALTH metric, not a debug table.

        A permanently growing count means two sources use different resolution
        keys for the same product. Their feeds will never meet, every search
        will show a product missing its price, and nothing raises an error.
        """
        with self._engine.connect() as conn:
            return conn.execute(
                select(func.count())
                .select_from(orphans)
                .where(orphans.c.tenant_id == tenant_id)
            ).scalar_one()

    # ---------- projection ----------

    def assemble_one(self, tenant_id: str, key: str) -> CPD | None:
        return self._assembler.assemble(
            tenant_id, key, self._store.fragments_for_record(tenant_id, key)
        )

    def _project(self, tenant_id: str, keys: list[str]) -> int:
        docs = [d for k in keys if (d := self.assemble_one(tenant_id, k)) is not None]
        if not docs:
            return 0
        for enricher in self._enrichers:
            enricher.run(docs)
        self._adapter.upsert(docs, self._collection)
        self._adapter.commit(self._collection)
        return len(docs)

    def status(self, batch_id: str) -> IngestReport | None:
        return self._reports.get(batch_id)
