"""`top_queries` — the denominator Query Health was missing.

The screen showed what FAILED and never what worked, so a merchandiser could see
ten broken queries without knowing whether they were ten of a hundred or ten of
a million.

⚠️ This deliberately lives on PostgresQueryLog beside zero_result_queries and
fallback_queries. A separate analytics class was written first and DELETED: it
took no `since` window, so it would have reported different totals from the two
numbers already on the same screen.
"""

from datetime import UTC, datetime, timedelta

import pytest

from csearch.observe.querylog import PostgresQueryLog

SINCE = datetime.now(UTC) - timedelta(days=7)


@pytest.fixture
def log(db):
    return PostgresQueryLog(db)


def test_queries_are_ordered_by_volume(log, logged_queries):
    logged_queries("acme", [("shoes", 5), ("hat", 2), ("coat", 9)])
    assert [r["query"] for r in log.top_queries("acme", SINCE, limit=3)] == [
        "coat", "shoes", "hat"]


def test_each_row_carries_its_count(log, logged_queries):
    """A ranked list with no numbers cannot tell a merchandiser whether the top
    query is 9 searches or 9,000."""
    logged_queries("acme", [("coat", 9)])
    assert log.top_queries("acme", SINCE, limit=1)[0]["hits"] == 9


def test_queries_outside_the_window_are_excluded(log, logged_queries):
    """The discriminator, and the reason this could not be a separate class with
    no `since`: the two numbers already on the screen are windowed, and a third
    that is not would silently disagree with both."""
    logged_queries("acme", [("ancient", 5)], at=datetime.now(UTC) - timedelta(days=90))
    logged_queries("acme", [("recent", 2)])
    assert [r["query"] for r in log.top_queries("acme", SINCE)] == ["recent"]


def test_it_counts_successful_queries_not_only_failures(log, logged_queries):
    """zero_result_queries and fallback_queries both filter. This one must not,
    or it reports the same failures a third time instead of the denominator."""
    logged_queries("acme", [("works", 4)], hits=20, fell_back=False)
    assert [r["query"] for r in log.top_queries("acme", SINCE)] == ["works"]


def test_results_are_scoped_per_tenant(log, logged_queries):
    logged_queries("acme", [("shoes", 5)])
    logged_queries("globex", [("boots", 5)])
    assert [r["query"] for r in log.top_queries("acme", SINCE)] == ["shoes"]


def test_an_empty_log_returns_an_empty_list(log):
    assert log.top_queries("acme", SINCE) == []


def test_the_limit_is_respected(log, logged_queries):
    logged_queries("acme", [("a", 5), ("b", 4), ("c", 3)])
    assert len(log.top_queries("acme", SINCE, limit=2)) == 2
