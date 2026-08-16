import pytest

from csearch.observe.querylog import PostgresQueryLog, QueryRecord


@pytest.fixture
def logged_queries(db):
    """Write rows through the REAL logger.

    A fixture that inserts raw SQL tests a shape nothing produces: `fell_back`
    is a STRING column holding "yes"/"no", and PostgresQueryLog is what performs
    that conversion. Bypassing it would let the aggregates pass against rows the
    application never writes.
    """
    log = PostgresQueryLog(db)

    def write(tenant_id: str, pairs, *, hits: int = 5, fell_back: bool = False,
              site_id: str = "US", at=None):
        for query, times in pairs:
            for _ in range(times):
                assert log.record(QueryRecord(
                    tenant_id=tenant_id, site_id=site_id, query=query,
                    result_count=hits, fell_back=fell_back,
                ), at=at), "the logger reported it wrote nothing"

    return write
