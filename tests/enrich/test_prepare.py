"""Lane A steps 6-9 over one document.

No SQL and no Solr here, deliberately: `tests/test_layering.py` forbids enrich/
from importing sqlalchemy, so the preparer takes an injected policy resolver and
the composition root is what binds it to the registry store.
"""

from csearch.enrich.prepare import DocumentPreparer
from csearch.model.document import CPD, Attribute, Content, Identity, Scope
from csearch.model.enums import RecordType
from csearch.registry.model import AttributeDef, AttributePolicy


def product(*attrs: Attribute) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id="P1",
                          sku="SKU1"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "A Title"}, brand="Acme"),
        attributes=list(attrs),
    )


def resolver(*defs: AttributeDef):
    policy = AttributePolicy(definitions={d.key: d for d in defs})
    return lambda tenant_id, product_type, category_paths: policy


def test_attribute_keys_are_normalised():
    """The concrete bug: a tenant sending `color` got a field nobody faceted,
    because the default facet set named `attr_s_color` and normalisation did not
    exist."""
    prep = DocumentPreparer(policy_resolver=resolver())
    doc, _ = prep.prepare(product(Attribute(key="Color", value="Navy")))
    assert doc.attributes[0].key == "colour"


def test_attribute_values_are_canonicalised():
    prep = DocumentPreparer(policy_resolver=resolver())
    doc, _ = prep.prepare(product(Attribute(key="capacity", value="16gb")))
    assert doc.attributes[0].value == "16 GB"


def test_a_colour_family_attribute_is_derived():
    """A swatch facet cannot offer 400 shades. The family is a NEW attribute,
    not a replacement: a shopper filtering 'navy' must still find navy."""
    prep = DocumentPreparer(policy_resolver=resolver())
    doc, _ = prep.prepare(product(Attribute(key="colour", value="navy")))
    keys = {a.key: a.value for a in doc.attributes}
    assert keys["colour"] == "navy"
    assert keys["colour_family"] == "blue"


def test_an_unknown_colour_derives_no_family():
    """None rather than a guess: a wrong family is invisible to everyone except
    the shopper who filtered by it."""
    prep = DocumentPreparer(policy_resolver=resolver())
    doc, _ = prep.prepare(product(Attribute(key="colour", value="chartreuse")))
    assert all(a.key != "colour_family" for a in doc.attributes)


def test_derived_keys_are_written_onto_the_document():
    prep = DocumentPreparer(policy_resolver=resolver())
    doc, _ = prep.prepare(product(Attribute(key="colour", value="navy")))
    assert doc.identity.rollup_key
    assert doc.derived.completeness_score > 0


def test_the_policy_is_resolved_and_returned():
    prep = DocumentPreparer(policy_resolver=resolver(
        AttributeDef(tenant_id="acme", key="colour")))
    _, policy = prep.prepare(product(Attribute(key="colour", value="navy")))
    assert policy is not None
    assert policy.for_key("colour") is not None


def test_without_a_resolver_the_policy_is_None_not_an_empty_one():
    """🔴 An empty policy means 'the registry governs nothing, project nothing'.
    None means 'there is no registry, use the pre-registry path'. Collapsing the
    two would empty every document's attributes the moment the registry is
    unreachable."""
    prep = DocumentPreparer(policy_resolver=None)
    _, policy = prep.prepare(product(Attribute(key="colour", value="navy")))
    assert policy is None


def test_a_failing_resolver_falls_back_rather_than_losing_the_document():
    """Ingestion must not stop because the registry is down. It must say so."""
    def boom(*args):
        raise RuntimeError("registry unreachable")

    prep = DocumentPreparer(policy_resolver=boom)
    doc, policy = prep.prepare(product(Attribute(key="colour", value="navy")))
    assert policy is None
    assert doc.meta.provenance.get("policy_error")


def test_classification_sets_a_product_type_when_confident():
    class Sure:
        def classify(self, text):
            from csearch.enrich.classify import Classification
            return Classification("appliances", 0.91, "electronics", 0.2)

    prep = DocumentPreparer(policy_resolver=resolver(), classifier=Sure())
    doc, _ = prep.prepare(product())
    assert doc.meta.enrichment["product_type"] == "appliances"


def test_an_unconfident_classification_records_the_refusal_not_a_guess():
    class Unsure:
        def classify(self, text):
            from csearch.enrich.classify import Classification
            return Classification(None, 0.71, "electronics", 0.01)

    prep = DocumentPreparer(policy_resolver=resolver(), classifier=Unsure())
    doc, _ = prep.prepare(product())
    assert "product_type" not in doc.meta.enrichment
    assert doc.meta.enrichment["product_type_refused"] == "electronics@0.710"


def test_preparation_does_not_mutate_the_document_it_was_given():
    """The caller may still hold the original -- reindex assembles once and
    could reasonably reuse it."""
    original = product(Attribute(key="Color", value="Navy"))
    prep = DocumentPreparer(policy_resolver=resolver())
    prep.prepare(original)
    assert original.attributes[0].key == "Color"
