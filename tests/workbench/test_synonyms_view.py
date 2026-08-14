"""S8 · Synonyms.

Synonyms ONLY. The screens spec defers the rules half deliberately: pin/bury/
boost are already widget types on a page, so a rules UI would teach a mental
model the product is removing.
"""

import pytest

from csearch.rules.model import SynonymSet

pytestmark = [pytest.mark.django_db, pytest.mark.live]


@pytest.fixture()
def store(db):
    from csearch.api import deps

    return deps.get_services().synonyms


def test_the_screen_requires_a_login(db):
    from django.test import Client

    assert Client().get("/synonyms/").status_code in (302, 403)


def test_existing_sets_are_listed(merchandiser, store):
    store.put(SynonymSet(set_id="footwear", tenant_id="acme", terms=["shoe", "sneaker"]))
    response = merchandiser.get("/synonyms/")
    assert [s.set_id for s in response.context["sets"]] == ["footwear"]
    assert "sneaker" in response.content.decode()


def test_a_DISABLED_set_is_still_listed_so_it_can_be_re_enabled(merchandiser, store):
    """It is invisible to the query pipeline, so this screen is the only place
    it can be found and switched back on."""
    store.put(
        SynonymSet(set_id="off", tenant_id="acme", terms=["a", "b"], enabled=False)
    )
    response = merchandiser.get("/synonyms/")
    assert [s.set_id for s in response.context["sets"]] == ["off"]
    assert "disabled" in response.content.decode()


def test_creating_a_set_stores_it(merchandiser, store):
    response = merchandiser.post(
        "/synonyms/save/",
        {"set_id": "footwear", "expansion": "equivalent",
         "terms": "shoe\nsneaker\ntrainer", "enabled": "on"},
    )
    assert response.status_code == 302
    stored = store.get("acme", "footwear")
    assert stored.terms == ["shoe", "sneaker", "trainer"]
    assert stored.enabled is True


def test_blank_lines_in_terms_are_dropped(merchandiser, store):
    """An empty term expands every query by nothing, at query cost."""
    merchandiser.post(
        "/synonyms/save/",
        {"set_id": "f", "expansion": "equivalent", "terms": "shoe\n\n  \nsneaker\n",
         "enabled": "on"},
    )
    assert store.get("acme", "f").terms == ["shoe", "sneaker"]


def test_an_EQUIVALENT_set_with_one_term_is_refused_with_the_MODELS_message(
    merchandiser, store
):
    """One term expands to itself and only costs query time. The rule lives on
    the pydantic model and surfaces here without being restated."""
    response = merchandiser.post(
        "/synonyms/save/",
        {"set_id": "lonely", "expansion": "equivalent", "terms": "shoe", "enabled": "on"},
        follow=True,
    )
    assert store.get("acme", "lonely") is None
    assert "at least two terms" in response.content.decode()


def test_a_ONE_WAY_set_without_a_source_is_refused(merchandiser, store):
    response = merchandiser.post(
        "/synonyms/save/",
        {"set_id": "oneway", "expansion": "one_way", "terms": "shoe\nsneaker",
         "source": "", "enabled": "on"},
        follow=True,
    )
    assert store.get("acme", "oneway") is None
    assert "source" in response.content.decode()


def test_a_one_way_set_with_a_source_is_accepted(merchandiser, store):
    merchandiser.post(
        "/synonyms/save/",
        {"set_id": "oneway", "expansion": "one_way", "terms": "shoe\nsneaker",
         "source": "trainers", "enabled": "on"},
    )
    stored = store.get("acme", "oneway")
    assert stored.expansion == "one_way" and stored.source == "trainers"


def test_saving_DISABLED_says_so_because_it_will_not_expand_anything(
    merchandiser, store
):
    """A merchandiser who saves and sees nothing change must be told why."""
    response = merchandiser.post(
        "/synonyms/save/",
        {"set_id": "f", "expansion": "equivalent", "terms": "a\nb"},
        follow=True,
    )
    assert store.get("acme", "f").enabled is False
    assert "DISABLED" in response.content.decode()


def test_the_editor_loads_an_existing_set(merchandiser, store):
    store.put(SynonymSet(set_id="footwear", tenant_id="acme", terms=["shoe", "sneaker"]))
    context = merchandiser.get("/synonyms/", {"edit": "footwear"}).context
    assert context["current"].set_id == "footwear"
    assert context["terms_text"] == "shoe\nsneaker"


def test_a_failing_query_PREFILLS_the_editor(merchandiser, store):
    """Screens spec: a zero-result query links here prefilled. A screen you
    cannot reach from the screen that found the problem does not get used."""
    context = merchandiser.get("/synonyms/", {"q": "trainers"}).context
    assert context["prefill"] == "trainers"
    assert context["terms_text"] == "trainers"


def test_query_health_LINKS_to_the_synonym_editor(merchandiser, db):
    """The cross-link itself, asserted on the rendered page -- a link that only
    exists in a spec is not a link."""
    from csearch.api import deps
    from csearch.observe.querylog import QueryRecord

    deps.get_services().query_log.record(
        QueryRecord(tenant_id="acme", site_id="US", query="trainers", result_count=0)
    )
    body = merchandiser.get("/health/").content.decode()
    assert "/synonyms/" in body and "trainers" in body


def test_synonyms_are_tenant_scoped(merchandiser, rival, store):
    store.put(SynonymSet(set_id="ours", tenant_id="acme", terms=["a", "b"]))
    assert rival.get("/synonyms/").context["sets"] == []


def test_a_save_is_AUDITED_against_the_workbench_user(merchandiser, db):
    from csearch.api import deps

    merchandiser.post(
        "/synonyms/save/",
        {"set_id": "footwear", "expansion": "equivalent", "terms": "a\nb", "enabled": "on"},
    )
    events = deps.get_services().audit.history("acme", object_type="synonym_set")
    assert len(events) == 1
    assert events[0].actor_kind.value == "workbench"
    assert events[0].actor_id == "merch"


def test_arriving_from_query_health_SUGGESTS_a_set_id(merchandiser, store):
    """Otherwise the flow starts by asking the merchandiser to invent an
    identifier, which is friction on the one path the cross-link exists for."""
    context = merchandiser.get("/synonyms/", {"q": "Winter Trainers!"}).context
    assert context["suggested_id"] == "winter-trainers"


def test_editing_an_existing_set_keeps_ITS_id_not_a_suggestion(merchandiser, store):
    store.put(SynonymSet(set_id="footwear", tenant_id="acme", terms=["a", "b"]))
    body = merchandiser.get("/synonyms/", {"edit": "footwear", "q": "boots"}).content.decode()
    assert 'value="footwear"' in body
