"""Solr field flags are INHERITED from the fieldType, and every tool that
forgets it produces a plausible, wrong answer.

`/schema/fields` returns only the attributes set on the FIELD. This schema sets
`docValues="true"` on <fieldType name="string"> and on every point type, so a
reader that looks at the field entry alone reports docValues=no for tenant_id,
availability_s, brand_exact and category_paths -- all of which Solr's own Luke
handler reports as `D`.

That single wrong column reached the attribute-schema spec and then a consult,
which called the partition key a memory bomb and made "fixing" it priority one.
It was never broken.
"""

from csearch.index.schema_flags import FieldFlags, effective, resolve_flags

TYPES = {
    "string": {"name": "string", "class": "solr.StrField", "docValues": True},
    "boolean": {"name": "boolean", "class": "solr.BoolField"},
    "text_en": {"name": "text_en", "class": "solr.TextField"},
}


def test_a_flag_set_on_the_field_wins():
    spec = {"name": "display_min_s", "type": "string", "indexed": False,
            "stored": True}
    assert effective(spec, TYPES, "indexed") is False


def test_a_flag_absent_from_the_field_falls_back_to_the_fieldtype():
    """The whole point. tenant_id never says docValues; its type does."""
    spec = {"name": "tenant_id", "type": "string", "indexed": True,
            "stored": True}
    assert effective(spec, TYPES, "docValues") is True


def test_a_flag_absent_from_both_is_false():
    spec = {"name": "exclude_from_search_b", "type": "boolean",
            "indexed": True, "stored": False}
    assert effective(spec, TYPES, "docValues") is False


def test_a_field_explicitly_disabling_an_inherited_flag_wins():
    """Inheritance must not be a one-way ratchet, or a field can never opt out."""
    spec = {"name": "odd_one", "type": "string", "indexed": True,
            "stored": True, "docValues": False}
    assert effective(spec, TYPES, "docValues") is False


def test_an_unknown_fieldtype_does_not_explode():
    spec = {"name": "mystery", "type": "not_declared", "indexed": True}
    assert effective(spec, TYPES, "docValues") is False


def test_resolve_flags_returns_the_three_that_matter():
    spec = {"name": "tenant_id", "type": "string", "indexed": True,
            "stored": True}
    assert resolve_flags(spec, TYPES) == FieldFlags(
        indexed=True, stored=True, doc_values=True
    )


def test_in_place_updatable_requires_docvalues_only():
    """Solr's rule: a field can be updated in place only when it is NOT indexed,
    NOT stored, and HAS docValues. Anything else forces a full document
    reconstruction, which is where silent field loss comes from."""
    inv_total = FieldFlags(indexed=False, stored=False, doc_values=True)
    availability = FieldFlags(indexed=True, stored=True, doc_values=True)
    title_es = FieldFlags(indexed=True, stored=False, doc_values=False)

    assert inv_total.in_place_updatable is True
    assert availability.in_place_updatable is False
    assert title_es.in_place_updatable is False


def test_survives_reconstruction_needs_stored_or_docvalues():
    """An atomic update rebuilds the document from the index. A field Solr
    cannot read back is dropped, and nothing reports it."""
    title_es = FieldFlags(indexed=True, stored=False, doc_values=False)
    title_en = FieldFlags(indexed=True, stored=True, doc_values=False)
    inv_total = FieldFlags(indexed=False, stored=False, doc_values=True)

    assert title_es.survives_reconstruction is False
    assert title_en.survives_reconstruction is True
    assert inv_total.survives_reconstruction is True
