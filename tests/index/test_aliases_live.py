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


# ---------- batched faceting ----------

def test_faceting_many_fields_agrees_with_faceting_them_one_by_one(solr_url):
    """The batched call must not be a different question. Same counts, or the
    workbench and the CLI would disagree depending on which one they used."""
    from csearch.model.document import CPD, Attribute, Content, Identity, Scope
    from csearch.model.enums import RecordType

    a = SolrAdapter(solr_url)
    a.delete_by_query(COLLECTION, "*:*")
    docs = [
        CPD(identity=Identity(record_type=RecordType.SIMPLE, product_id=f"F{i}",
                              sku=f"F{i}"),
            scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                        locale="en-US"),
            content=Content(title={"en-US": f"batched {i}"}, brand=f"B{i % 3}"),
            attributes=[Attribute(key="material", value=["wool", "silk"][i % 2])])
        for i in range(10)
    ]
    a.upsert(docs, COLLECTION)
    a.commit(COLLECTION)
    try:
        fields = ["brand_exact", "attr_s_material"]
        batched = a.facet_values_many(fields, COLLECTION)
        one_by_one = {f: a.facet_values(f, COLLECTION) for f in fields}
        assert batched == one_by_one
        # Discriminating: if the fixture stopped producing counts, the equality
        # above would hold trivially between two empty dicts.
        assert batched["attr_s_material"] == {"wool": 5, "silk": 5}
    finally:
        a.delete_by_query(COLLECTION, "*:*")


def test_faceting_no_fields_is_not_a_request_at_all(solr_url):
    """Guards the empty case: a tenant with no candidates must get {} rather
    than a Solr query with no facet.field, which returns every document."""
    assert SolrAdapter(solr_url).facet_values_many([], COLLECTION) == {}
