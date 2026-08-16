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

from csearch.index.solr import NotInPlaceUpdatableError, SolrAdapter

# Mirrors the deployed schema, in the shape Solr's schema API returns it, so the
# test states the constraint it protects rather than asking the thing it guards.
# Flags are set explicitly here; inheritance from the fieldType is covered by
# tests/index/test_schema_flags.py.
CONCRETE = {
    "inv_total_i": {"name": "inv_total_i", "type": "pint",
                    "indexed": False, "stored": False, "docValues": True},
    "views_30d_i": {"name": "views_30d_i", "type": "pint",
                    "indexed": False, "stored": False, "docValues": True},
    "rating_bayes_f": {"name": "rating_bayes_f", "type": "pfloat",
                       "indexed": True, "stored": False, "docValues": True},
    "availability_s": {"name": "availability_s", "type": "string",
                       "indexed": True, "stored": True, "docValues": True},
    "title_es": {"name": "title_es", "type": "text_es",
                 "indexed": True, "stored": True, "docValues": False},
}
# price_grp_f_* and attr_* exist ONLY as patterns. A guard that consults
# concrete fields alone reports every one of them unknown and, failing closed,
# refuses the entire fast lane.
DYNAMIC = {
    "price_grp_f_*": {"name": "price_grp_f_*", "type": "pfloat",
                      "indexed": False, "stored": False, "docValues": True},
    "price_flt_f_*": {"name": "price_flt_f_*", "type": "pfloat",
                      "indexed": True, "stored": False, "docValues": True},
}
TYPES = {
    "pint": {"name": "pint", "docValues": True},
    "pfloat": {"name": "pfloat", "docValues": True},
    "string": {"name": "string", "docValues": True},
    "text_es": {"name": "text_es"},
}


@pytest.fixture
def adapter():
    a = SolrAdapter("http://localhost:8983/solr")
    a._flags = (CONCRETE, DYNAMIC, TYPES)  # no network in a unit test
    return a


def test_a_dynamic_field_resolves_through_its_pattern(adapter, monkeypatch):
    """price_grp_f_trade is not a concrete field. Refusing it would refuse every
    price update the fast lane exists to make."""
    monkeypatch.setattr(adapter._client, "post",
                        lambda *a, **k: type("R", (), {"raise_for_status": lambda s: None})())
    adapter.patch("acme!US!SKU1", {"price_grp_f_trade": 9.99}, "catalog")


def test_the_indexed_half_of_the_price_split_is_still_refused(adapter):
    """price_flt_f_* is indexed, so it is Lane A's to write. Accepting it here
    would reconstruct the document on every price tick."""
    with pytest.raises(NotInPlaceUpdatableError):
        adapter.patch("acme!US!SKU1", {"price_flt_f_trade": 9.99}, "catalog")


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


def test_rating_is_refused_now_that_it_is_indexed(adapter):
    """The field audit traded rating_bayes_f's in-place updatability for
    filterability ("4+ stars"), because ratings move slowly. The guard must
    follow that decision rather than a memory of the old shape."""
    with pytest.raises(NotInPlaceUpdatableError):
        adapter.patch("acme!US!SKU1", {"rating_bayes_f": 4.4}, "catalog")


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
