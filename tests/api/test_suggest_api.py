"""The route. Note what is NOT asserted anywhere here: a bare 200."""

import pytest

pytestmark = pytest.mark.live


def _texts(r):
    return [s["text"] for s in r.json()["suggestions"]]


def test_a_suggestion_is_a_real_product_title(client, suggest_catalogue):
    r = client.get("/suggest", params={"q": "quixo"})
    assert r.status_code == 200
    texts = _texts(r)
    assert texts, "no suggestions for a prefix that is in the catalogue"
    assert all("quixo" in t.lower() for t in texts), texts


def test_every_suggestion_carries_the_doc_id_that_produced_it(client,
                                                              suggest_catalogue):
    """Without it a storefront cannot navigate straight to the product, which is
    the entire point of suggesting products rather than terms."""
    r = client.get("/suggest", params={"q": "quixo"})
    assert r.json()["suggestions"]
    assert all(s["doc_id"] for s in r.json()["suggestions"])


def test_an_excluded_product_is_never_suggested(client, suggest_catalogue):
    """The merchandiser's exclusion, through the HTTP door this time."""
    assert not any("Hidden" in t for t in _texts(
        client.get("/suggest", params={"q": "quixo"})))


def test_a_search_only_key_CAN_suggest(search_only_client, suggest_catalogue):
    """Autocomplete is a read. A storefront holds `search` alone and must be
    able to call it, or the feature is unusable where it is needed."""
    r = search_only_client.get("/suggest", params={"q": "quixo"})
    assert r.status_code == 200
    assert _texts(r)


def test_an_anonymous_caller_cannot(anonymous_client):
    assert anonymous_client.get("/suggest", params={"q": "quixo"}).status_code == 401


def test_a_short_prefix_returns_an_empty_list_not_an_error(client):
    r = client.get("/suggest", params={"q": "l"})
    assert r.status_code == 200
    assert r.json()["suggestions"] == []


def test_a_key_restricted_to_one_site_cannot_suggest_from_another(us_only_client,
                                                                  suggest_catalogue):
    """check_site applies here exactly as it does to /search: a key that names
    its sites gets 403 for one it does not list, never an empty result."""
    assert us_only_client.get(
        "/suggest", params={"q": "quixo", "site_id": "EU"}).status_code == 403
