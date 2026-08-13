"""The three workbench screens, end to end through Django's test client.

These run against the LIVE database -- no mocks, per the project convention --
so they carry both marks: `django_db` for Django's tables and the `db` fixture
for csearch's. The two live in the SAME database (settings.py pins Django's
TEST name to csearch_test), which is what makes a test able to have a logged-in
user and a stored page at once.
"""

import json

import pytest
from django.test import Client
from tests.conftest import InMemoryPageRepository

from csearch.experience.model import Page, PageStatus
from csearch.experience.registry import default_registry
from csearch.experience.service import PageService
from csearch.experience.trigger import PageTrigger

pytestmark = [pytest.mark.django_db, pytest.mark.live]


@pytest.fixture()
def pages(db, monkeypatch):
    """Point the workbench at a fresh in-memory page store.

    An in-memory PageRepository, not a mock: it is a real implementation, and
    using it here keeps these tests about the VIEWS rather than about Postgres,
    which tests/experience/test_store.py already covers against the real thing.

    The `db` fixture is still required -- Services opens an engine at
    construction, and several views touch it.
    """
    from csearch.api import deps

    repo = InMemoryPageRepository()
    services = deps.get_services()
    monkeypatch.setattr(services, "pages", repo)
    # The service is swapped too, not just the store. Leaving the original would
    # mean the views READ from the in-memory repo and WROTE to Postgres, and the
    # save tests would pass while asserting against the wrong store.
    monkeypatch.setattr(
        services, "page_service", PageService(repo, default_registry())
    )
    return repo


def _page(nav, tenant="acme", site="US", status=PageStatus.ACTIVE, zones=None, profile=None):
    return Page(
        tenant_id=tenant,
        site_id=site,
        status=status,
        zones=zones or {},
        trigger=PageTrigger(page_type="category", nav_state=nav, profile=profile),
    )


# --- auth --------------------------------------------------------------------


@pytest.mark.parametrize("url", ["/inspector/", "/tree/", "/editor/"])
def test_every_screen_requires_a_login(url, pages):
    response = Client().get(url)
    assert response.status_code in (302, 403), url


def test_a_login_with_no_profile_is_REFUSED_not_defaulted(unbound, pages):
    """A default tenant would be the spoofable-tenancy hole with extra steps."""
    assert unbound.get("/inspector/").status_code == 403


# --- tenancy -----------------------------------------------------------------


def test_the_tenant_in_the_query_string_is_IGNORED(merchandiser, pages):
    """The single assertion that makes the profile model worth having.

    X-Tenant-Id is forgeable by anyone who can set a header. This proves the
    workbench does not repeat that mistake with a query parameter.
    """
    response = merchandiser.get("/inspector/", {"tenant": "globex"})
    assert response.context["ctx"].tenant == "acme"


def test_two_tenants_do_not_see_each_others_pages(merchandiser, rival, pages):
    """Trap #8 was exactly this, on the query side: two tenants sharing a
    site_id saw each other's products because the filter was missing."""
    pages.put(_page(("mens",), tenant="acme"))
    pages.put(_page(("womens",), tenant="globex"))

    mine = merchandiser.get("/tree/", {"show": "all"}).context["rows"]
    theirs = rival.get("/tree/", {"show": "all"}).context["rows"]

    assert [r["nav_state"] for r in mine] == ["mens"]
    assert [r["nav_state"] for r in theirs] == ["womens"]


def test_a_site_outside_the_profile_falls_back_rather_than_being_used(merchandiser, pages):
    """A stale bookmark is not an attack, but the unlisted site must never be
    the one queried."""
    response = merchandiser.get("/inspector/", {"site": "JP"})
    assert response.context["ctx"].site == "US"


def test_a_site_inside_the_profile_is_honoured(merchandiser, pages):
    assert merchandiser.get("/inspector/", {"site": "MX"}).context["ctx"].site == "MX"


# --- S1 inspector ------------------------------------------------------------


def test_inspector_renders_the_whole_walk(merchandiser, pages):
    response = merchandiser.get(
        "/inspector/", {"page_type": "category", "nav_state": "mens > shoes"}
    )
    assert response.status_code == 200
    assert [r["key"] for r in response.context["rows"]] == [
        "category:mens>shoes@",
        "category:mens@",
        "category:@",
    ]


