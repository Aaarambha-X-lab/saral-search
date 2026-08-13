"""Rate limiting and query telemetry through the HTTP surface."""

import pytest

from csearch.observe.querylog import query_log

pytestmark = pytest.mark.live


def test_a_credential_over_its_allowance_gets_429(client, services, seeded):
    services.rate_limiter.default_per_minute = 60
    services.rate_limiter.burst = 2
    services.rate_limiter.forget(_key_id(client))

    codes = [client.post("/search", json={"q": "running"}).status_code for _ in range(4)]
    assert codes[:2] == [200, 200]
    assert 429 in codes, f"never throttled: {codes}"


def test_a_429_says_when_to_come_back(client, services, seeded):
    """Without Retry-After a well-behaved client retries as fast as it can --
    which is exactly the traffic the limit exists to stop."""
    services.rate_limiter.default_per_minute = 60
    services.rate_limiter.burst = 1
    services.rate_limiter.forget(_key_id(client))

    client.post("/search", json={"q": "running"})
    throttled = client.post("/search", json={"q": "running"})
    assert throttled.status_code == 429
    assert int(throttled.headers["Retry-After"]) >= 1


def test_one_tenants_flood_does_not_throttle_another(client, rival_client, services, seeded):
    """Keyed by credential, so a noisy customer cannot deny service to a quiet
    one. An IP-based limit would fail this the moment both sit behind the same
    proxy."""
    services.rate_limiter.default_per_minute = 60
    services.rate_limiter.burst = 1
    services.rate_limiter.forget(_key_id(client))
    services.rate_limiter.forget(_key_id(rival_client))

    client.post("/search", json={"q": "running"})
    assert client.post("/search", json={"q": "running"}).status_code == 429
    assert rival_client.post("/search", json={"q": "running"}).status_code != 429


def test_a_search_is_recorded_in_the_query_log(client, services, seeded):
    from datetime import UTC, datetime, timedelta

    services.rate_limiter.burst = None
    services.rate_limiter.forget(_key_id(client))
    client.post("/search", json={"q": "no-such-product-anywhere"})

    rows = services.query_log.zero_result_queries(
        "acme", since=datetime.now(UTC) - timedelta(minutes=5)
    )
    assert [r["query"] for r in rows] == ["no-such-product-anywhere"]


def test_telemetry_failure_does_NOT_break_search(client, services, seeded, db):
    """The whole point of best-effort. Contrast the audit trail: that one MUST
    take the change down with it, because it is evidence rather than telemetry.
    """
    services.rate_limiter.burst = None
    services.rate_limiter.forget(_key_id(client))

    query_log.drop(db)
    try:
        response = client.post("/search", json={"q": "running"})
        assert response.status_code == 200, "a missing log table broke search"
        assert response.json()["total"] > 0
    finally:
        query_log.create(db)


def test_the_log_records_the_CREDENTIAL_not_a_person(client, services, seeded, db):
    from sqlalchemy import select

    services.rate_limiter.burst = None
    services.rate_limiter.forget(_key_id(client))
    client.post("/search", json={"q": "running"})

    with db.connect() as conn:
        row = conn.execute(
            select(query_log.c.key_id, query_log.c.latency_ms).order_by(query_log.c.id.desc())
        ).first()
    assert row[0] == _key_id(client)
    assert row[1] is not None and row[1] >= 0


def _key_id(client) -> str:
    return client.headers["Authorization"].split("_")[2]
