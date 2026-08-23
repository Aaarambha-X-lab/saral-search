"""What a search actually SHOWED, written at query time.

A click is worthless without it. "Rank 3 was clicked" carries no information
unless you know what occupied ranks 1, 2, 4 and 5 -- and that is unrecoverable
after the fact. The catalogue moves, prices move, merchandiser rules move, and
re-deriving the scores would mean re-embedding all of history, and the
embedder measures 158 docs/s on VPS3 -- so re-embedding 400k documents is ~0.7h,
and a history of MILLIONS of (query, document) pairs is still out of reach by
orders of magnitude. ⚠️ The 29.4 docs/s this once cited was never measured.

So the impression is written when the search runs, or the training pair never
existed.

## Durability, which is deliberately unlike anything else here

    query_log     BEST EFFORT. Telemetry. A shopper's search must never fail
                  because a log table is unavailable.
    audit_log     ATOMIC. Evidence. Shares the transaction of the change it
                  records; a write that cannot be recorded must not happen.
    impressions   NEITHER, and this is the point.

An impression must not fail a shopper's search, so `record()` never raises. But
a SILENT loss is worse here than in `query_log`: a missing impression does not
cost a data point, it corrupts a training pair -- a click that references a
query nobody can reconstruct. Models trained on corrupted pairs are worse than
no model. So every drop increments `dropped` and logs at error level, and that
counter is what an operator alerts on.

## Partitioning

Range-partitioned by month so retention is `DROP TABLE`: O(1), no vacuum bloat,
and a dropped partition genuinely releases the disk. Deleting 90 days of rows
from a single table would be the slowest possible way to honour a retention
promise.

## Privacy

The query is free text and gets the same redaction as `query_log`, on write.
`subject_id` is the ledger's uuid, never an identifier -- and is NULLABLE,
because an impression is worth logging even for a shopper who withheld consent
to being identified. Position bias is a property of the RANKING, not of the
person, so the anonymous impressions are still usable for debiasing.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Engine,
    Index,
    Integer,
    String,
    Table,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB, insert

from csearch.fragments.schema import metadata
from csearch.observe.redact import redact

_log = logging.getLogger(__name__)


# One row per SEARCH. The rendered documents live in a JSONB array rather than a
# child table: they are written once, read as a unit by the training extractor,
# and never queried individually. A child table would mean 24 inserts per search
# and a join on the hot path for no gain.
query_impressions = Table(
    "query_impressions",
    metadata,
    Column("query_id", String, nullable=False),
    Column("tenant_id", String, nullable=False),
    Column("site_id", String, nullable=False),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    # Redacted on write, exactly as query_log is.
    Column("query", String, nullable=False, default=""),
    Column("match_mode", String, nullable=False, default=""),
    # Whether the strict pass found nothing and the pipeline loosened. A fallback
    # result set is a different population and must be separable in training --
    # measured on production, a nonsense query returns 207 results this way.
    Column("fell_back", Boolean, nullable=False, default=False),
    Column("page", Integer, nullable=False, default=0),
    Column("rows", Integer, nullable=False, default=0),
    # Which ranker produced this. Mixing two rankers' impressions into one
    # training set silently fits a model to neither.
    Column("model_version", String, nullable=False, default=""),
    # Which merchandiser rules fired. Without this the model attributes a human's
    # boost to organic relevance and learns to predict the merchandiser.
    Column("rules_applied", JSONB, nullable=False, default=list),
    # The rendered set, in order, with each document's feature vector.
    Column("docs", JSONB, nullable=False, default=list),
    # Nullable on purpose -- see the module docstring. An impression from a
    # shopper who withheld identification is still valid debiasing data.
    Column("subject_id", String),
    # 🔴 RANGE-partitioned by month, so retention is DROP TABLE (O(1), releases
    # the disk) rather than DELETE (scan, tombstones, bloat, and the space comes
    # back whenever vacuum gets to it).
    #
    # ⚠️ A partitioned parent with NO matching child REJECTS the insert. So
    # `ensure_partitions()` must have run for the month being written, and
    # events/retention.py is what runs it -- from cron, ahead of time. The
    # failure is loud by construction: record() counts the drop.
    postgresql_partition_by="RANGE (at)",
)

# A UNIQUE index on a partitioned table MUST include the partition key -- hence
# `at`. See Impression.at for why that forces the caller to own the timestamp.
Index(
    "ix_impressions_pk",
    query_impressions.c.tenant_id,
    query_impressions.c.query_id,
    query_impressions.c.at,
    unique=True,
)
# The training extractor's access pattern: one tenant, one time window.
Index("ix_impressions_window", query_impressions.c.tenant_id, query_impressions.c.at)


@dataclass(frozen=True)
class ScoredDoc:
    """One rendered document and why it was where it was.

    🔴 Every score is `float | None` and never defaults to 0.0. Zero is a real
    score, so a default makes "the vector branch scored this 0.0" and "the
    vector branch never returned this" the same value -- and an LTR feature that
    conflates them teaches the model a false statement about every lexical-only
    result in the corpus.
    """

    doc_id: str
    position: int
    score: float
    lexical_score: float | None = None
    lexical_rank: int | None = None
    vector_score: float | None = None
    vector_rank: int | None = None
    rerank_score: float | None = None
    pinned: bool = False

    def as_json(self) -> dict:
        return {
            "doc_id": self.doc_id,
            "position": self.position,
            "score": self.score,
            "lexical_score": self.lexical_score,
            "lexical_rank": self.lexical_rank,
            "vector_score": self.vector_score,
            "vector_rank": self.vector_rank,
            "rerank_score": self.rerank_score,
            "pinned": self.pinned,
        }

    @classmethod
    def from_json(cls, raw: dict) -> "ScoredDoc":
        return cls(**raw)


@dataclass(frozen=True)
class Impression:
    """One search, and everything about it that cannot be recomputed later."""

    query_id: str
    tenant_id: str
    site_id: str
    # 🔴 REQUIRED, and that is structural rather than fussy.
    #
    # `at` is when the SEARCH happened, not when the row was written, and since
    # the table is range-partitioned it is part of the uniqueness key
    # (tenant_id, query_id, at). Defaulting it to now() made a RETRY carry a
    # different timestamp, miss the ON CONFLICT, and insert a second row --
    # double-counting every position in the training data, silently. Caught by
    # the idempotency test the moment partitioning landed.
    #
    # No default, so a caller cannot forget: "we did not know when" must never
    # look like a real timestamp.
    at: datetime
    query: str = ""
    match_mode: str = ""
    fell_back: bool = False
    page: int = 0
    rows: int = 0
    model_version: str = ""
    rules_applied: tuple[str, ...] = ()
    docs: tuple[ScoredDoc, ...] = field(default_factory=tuple)
    subject_id: str | None = None


class PostgresImpressionStore:
    """Impressions in Postgres. Never in Solr -- see events/store.py."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        # Not a metric library: this is the counter an operator alerts on, and
        # the assertion a test uses to prove a loss was NOTICED.
        self.dropped = 0

    def _insert(self, imp: Impression) -> None:
        stmt = (
            insert(query_impressions)
            .values(
                query_id=imp.query_id,
                tenant_id=imp.tenant_id,
                site_id=imp.site_id,
                query=redact(imp.query),
                match_mode=imp.match_mode,
                fell_back=imp.fell_back,
                page=imp.page,
                rows=imp.rows,
                model_version=imp.model_version,
                rules_applied=list(imp.rules_applied),
                docs=[d.as_json() for d in imp.docs],
                subject_id=imp.subject_id,
                at=imp.at,
            )
            # A retried write must not double-count every position in the
            # training data. The unique index on (tenant_id, query_id) makes the
            # retry a no-op rather than a duplicate.
            .on_conflict_do_nothing(
                index_elements=["tenant_id", "query_id", "at"]
            )
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def record(self, imp: Impression) -> bool:
        """Write one impression. Returns whether it was written.

        NEVER raises -- a shopper's search must not fail for this. But NEVER
        silent either: a drop is counted and logged at error level, because a
        missing impression corrupts a training pair rather than merely losing a
        data point.
        """
        try:
            self._insert(imp)
            return True
        except Exception:
            self.dropped += 1
            _log.error(
                "impression dropped for tenant=%s query_id=%s; "
                "a click referencing it will be un-trainable (dropped=%d)",
                imp.tenant_id,
                imp.query_id,
                self.dropped,
                exc_info=True,
            )
            return False

    def get(self, tenant_id: str, query_id: str) -> Impression | None:
        """One impression, scoped by tenant.

        A query_id is a uuid, and a uuid is not an authorisation -- the tenant
        filter is a boundary, not an optimisation.
        """
        stmt = select(query_impressions).where(
            query_impressions.c.tenant_id == tenant_id,
            query_impressions.c.query_id == query_id,
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()
        if row is None:
            return None
        return Impression(
            query_id=row["query_id"],
            tenant_id=row["tenant_id"],
            site_id=row["site_id"],
            query=row["query"],
            match_mode=row["match_mode"],
            fell_back=row["fell_back"],
            page=row["page"],
            rows=row["rows"],
            model_version=row["model_version"],
            rules_applied=tuple(row["rules_applied"] or ()),
            docs=tuple(ScoredDoc.from_json(d) for d in (row["docs"] or ())),
            subject_id=row["subject_id"],
            at=row["at"],
        )

    def count(self, tenant_id: str) -> int:
        with self._engine.connect() as conn:
            return conn.execute(
                select(func.count())
                .select_from(query_impressions)
                .where(query_impressions.c.tenant_id == tenant_id)
            ).scalar_one()