def test_inspector_distinguishes_absent_from_draft(merchandiser, pages):
    """The defect this screen was built to close. 'Create a page' and 'publish
    the page you already have' are opposite fixes."""
    pages.put(_page(("mens", "shoes"), status=PageStatus.DRAFT))
    pages.put(_page(("mens",)))

    rows = merchandiser.get(
        "/inspector/", {"nav_state": "mens>shoes>running"}
    ).context["rows"]
    verdicts = {r["key"]: r["verdict"] for r in rows}
    advice = {r["key"]: r["advice"] for r in rows}

    assert verdicts["category:mens>shoes>running@"] == "absent"
    assert verdicts["category:mens>shoes@"] == "draft"
    assert verdicts["category:mens@"] == "matched"
    # The two must not read the same to a human either.
    assert advice["category:mens>shoes>running@"] != advice["category:mens>shoes@"]
    assert "publish" in advice["category:mens>shoes@"]


def test_inspector_marks_which_rows_link_to_an_edit_rather_than_a_create(
    merchandiser, pages
):
    pages.put(_page(("mens",), status=PageStatus.DRAFT))
    response = merchandiser.get("/inspector/", {"nav_state": "mens"})
    rows = {r["key"]: r for r in response.context["rows"]}
    assert rows["category:mens@"]["exists"] is True
    assert rows["category:@"]["exists"] is False


def test_as_of_changes_which_page_resolves(merchandiser, pages):
    """`as-of` is a TRIGGER, not a preview toggle. If it did not change the
    answer here, the context bar would be decoration."""
    from datetime import UTC, datetime

    pages.put(
        _page(("mens",), status=PageStatus.ACTIVE)
        .model_copy(update={"end_time": datetime(2026, 1, 1, tzinfo=UTC)})
    )
    live_then = merchandiser.get(
        "/inspector/", {"nav_state": "mens", "as_of": "2025-06-01T00:00"}
    ).context["rows"]
    live_now = merchandiser.get(
        "/inspector/", {"nav_state": "mens", "as_of": "2026-08-13T00:00"}
    ).context["rows"]

    assert {r["key"]: r["verdict"] for r in live_then}["category:mens@"] == "matched"
    assert {r["key"]: r["verdict"] for r in live_now}["category:mens@"] == "expired"


def test_an_unknown_page_type_falls_back_instead_of_500ing(merchandiser, pages):
    response = merchandiser.get("/inspector/", {"page_type": "nonsense"})
    assert response.status_code == 200
    assert response.context["page_type"] in response.context["page_types"]


# --- S2 tree -----------------------------------------------------------------


def test_tree_shows_drafts_which_list_active_could_never_have_shown(merchandiser, pages):
    """The reason PostgresPageStore had to grow list_all before this screen
    could exist."""
    pages.put(_page(("wip",), status=PageStatus.DRAFT))
    rows = merchandiser.get("/tree/", {"show": "all"}).context["rows"]
    assert [r["nav_state"] for r in rows] == ["wip"]
    assert rows[0]["node"].never_published


def test_tree_defaults_to_configured_nodes_plus_ancestors(merchandiser, pages):
    pages.put(_page(("mens", "shoes", "running")))
    rows = merchandiser.get("/tree/").context["rows"]
    assert [r["nav_state"] for r in rows] == ["mens", "mens>shoes", "mens>shoes>running"]
    assert [r["node"].configured for r in rows] == [False, False, True]


def test_tree_search_narrows_to_matching_paths(merchandiser, pages):
    pages.put(_page(("mens", "shoes")))
    pages.put(_page(("kids", "hats")))
    rows = merchandiser.get("/tree/", {"q": "kids"}).context["rows"]
    assert [r["nav_state"] for r in rows] == ["kids", "kids>hats"]


def test_tree_counts_profile_variants_on_the_node(merchandiser, pages):
    pages.put(_page(("mens",)))
    pages.put(_page(("mens",), profile="test_a"))
    rows = merchandiser.get("/tree/").context["rows"]
    assert len(rows) == 1
    assert rows[0]["node"].variant_count == 1


# --- S3/S4 editor ------------------------------------------------------------


def test_editor_renders_the_templates_zones_in_order(merchandiser, pages):
    zones = merchandiser.get("/editor/", {"page_type": "category"}).context["zones"]
    assert [z["name"] for z in zones] == [
        "header",
        "left_nav",
        "main",
        "rail",
        "footer",
    ]


def test_the_palette_per_zone_comes_from_the_template(merchandiser, pages):
    zones = {
        z["name"]: z["allowed"]
        for z in merchandiser.get("/editor/", {"page_type": "category"}).context["zones"]
    }
    assert "banner" in zones["header"]
    assert "banner" not in zones["main"]
    assert "pinned_products" in zones["main"]


