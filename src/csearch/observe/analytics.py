"""Read-side aggregates over query_log.

Kept apart from `PostgresQueryLog` on purpose: that class is a fast, best-effort
writer that sits on the search path and must never raise. An aggregate scan is
neither of those things, and putting the two in one class invites someone to
call the slow one from the hot path.

What these numbers are, and are not
-----------------------------------
`query_log` is BEST EFFORT. A row is dropped rather than allowed to fail a
shopper's search, so every figure here is directional. Anything built on top
must present them as traffic, never as a ledger -- and revenue attribution in
particular needs the events store, which is a different table with different
guarantees.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Engine, case, func, select

from csearch.observe.querylog import query_log


@dataclass(frozen=True)
class QueryCount:
    query: str
    count: int


class SearchAnalytics:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def top_queries(self, tenant_id: str, limit: int = 20) -> list[QueryCount]:
        """What this tenant's shoppers actually search for.

        Ordered by count then by query, so two searches with the same volume do
        not swap places between page loads.
        """
        stmt = (
            select(query_log.c.query, func.count().label("n"))
            .where(query_log.c.tenant_id == tenant_id)
            .group_by(query_log.c.query)
            .order_by(func.count().desc(), query_log.c.query)
            .limit(limit)
        )
        with self._engine.connect() as conn:
            return [QueryCount(q, n) for q, n in conn.execute(stmt)]

    def zero_result_queries(self, tenant_id: str,
                            limit: int = 20) -> list[QueryCount]:
        """Searches that returned nothing at all.

        Reported separately from volume because they are a different problem: a
        query nobody runs is fine, and a query that returns nothing is a gap in
        the catalogue or the synonyms. ⚠️ It is also the SMALLER half of the
        problem -- see fallback_rate.
        """
        stmt = (
            select(query_log.c.query, func.count().label("n"))
            .where(query_log.c.tenant_id == tenant_id,
                   query_log.c.result_count == 0)
            .group_by(query_log.c.query)
            .order_by(func.count().desc(), query_log.c.query)
            .limit(limit)
        )
        with self._engine.connect() as conn:
            return [QueryCount(q, n) for q, n in conn.execute(stmt)]

    def fallback_rate(self, tenant_id: str) -> float:
        """The proportion of searches that only matched after the strict pass
        gave up.

        🔴 The number Query Health leads with, and not the zero-result count.
        When the strict pass finds nothing the pipeline loosens and tries again,
        so a failing query rarely returns NOTHING -- it returns the WRONG
        things, which is worse, because nobody reports the wrong things as
        broken. Measured on production: a nonsense query returned 207 results.

        `fell_back` is a STRING column holding "yes"/"no". Counting its
        truthiness would score every row as fallen back and report 1.0 forever.
        """
        loose = func.sum(case((query_log.c.fell_back == "yes", 1), else_=0))
        stmt = select(func.count().label("total"), loose.label("loose")).where(
            query_log.c.tenant_id == tenant_id
        )
        with self._engine.connect() as conn:
            total, fell_back = conn.execute(stmt).one()
        return round((fell_back or 0) / total, 4) if total else 0.0
