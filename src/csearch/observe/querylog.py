"""Query logging — the foundation for Query Health (screens spec S7).

🔴 BEST EFFORT, and that is the OPPOSITE of the audit trail's guarantee. The
contrast is deliberate:

  audit_log   is EVIDENCE. It shares the transaction of the change it describes,
              so the two commit together. A write that cannot be recorded must
              not happen.
  query_log   is TELEMETRY. A shopper's search must never fail because a logging
              table is full, slow or missing. A lost row costs a data point.

Conflating them would give one of two wrong systems: an audit that silently
loses records, or a search that goes down when a log table does.

## Privacy

Deliberately recorded: the query text, the result count, the match mode.
Deliberately NOT recorded: any user id, session id, IP address, or cookie.

There is therefore no way to tie a query to a person from this table, which is
what keeps `docs/SECURITY.md`'s "we process no personal data" close to true.

⚠️ It is not *entirely* true, and that must not be glossed over: FREE-TEXT
QUERIES CAN CONTAIN PERSONAL DATA. People search for their own name, an order
number, occasionally an email address, and -- routinely -- a card number.

Two defences, because neither is sufficient alone:

  * `record()` REDACTS on write (`observe/redact.py`). Formatted identifiers --
    emails, phone numbers, card numbers -- never reach the table at all.
    Measured over 26,416 real shopper queries: 0 false positives.
  * Retention is bounded and purge is a real operation rather than a policy
    sentence -- see `purge_older_than`.

Redaction cannot catch "jane smith montreal", which is indistinguishable from a
brand and a place. Retention and access control carry that remainder.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import (
    Column,
    DateTime,
    Engine,
    Index,
    Integer,
    String,
    Table,
    delete,
    func,
    select,
)

from csearch.fragments.schema import metadata
from csearch.observe.redact import redact

query_log = Table(
    "query_log",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String, nullable=False),
    Column("site_id", String, nullable=False),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("query", String, nullable=False),
    Column("match_mode", String, nullable=False, default=""),
    # Whether the strict pass returned nothing and the pipeline loosened. A
    # merchandiser reading "5 results" needs to know they came from a fallback.
    Column("fell_back", String, nullable=False, default="no"),
    Column("result_count", Integer, nullable=False, default=0),
    # Which authored page served it, so Query Health can link a bad query to the
    # page a merchandiser can fix.
    Column("page_matched", String),
    Column("latency_ms", Integer),
    # The CREDENTIAL, not a user. Lets an operator see which integration is
    # generating bad queries without identifying a person.
    Column("key_id", String),
)

# Query Health's two questions: "what returned nothing this week?" and "what is
# this tenant's traffic doing?".
Index("ix_querylog_zero", query_log.c.tenant_id, query_log.c.result_count, query_log.c.at)


@dataclass(frozen=True)
class QueryRecord:
    tenant_id: str
    site_id: str
    query: str
    match_mode: str = ""
    fell_back: bool = False
    result_count: int = 0
    page_matched: str | None = None
    latency_ms: int | None = None
    key_id: str | None = None


class PostgresQueryLog:
    """Query telemetry in Postgres.

    Same database as everything else, on purpose: a self-hosted customer should
    not have to run a second datastore to answer "which searches failed?".
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def record(self, record: QueryRecord, at: datetime | None = None) -> bool:
        """Append one row. Returns whether it was written.

        NEVER raises. A shopper's search must not fail because telemetry could
        not be stored -- the caller cannot do anything useful with the error, and
        turning a logging problem into a 500 is how a minor outage becomes a
        major one.

        The boolean exists so a TEST can tell "wrote nothing" from "wrote
        something", which a swallowed exception would otherwise hide.

        🔴 The query is REDACTED here rather than at the call site, because this
        is the only writer of `query_log` and a rule enforced at a choke point
        cannot be forgotten by the next caller. `query_log` has no user, session
        or IP column and a test enforces that -- but the query is free text a
        shopper typed, and shoppers type their own email addresses and card
        numbers into search boxes. Redacting on WRITE is what matters: redacting
        on read would leave the raw value in the table, which is the thing a
        breach exposes.
        """
        try:
            with self._engine.begin() as conn:
                conn.execute(
                    query_log.insert().values(
                        tenant_id=record.tenant_id,
                        site_id=record.site_id,
                        at=at or datetime.now(UTC),
                        query=redact(record.query),
                        match_mode=record.match_mode,
                        fell_back="yes" if record.fell_back else "no",
                        result_count=record.result_count,
                        page_matched=record.page_matched,
                        latency_ms=record.latency_ms,
                        key_id=record.key_id,
                    )
                )
            return True
        except Exception:
            return False

    def zero_result_queries(self, tenant_id: str, since: datetime, limit: int = 100):
        """Screens spec S7's headline number.

        Not hypothetical: measured against real traffic, 133 of 191 queries
        returned nothing before the match-mode default was fixed.
        """
        stmt = (
            select(
                query_log.c.query,
                func.count().label("hits"),
                func.max(query_log.c.at).label("last_seen"),
            )
            .where(
                query_log.c.tenant_id == tenant_id,
                query_log.c.at >= since,
                query_log.c.result_count == 0,
            )
            .group_by(query_log.c.query)
            .order_by(func.count().desc())
            .limit(limit)
        )
        with self._engine.connect() as conn:
            return [dict(row) for row in conn.execute(stmt).mappings()]

    def top_queries(self, tenant_id: str, since: datetime, limit: int = 100):
        """What shoppers actually search for.

        Query Health showed what FAILED and never what worked, so a merchandiser
        could see the ten broken queries and not know whether they were ten of a
        hundred or ten of a million. Volume is the denominator for every other
        number on that screen.

        Lives here rather than in a separate analytics class, alongside its two
        siblings: a second reader of this table would take a different window
        argument and quietly disagree with the ones already on the screen.
        """
        stmt = (
            select(
                query_log.c.query,
                func.count().label("hits"),
                func.max(query_log.c.at).label("last_seen"),
            )
            .where(
                query_log.c.tenant_id == tenant_id,
                query_log.c.at >= since,
            )
            .group_by(query_log.c.query)
            # Query as a tie-break, so two searches with equal volume do not
            # swap places between page loads.
            .order_by(func.count().desc(), query_log.c.query)
            .limit(limit)
        )
        with self._engine.connect() as conn:
            return [dict(row) for row in conn.execute(stmt).mappings()]

    def fallback_queries(self, tenant_id: str, since: datetime, limit: int = 100):
        """Queries that only returned anything because the strict pass gave up.

        🔴 THIS, not the zero-result count, is the headline on the current
        default. Measured on production 2026-08-13: a nonsense query returned
        207 results with fell_back=yes. With `all_partial` plus fallback, a
        failing query rarely comes back EMPTY -- it comes back FULL OF THE WRONG
        THINGS, which is worse, because nobody reports it as broken.

        The screens spec was written around zero-result counts (133 of 191,
        measured before the match-mode default changed). That number was true of
        the older configuration; on this one the fallback rate is the honest
        signal.
        """
        stmt = (
            select(
                query_log.c.query,
                func.count().label("hits"),
                func.avg(query_log.c.result_count).label("avg_results"),
                func.max(query_log.c.at).label("last_seen"),
            )
            .where(
                query_log.c.tenant_id == tenant_id,
                query_log.c.at >= since,
                query_log.c.fell_back == "yes",
            )
            .group_by(query_log.c.query)
            .order_by(func.count().desc())
            .limit(limit)
        )
        with self._engine.connect() as conn:
            return [dict(row) for row in conn.execute(stmt).mappings()]

    def summary(self, tenant_id: str, since: datetime) -> dict:
        """The numbers a merchandiser reads first on a Monday.

        `fallback_rate` is deliberately first. A rate rather than a count,
        because a count rises with traffic and says nothing about whether search
        got worse.
        """
        total = func.count()
        zero = func.count().filter(query_log.c.result_count == 0)
        fell_back = func.count().filter(query_log.c.fell_back == "yes")
        stmt = select(
            total.label("queries"),
            zero.label("zero_result"),
            fell_back.label("fell_back"),
            func.avg(query_log.c.latency_ms).label("avg_latency_ms"),
        ).where(query_log.c.tenant_id == tenant_id, query_log.c.at >= since)

        with self._engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()

        queries = row["queries"] or 0
        return {
            "queries": queries,
            "zero_result": row["zero_result"] or 0,
            "fell_back": row["fell_back"] or 0,
            # Guarded: dividing by zero traffic would 500 the screen on a quiet
            # day, which is exactly when someone opens it to check.
            #
            # BOTH a fraction and a percentage, with the UNIT IN THE NAME. The
            # first version returned only `fallback_rate` (a fraction) and the
            # template rendered "{{ fallback_rate }}%" -- so 25% displayed as
            # "0.3%", under-reporting the problem by a factor of 100 on the one
            # screen whose job is to surface it. Caught by looking at the page,
            # not by any test. An ambiguous unit is not a naming preference.
            "fallback_rate": (row["fell_back"] / queries) if queries else 0.0,
            "fallback_pct": (100.0 * row["fell_back"] / queries) if queries else 0.0,
            "zero_rate": (row["zero_result"] / queries) if queries else 0.0,
            "zero_pct": (100.0 * row["zero_result"] / queries) if queries else 0.0,
            "avg_latency_ms": int(row["avg_latency_ms"] or 0),
        }

    def purge_older_than(self, days: int) -> int:
        """Delete rows past the retention window. Returns how many.

        A REAL operation, not a policy sentence. Free-text queries can contain
        personal data, so "we keep logs for 90 days" has to be something that
        runs -- an unenforced retention policy is the finding an auditor writes
        up, and the thing a DSAR cannot be answered against.
        """
        cutoff = datetime.now(UTC) - timedelta(days=days)
        with self._engine.begin() as conn:
            return conn.execute(delete(query_log).where(query_log.c.at < cutoff)).rowcount


__all__ = ["PostgresQueryLog", "QueryRecord", "query_log"]