def test_saving_stores_the_page_through_the_service(merchandiser, pages):
    response = merchandiser.post(
        "/editor/save/",
        {
            "page_type": "category",
            "nav_state": "mens",
            "status": "draft",
            "zones": json.dumps(
                {"main": [{"type": "pinned_products", "doc_ids": ["a!b!c"]}]}
            ),
        },
    )
    assert response.status_code == 302
    stored = pages.get_by_trigger(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens",))
    )
    assert stored is not None
    assert stored.zones["main"][0]["doc_ids"] == ["a!b!c"]


def test_saving_does_NOT_publish(merchandiser, pages):
    """Saving a page must never make it live; publishing is a deliberate act."""
    merchandiser.post(
        "/editor/save/",
        {"page_type": "category", "nav_state": "mens", "zones": json.dumps({})},
    )
    stored = pages.get_by_trigger(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens",))
    )
    assert stored.status is PageStatus.DRAFT


def test_a_widget_in_a_zone_the_template_FORBIDS_is_refused(merchandiser, pages):
    """The palette hides it, which stops an honest mistake. This stops the rest:
    a hidden option is hidden from the browser, not from a request."""
    response = merchandiser.post(
        "/editor/save/",
        {
            "page_type": "category",
            "nav_state": "mens",
            "zones": json.dumps({"main": [{"type": "banner", "headline": "nope"}]}),
        },
        follow=True,
    )
    assert pages.get_by_trigger(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens",))
    ) is None
    assert "not allowed in zone" in response.content.decode()


def test_an_undeclared_zone_is_refused(merchandiser, pages):
    merchandiser.post(
        "/editor/save/",
        {
            "page_type": "category",
            "nav_state": "mens",
            "zones": json.dumps({"nowhere": [{"type": "banner", "headline": "x"}]}),
        },
    )
    assert pages.get_by_trigger(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens",))
    ) is None


def test_an_invalid_widget_is_refused_with_the_MODELS_message(merchandiser, pages):
    """factor 1.0 is a no-op that looks configured. The rule lives on the
    pydantic model and reaches the merchandiser without being restated."""
    response = merchandiser.post(
        "/editor/save/",
        {
            "page_type": "category",
            "nav_state": "mens",
            "zones": json.dumps(
                {
                    "main": [
                        {"type": "boost_bury", "field": "brand", "value": "a", "factor": 1.0}
                    ]
                }
            ),
        },
        follow=True,
    )
    assert pages.get_by_trigger(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens",))
    ) is None
    assert "no-op" in response.content.decode()


def test_malformed_zone_json_saves_nothing_and_says_so(merchandiser, pages):
    response = merchandiser.post(
        "/editor/save/",
        {"page_type": "category", "nav_state": "mens", "zones": "{not json"},
        follow=True,
    )
    assert pages.get_by_trigger(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens",))
    ) is None
    assert "malformed" in response.content.decode()


def test_saving_is_scoped_to_the_session_tenant(merchandiser, rival, pages):
    merchandiser.post(
        "/editor/save/",
        {"page_type": "category", "nav_state": "mens", "zones": json.dumps({})},
    )
    trigger = PageTrigger(page_type="category", nav_state=("mens",))
    assert pages.get_by_trigger("acme", "US", trigger) is not None
    assert pages.get_by_trigger("globex", "US", trigger) is None


def test_the_editor_warns_about_widgets_stranded_by_a_template_change(
    merchandiser, pages
):
    """A template edit can orphan a zone. Silently dropping those widgets on the
    next save would delete a merchandiser's work without saying so."""
    pages.put(
        _page(("mens",), zones={"retired_zone": [{"type": "banner", "headline": "x"}]})
    )
    context = merchandiser.get("/editor/", {"nav_state": "mens"}).context
    assert context["orphaned"] == ["retired_zone"]


def test_deleting_removes_the_page(merchandiser, pages):
    pages.put(_page(("mens",)))
    merchandiser.post("/editor/delete/", {"page_type": "category", "nav_state": "mens"})
    assert pages.get_by_trigger(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens",))
    ) is None


def test_the_editor_ships_field_specs_derived_from_the_pydantic_models(
    merchandiser, pages
):
    """The browser renders widget forms, so the field list crosses into JS. It
    must be DERIVED, or the JS becomes a third place the schema lives."""
    specs = json.loads(merchandiser.get("/editor/").context["schemas_json"])
    boost = {f["name"]: f for f in specs["boost_bury"]}
    assert boost["factor"]["kind"] == "number"
    assert boost["field"]["required"]
    pins = {f["name"]: f for f in specs["pinned_products"]}
    assert pins["doc_ids"]["kind"] == "list"
    assert pins["doc_ids"]["picker"] is True
