import pytest
from tests.api.conftest import TENANT

pytestmark = pytest.mark.live


def test_health_reports_every_dependency(client):
    body = client.get("/health").json()
    assert body["postgres"] is True
    assert body["solr"] is True
    assert body["collection"]


def test_search_returns_the_layout(client, seeded):
    body = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert body["layout"][0]["slot"] == "main"
    assert body["total"] >= 2


def test_search_reports_which_rules_fired_and_what_ran(client, seeded):
    """diag is the explainability payload, not a debug afterthought."""
    body = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert "rules_fired" in body["diag"]
    assert [s["name"] for s in body["diag"]["stages"]][:2] == ["parse", "synonyms"]


def test_no_stage_errored(client, seeded):
    """PipelineRunner swallows stage exceptions into diag, so a broken stage
    still returns 200. Asserting on the response alone would miss it."""
    body = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert [s for s in body["diag"]["stages"] if "error" in s] == []


def test_match_mode_is_accepted_and_actually_applied(client, seeded):
    strict = client.post(
        "/search", json={"q": "running sandal", "match_mode": "all"}, headers=TENANT
    ).json()
    loose = client.post(
        "/search", json={"q": "running sandal", "match_mode": "any"}, headers=TENANT
    ).json()
    assert strict["total"] == 0 and loose["total"] == 3


def test_an_unknown_match_mode_is_422_not_500(client):
    r = client.post("/search", json={"q": "x", "match_mode": "fuzzy"}, headers=TENANT)
    assert r.status_code == 422


def test_did_you_mean_appears_only_on_zero_results(client, seeded):
    hit = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert hit["did_you_mean"] is None
    miss = client.post("/search", json={"q": "runing"}, headers=TENANT).json()
    assert miss["total"] == 0 and miss["did_you_mean"] == "running"


def test_refinements_are_returned(client, seeded):
    body = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert isinstance(body["refinements"], list)


def test_health_fails_when_the_schema_is_missing(client, services):
    """MEASURED: the real database had ZERO tables while the service answered
    searches with HTTP 200, because PipelineRunner swallows stage errors into
    diag. `SELECT 1` was green throughout. Health must check the SCHEMA."""
    from csearch.fragments.schema import metadata

    metadata.drop_all(services.engine)
    try:
        body = client.get("/health").json()
        assert body["postgres"] is False
        assert "rules" in body["missing_tables"]
    finally:
        metadata.create_all(services.engine)


def test_health_distinguishes_missing_schema_from_a_dead_database(client):
    """Two different problems with two different fixes: run init-db.sh, versus
    the database is down. Collapsing them into one boolean hides which."""
    body = client.get("/health").json()
    assert body["postgres"] is True and body["missing_tables"] == []


def test_the_console_is_served_at_the_root(client):
    """A deployment where the API works and the UI 404s looks identical to a
    working one until somebody opens a browser."""
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    # Assert on what makes this page THE CONSOLE -- its query box and its search
    # control -- not on the brand name. This assertion used to be `"saral" in
    # r.text`, which meant renaming the product to Anvi failed a test about
    # routing. A brand string is not evidence that the right page was served.
    assert 'id="q"' in r.text and 'id="go"' in r.text


def test_the_console_never_interpolates_api_data_into_markup(client):
    """Product titles come from third-party feeds. The console builds DOM nodes
    and sets textContent; an innerHTML assignment here would be an XSS vector
    fed by whoever supplies the catalogue."""
    body = client.get("/").text
    assert "innerHTML" not in body


def test_health_reports_a_missing_PAGES_table(client, services):
    """MEASURED ON PRODUCTION 2026-08-13: `pages` did not exist on VPS3 and
    /health answered all-green for a day, because the required set named only
    fragments, rules and synonyms.

    PageStage records its exception in diag and keeps going (PipelineRunner's
    design), so every page-based merchandising rule silently did nothing while
    search looked perfectly healthy. This is the same failure the test above
    exists for, in the one table that test does not cover.

    Dropping ONLY `pages` -- not the whole schema -- is what makes this
    discriminating: it fails if `pages` is absent from the required set, and
    passes for the wrong reason if the whole schema is dropped instead.
    """
    from csearch.experience.schema import pages

    pages.drop(services.engine)
    try:
        body = client.get("/health").json()
        assert "pages" in body["missing_tables"], (
            "health did not notice a missing `pages` table; merchandising would "
            "silently do nothing while this reported healthy"
        )
        assert body["postgres"] is False
    finally:
        pages.create(services.engine)
