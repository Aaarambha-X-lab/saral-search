from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import delete, func, insert, select

from csearch.fragments.assembler import Assembler
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.schema import orphans
from csearch.fragments.store import Fragment, FragmentStore
from csearch.model.document import CPD
from csearch.model.enums import Domain

# Imported at MODULE level, not lazily: the import is what registers
# attribute_type_ledger on the shared MetaData. A lazy import inside
# __init__ left the table unregistered until a FeedService happened to be
# constructed, so tests/api/test_health_covers_schema.py passed in a full
# run and failed in isolation -- trap #12, twice in one week.
from csearch.registry.type_store import AttributeTypeLedger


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


class ReindexReport(BaseModel):
    alias: str
    collection: str
    records: int = 0
    projected: int = 0
    previous_live_records: int = 0
    quarantined: bool = False
    verified: bool = False
    swapped: bool = False
    reason: str | None = None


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
        preparer=None,
    ) -> None:
        self._store = store
        self._engine = store._engine
        self._adapter = adapter
        # The attribute-type ledger (R33). Built here rather than injected because
        # it needs the same engine the store already owns, and a second engine would
        # mean a second connection pool for one small table.
        self._type_ledger = AttributeTypeLedger(self._engine)
        self._collection = collection
        self._precedence = precedence
        self._assembler = Assembler(precedence)
        self._enrichers = enrichers or []
        # Lane A steps 6-9. Injected rather than constructed here for the same
        # reason `enrichers` is: this module may not import sqlalchemy-bound
        # stores, and the composition root is what knows about the registry.
        # None keeps the pre-registry path, so an existing deployment upgrades
        # without its attributes changing shape.
        self._preparer = preparer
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
        docs, policies = self._prepare(docs)
        # Enrichment AFTER preparation: the embedder reads title and brand, and
        # step 6 may have rewritten what it is about to encode. Encoding the
        # un-normalised text would cache a hash for a document that no longer
        # exists.
        for enricher in self._enrichers:
            enricher.run(docs)
        # 🔴 Attribute type conflicts (R33). Resolved BEFORE the upsert so the
        # mapper projects to the FIRST-SEEN field, and recorded afterwards so a
        # later push cannot re-decide the type. Only the value-type fallback path
        # can conflict; a registry policy names a stable solr_field.
        known_types = self._resolve_types(tenant_id, docs)
        self._adapter.upsert(
            docs, self._collection, policies=policies, known_types=known_types
        )
        self._adapter.commit(self._collection)
        return len(docs)

    def _resolve_types(self, tenant_id: str, docs: list[CPD]) -> dict[str, str]:
        """First-seen attribute types for this tenant, updated with this batch.

        Fail-soft: a ledger outage must not stop an ingest. Without the ledger the
        mapper falls back to per-document typing, which is the pre-2026-08-18
        behaviour -- degraded, not broken.
        """
        try:
            from csearch.index.mapping import resolve_attribute_types

            known = self._type_ledger.known(tenant_id)
            resolved, conflicts = resolve_attribute_types(
                [{a.key: a.value for a in d.attributes} for d in docs], known
            )
            self._type_ledger.record(tenant_id, resolved, conflicts)
            return resolved
        except Exception:  # noqa: BLE001 -- see the docstring
            return {}

    def _prepare(self, docs: list[CPD]) -> tuple[list[CPD], dict]:
        """Lane A steps 6 to 9, per document."""
        if self._preparer is None:
            return docs, {}
        prepared, policies = [], {}
        for doc in docs:
            ready, policy = self._preparer.prepare(doc)
            prepared.append(ready)
            if policy is not None:
                policies[ready.doc_id] = policy
        return prepared, policies

    def status(self, batch_id: str) -> IngestReport | None:
        return self._reports.get(batch_id)

    # ---------- blue/green reindex ----------

    def reindex(
        self,
        tenant_id: str,
        alias: str,
        configset: str = "catalog",
        batch_size: int = 500,
        max_drop_ratio: float = 0.15,
        allow_shrink: bool = False,
    ) -> ReindexReport:
        """Rebuild the whole projection into a NEW collection, then swap.

        The live collection keeps serving throughout. Nothing is swapped until
        the new collection has been verified -- swapping to a build that failed
        is an outage delivered by the tool meant to prevent one.

        Quarantine Delete-Ratio Floor (§1.3): If `alias` already points to a
        live collection holding documents for `tenant_id`, and the new build
        shrinks that tenant's document count by more than `max_drop_ratio`
        (default 15%) without `allow_shrink=True`, the swap is QUARANTINED so a
        truncated upstream export never wipes out live storefront search.
        """
        target = f"{alias}_{self._next_generation(alias)}"
        report = ReindexReport(alias=alias, collection=target)

        keys = self._store.resolution_keys(tenant_id)
        report.records = len(keys)
        if not keys:
            report.reason = "no records for this tenant; refusing to build an empty index"
            return report

        live_count = self._live_tenant_count(alias, tenant_id)
        report.previous_live_records = live_count
        if live_count > 0 and not allow_shrink:
            drop_ratio = (live_count - len(keys)) / live_count
            if drop_ratio > max_drop_ratio:
                report.quarantined = True
                report.reason = (
                    f"quarantined: tenant {tenant_id!r} shrank from {live_count} to "
                    f"{len(keys)} records ({drop_ratio:.1%} drop > {max_drop_ratio:.1%} "
                    "max_drop_ratio). Pass allow_shrink=True to override."
                )
                return report

        self._adapter.build_projection(target, configset)

        for start in range(0, len(keys), batch_size):
            chunk = keys[start : start + batch_size]
            docs = [d for k in chunk if (d := self.assemble_one(tenant_id, k)) is not None]
            if not docs:
                continue
            docs, policies = self._prepare(docs)
            for enricher in self._enrichers:
                enricher.run(docs)
            self._adapter.upsert(docs, target, policies=policies)
            report.projected += len(docs)
        self._adapter.commit(target)

        report.verified = self._verify(target, report.projected)
        if not report.verified:
            report.reason = (
                f"verification failed: {target} does not hold {report.projected} "
                "documents. Alias NOT swapped; the old collection still serves."
            )
            return report

        self._adapter.swap_alias(alias, target)
        report.swapped = True
        return report

    def _live_tenant_count(self, alias: str, tenant_id: str) -> int:
        """Count current live documents for `tenant_id` if `alias` already exists."""
        from csearch.model.plan import Filter, RetrievalPlan

        if not hasattr(self._adapter, "aliases"):
            return 0
        if alias not in self._adapter.aliases():
            return 0
        plan = RetrievalPlan(rows=0, filters=[Filter(field="tenant_id", eq=tenant_id)])
        return self._adapter.query(plan, alias).total

    def _verify(self, collection: str, expected: int) -> bool:
        """Count what is actually there. A build that reported success while
        writing nothing is exactly the failure this exists to catch."""
        from csearch.model.plan import RetrievalPlan

        try:
            return self._adapter.query(RetrievalPlan(rows=0), collection).total == expected
        except Exception:
            return False

    def _next_generation(self, alias: str) -> int:
        """Monotonic millisecond suffix so back-to-back rebuilds never collide."""
        import time

        return int(time.time() * 1000)
