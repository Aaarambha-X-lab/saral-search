"""S7 · Query Health.

The screen leads with the FALLBACK RATE rather than the zero-result count the
spec was written around. These tests pin that ordering, because it is a finding
-- measured on production -- and not a layout preference someone can quietly
reverse.
"""

from datetime import UTC, datetime, timedelta

import pytest

from csearch.observe.querylog import QueryRecord

pytestmark = [pytest.mark.django_db, pytest.mark.live]

NOW = datetime.now(UTC)


@pytest.fixture()
def logged(db):
    """Real telemetry rows for tenant `acme`."""
    from csearch.api import deps

    log = deps.get_services().query_log
    # Three fallbacks of the same query, one zero-result, one healthy.
    for _ in range(3):
        log.record(
            QueryRecord(tenant_id="acme", site_id="US", query="zzz nonsense",
                        fell_back=True, result_count=207, latency_ms=300),
            at=NOW - timedelta(hours=1),
        )
    log.record(
        QueryRecord(tenant_id="acme", site_id="US", query="genuinely missing",
                    result_count=0, latency_ms=90),
        at=NOW - timedelta(hours=1),
    )
    log.record(
        QueryRecord(tenant_id="acme", site_id="US", query="ceiling fan",
                    result_count=79, latency_ms=120),
        at=NOW - timedelta(hours=1),
    )
    return log


def test_the_screen_requires_a_login(logged):
    from django.test import Client

    assert Client().get("/health/").status_code in (302, 403)


def test_the_summary_counts_what_happened(merchandiser, logged):
    summary = merchandiser.get("/health/").context["summary"]
    assert summary["queries"] == 5
    assert summary["fell_back"] == 3
    assert summary["zero_result"] == 1


def test_the_fallback_RATE_is_computed_not_just_the_count(merchandiser, logged):
    """A count rises with traffic and says nothing about whether search got
    worse."""
    summary = merchandiser.get("/health/").context["summary"]
    assert summary["fallback_rate"] == pytest.approx(3 / 5)


def test_fallback_queries_are_listed_with_their_average_result_count(
    merchandiser, logged
):
    """207 average results for a nonsense query is the shape of the problem:
    not empty, just wrong."""
    rows = merchandiser.get("/health/").context["fallbacks"]
    assert [r["query"] for r in rows] == ["zzz nonsense"]
    assert rows[0]["hits"] == 3
    assert float(rows[0]["avg_results"]) == pytest.approx(207)


def test_zero_result_queries_are_listed_SEPARATELY(merchandiser, logged):
    """Still shown, second: it is the right headline for a deployment with a
    stricter default."""
    rows = merchandiser.get("/health/").context["zeros"]
    assert [r["query"] for r in rows] == ["genuinely missing"]


def test_a_healthy_query_appears_in_NEITHER_list(merchandiser, logged):
    """Otherwise the screen would report normal traffic as a problem."""
    context = merchandiser.get("/health/").context
    listed = {r["query"] for r in context["fallbacks"]} | {r["query"] for r in context["zeros"]}
    assert "ceiling fan" not in listed


def test_CTR_is_NOT_shown_when_it_has_not_been_measured(merchandiser, logged):
    """An empty metric reads as "nobody clicked", not as "not measured" -- and a
    merchandiser would act on it."""
    response = merchandiser.get("/health/")
    assert response.context["ctr_available"] is False
    assert "not measured" in response.content.decode()


def test_the_screen_is_tenant_scoped(merchandiser, rival, logged):
    """A competitor's failing queries are commercially sensitive."""
    assert merchandiser.get("/health/").context["summary"]["queries"] == 5
    assert rival.get("/health/").context["summary"]["queries"] == 0


def test_an_empty_window_does_not_divide_by_zero(merchandiser, db):
    """A quiet day is exactly when someone opens this screen to check."""
    response = merchandiser.get("/health/", {"window": "24h"})
    assert response.status_code == 200
    assert response.context["summary"]["fallback_rate"] == 0.0


def test_an_unknown_window_falls_back_to_a_default(merchandiser, logged):
    assert merchandiser.get("/health/", {"window": "nonsense"}).context["window"] == "7d"


def test_the_fallback_percentage_is_a_PERCENTAGE_not_a_fraction(merchandiser, logged):
    """A regression test for a bug the tests could not have caught.

    The summary returned only `fallback_rate` (a fraction, 0.6) and the template
    rendered it as "{{ fallback_rate }}%" -- displaying 60% as "0.6%". On the one
    screen whose job is to surface a problem, it under-reported it by 100x.

    Found by looking at the rendered page, not by any assertion. Both units now
    exist and each carries its unit in the NAME, because that ambiguity is the
    bug rather than a naming preference.
    """
    summary = merchandiser.get("/health/").context["summary"]
    assert summary["fallback_rate"] == pytest.approx(3 / 5)
    assert summary["fallback_pct"] == pytest.approx(60.0)


def test_the_rendered_page_shows_the_percentage(merchandiser, logged):
    """Asserting on the HTML, because the bug was in the TEMPLATE -- a context
    value can be perfectly correct and still render wrong."""
    body = merchandiser.get("/health/").content.decode()
    assert "60.0%" in body, "the fallback rate is not rendered as a percentage"


# ---------- top queries: what WORKS, added 2026-08-16 ----------


def test_the_screen_lists_what_shoppers_actually_search_for(merchandiser, logged):
    """The denominator. The screen showed what FAILED and never what worked, so
    a merchandiser could see ten broken queries without knowing whether they
    were ten of a hundred or ten of a million."""
    rows = merchandiser.get("/health/").context["top"]
    assert {r["query"] for r in rows} == {
        "zzz nonsense", "genuinely missing", "ceiling fan"}


def test_a_HEALTHY_query_appears_in_the_top_list(merchandiser, logged):
    """The discriminator. zero_result_queries and fallback_queries both filter;
    if `top` reused either, the one healthy query would be missing and the
    screen would still show only failures."""
    rows = merchandiser.get("/health/").context["top"]
    assert any(r["query"] == "ceiling fan" for r in rows)


def test_the_top_list_is_ordered_by_volume(merchandiser, logged):
    rows = merchandiser.get("/health/").context["top"]
    assert rows[0]["query"] == "zzz nonsense"
    assert rows[0]["hits"] == 3


def test_the_top_list_is_tenant_scoped(merchandiser, rival, logged):
    assert merchandiser.get("/health/").context["top"]
    assert rival.get("/health/").context["top"] == []


def test_a_top_query_links_onward_carrying_the_term(merchandiser, logged):
    """"A screen that cannot be reached from the screen that found the problem
    does not get used" -- and a link that drops the term makes the merchandiser
    retype it, which is the same thing with extra steps."""
    body = merchandiser.get("/health/").content.decode()
    assert "q=ceiling%20fan" in body or "q=ceiling+fan" in body


def test_the_top_list_respects_the_window(merchandiser, logged, db):
    """The reason this lives on PostgresQueryLog beside its siblings rather than
    in a separate analytics class: a second reader with no `since` argument
    would silently disagree with the two numbers already on this screen."""
    from csearch.api import deps

    deps.get_services().query_log.record(
        QueryRecord(tenant_id="acme", site_id="US", query="ancient history",
                    result_count=5),
        at=NOW - timedelta(days=90),
    )
    rows = merchandiser.get("/health/", {"window": "24h"}).context["top"]
    assert not any(r["query"] == "ancient history" for r in rows)
