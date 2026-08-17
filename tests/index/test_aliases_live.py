"""Telling an ALIAS from a collection, which the query API deliberately cannot.

An alias is transparent at read time -- that is the point of it, and also the
reason a destructive tool cannot tell it is about to empty the collection every
client is reading through. `tools/load_esci.py` calls `delete_by_query(*:*)`
before it writes, so pointed at a live alias target it is an outage for the
length of the load.
"""

import pytest

from csearch.index.solr import SolrAdapter

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"
ALIAS = "catalog_test_alias_probe"


@pytest.fixture()
def aliased(solr_url):
    a = SolrAdapter(solr_url)
    a.swap_alias(ALIAS, COLLECTION)
    yield a
    a.delete_alias(ALIAS)


def test_an_alias_reports_the_collection_it_points_at(aliased):
    assert aliased.aliases().get(ALIAS) == COLLECTION


def test_an_alias_disappears_when_deleted(solr_url):
    a = SolrAdapter(solr_url)
    a.swap_alias(ALIAS, COLLECTION)
    a.delete_alias(ALIAS)
    assert ALIAS not in a.aliases()


def test_the_loader_REFUSES_to_empty_a_live_alias_target(aliased):
    """The guard's entire value is saying no, so the test is that it raises --
    asserting it runs cleanly would prove the opposite of what is wanted."""
    from tools.load_esci import _refuse_to_wipe_a_live_alias

    with pytest.raises(SystemExit) as e:
        _refuse_to_wipe_a_live_alias(aliased, COLLECTION)
    # It must name the alias and the way out, or an operator learns only that
    # something is forbidden.
    assert ALIAS in str(e.value)
    assert "swap" in str(e.value)


def test_the_loader_REFUSES_the_ALIAS_NAME_too(aliased):
    """🔴 The hole in the first version of this guard, caught by a review of the
    command before it ran rather than by this file.

    Solr resolves an alias on WRITE as well as read, so passing the alias name
    empties whatever it points at. The original guard inspected only alias
    TARGETS, so `--collection catalog_live` sailed through it and would have
    wiped the live index.

    Two names reach one collection, so the guard needs a test per NAME -- not
    per case the author happened to picture.
    """
    from tools.load_esci import _refuse_to_wipe_a_live_alias

    with pytest.raises(SystemExit) as e:
        _refuse_to_wipe_a_live_alias(aliased, ALIAS)
    assert COLLECTION in str(e.value), "it must say what the alias resolves to"


def test_a_collection_with_no_alias_is_allowed(aliased):
    """The guard must not refuse everything. `catalog_esci_v1` is a plain
    collection, so loading it stays as easy as it was."""
    from tools.load_esci import _refuse_to_wipe_a_live_alias

    _refuse_to_wipe_a_live_alias(aliased, "catalog_esci_v1")
