"""An atomic update that is not in-place silently destroys fields.

Solr performs a true in-place update only when every target field is
docValues-only. Given any other field it reconstructs the whole document from
the index -- and a field it cannot read back is dropped, with no error and no
log line.

Four field groups in this schema are exposed: title_es, brand_text, attr_t_*
and exclude_from_search_b are all indexed with neither stored nor docValues.
exclude_from_search_b is the dangerous one: losing it un-hides a product a
merchandiser deliberately excluded.

The schema comment at managed-schema.xml already says "vectors: MUST be stored,
or atomic updates destroy them". The trap was found once, fixed for one field,
and never generalised.
"""

import pytest

from csearch.index.schema_flags import FieldFlags
from csearch.index.solr import NotInPlaceUpdatableError, SolrAdapter

# Mirrors the deployed schema. Kept literal rather than fetched so the test
# states the constraint it is protecting instead of asking the thing it guards.
FLAGS = {
    "inv_total_i": FieldFlags(indexed=False, stored=False, doc_values=True),
    "rating_bayes_f": FieldFlags(indexed=False, stored=False, doc_values=True),
    "views_30d_i": FieldFlags(indexed=False, stored=False, doc_values=True),
    "availability_s": FieldFlags(indexed=True, stored=True, doc_values=True),
    "title_es": FieldFlags(indexed=True, stored=False, doc_values=False),
}


@pytest.fixture
def adapter():
    a = SolrAdapter("http://localhost:8983/solr")
    a._flags = FLAGS  # the guard reads this; no network in a unit test
    return a


def test_a_docvalues_only_field_is_allowed(adapter, monkeypatch):
    sent = {}

    def fake_post(url, json):
        sent["url"], sent["body"] = url, json

        class R:
            def raise_for_status(self):
                return None

        return R()

    monkeypatch.setattr(adapter._client, "post", fake_post)
    adapter.patch("acme!US!SKU1", {"inv_total_i": 7}, "catalog")

    assert sent["body"] == [{"id": "acme!US!SKU1", "inv_total_i": {"set": 7}}]


def test_an_indexed_field_is_refused(adapter):
    """availability_s is indexed and stored. Setting it here would reconstruct
    the document and take title_es, brand_text and exclude_from_search_b with
    it."""
    with pytest.raises(NotInPlaceUpdatableError) as exc:
        adapter.patch("acme!US!SKU1", {"availability_s": "out_of_stock"}, "catalog")
    assert "availability_s" in str(exc.value)


def test_the_error_names_the_fields_that_would_be_destroyed(adapter):
    """A message that says only 'not updatable' sends the reader to the wrong
    problem. The cost of the mistake is the other fields, not this one."""
    with pytest.raises(NotInPlaceUpdatableError) as exc:
        adapter.patch("acme!US!SKU1", {"title_es": "hola"}, "catalog")
    message = str(exc.value)
    assert "title_es" in message
    assert "exclude_from_search_b" in message, (
        "the message must name what gets destroyed, not only what was refused"
    )


def test_a_mixed_update_is_refused_whole(adapter):
    """One ineligible field poisons the batch: Solr reconstructs the document
    for the whole update, so the eligible fields do not make it safe."""
    with pytest.raises(NotInPlaceUpdatableError):
        adapter.patch(
            "acme!US!SKU1",
            {"inv_total_i": 7, "availability_s": "out_of_stock"},
            "catalog",
        )


def test_an_unknown_field_is_refused_rather_than_assumed_safe(adapter):
    """Failing open here means a typo'd field name reconstructs the document."""
    with pytest.raises(NotInPlaceUpdatableError):
        adapter.patch("acme!US!SKU1", {"not_a_field": 1}, "catalog")


def test_nothing_is_sent_to_solr_when_the_guard_refuses(adapter, monkeypatch):
    """A guard that raises AFTER the write has already gone out is decoration."""
    calls = []
    monkeypatch.setattr(adapter._client, "post",
                        lambda *a, **k: calls.append(a) or None)
    with pytest.raises(NotInPlaceUpdatableError):
        adapter.patch("acme!US!SKU1", {"availability_s": "x"}, "catalog")
    assert calls == []
