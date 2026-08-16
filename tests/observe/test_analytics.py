"""Aggregates over query_log.

query_log is BEST EFFORT by design -- telemetry must never fail a shopper's
search -- so these numbers are directional, and anything built on them must not
imply a ledger.
"""

import pytest

from csearch.observe.analytics import SearchAnalytics


@pytest.fixture
def analytics(db):
    return SearchAnalytics(db)


def test_top_queries_are_ordered_by_volume(analytics, logged_queries):
    logged_queries("acme", [("shoes", 5), ("hat", 2), ("coat", 9)])
    assert [t.query for t in analytics.top_queries("acme", limit=3)] == [
        "coat", "shoes", "hat"]


def test_top_queries_carry_their_counts(analytics, logged_queries):
    """A ranked list with no numbers cannot tell a merchandiser whether the
    top query is 9 searches or 9,000."""
    logged_queries("acme", [("coat", 9)])
    assert analytics.top_queries("acme", limit=1)[0].count == 9


def test_zero_result_queries_are_reported_separately(analytics, logged_queries):
    """Not the same thing as low-volume. A query nobody runs is fine; a query
    that returns nothing is a gap in the catalogue or the synonyms."""
    logged_queries("acme", [("kettle", 3)], hits=0)
    logged_queries("acme", [("shoes", 3)], hits=5)
    assert [z.query for z in analytics.zero_result_queries("acme")] == ["kettle"]


def test_the_fallback_rate_counts_queries_that_only_matched_after_loosening(
        analytics, logged_queries):
    """🔴 The number Query Health leads with. A nonsense query returned 207
    results on production, so the zero-result count HIDES failures and the
    fallback rate does not."""
    logged_queries("acme", [("aaa", 1)], fell_back=True)
    logged_queries("acme", [("shoes", 3)], fell_back=False)
    assert analytics.fallback_rate("acme") == pytest.approx(0.25)


def test_the_fallback_rate_reads_the_STRING_column_correctly(analytics,
                                                             logged_queries):
    """`fell_back` is a String holding "yes"/"no", not a boolean. Counting
    truthiness would make every row count as fallen back and report 1.0."""
    logged_queries("acme", [("shoes", 4)], fell_back=False)
    assert analytics.fallback_rate("acme") == 0.0


def test_metrics_are_scoped_per_tenant(analytics, logged_queries):
    logged_queries("acme", [("shoes", 5)])
    logged_queries("globex", [("boots", 5)])
    assert [t.query for t in analytics.top_queries("acme", limit=10)] == ["shoes"]
    assert analytics.zero_result_queries("globex") == []


def test_an_empty_log_returns_zero_not_a_division_error(analytics):
    assert analytics.fallback_rate("acme") == 0.0
    assert analytics.top_queries("acme", limit=10) == []
    assert analytics.zero_result_queries("acme") == []


def test_the_limit_is_respected(analytics, logged_queries):
    logged_queries("acme", [("a", 5), ("b", 4), ("c", 3)])
    assert len(analytics.top_queries("acme", limit=2)) == 2
