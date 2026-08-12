import math
import pathlib

import pytest

from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType

MODEL_DIR = pathlib.Path("models/multilingual-e5-small-onnx")
pytestmark = pytest.mark.skipif(
    not (MODEL_DIR / "model.onnx").exists(),
    reason="run ./ops/bin/fetch-models.sh first",
)


def _doc(title: str, brand: str | None = "Nike") -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id="p1", sku="S1"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": title}, brand=brand),
    )


def test_embeds_to_the_schema_dimension():
    """Schema field knn_384 is 384-dim. A mismatch is an indexing failure."""
    from csearch.enrich.embedder import TextEmbedder

    docs = TextEmbedder(MODEL_DIR).run([_doc("Running Shoe")])
    assert len(docs[0].derived.text_vector) == 384


def test_vectors_are_normalised():
    from csearch.enrich.embedder import TextEmbedder

    v = TextEmbedder(MODEL_DIR).run([_doc("Running Shoe")])[0].derived.text_vector
    assert math.isclose(sum(x * x for x in v) ** 0.5, 1.0, rel_tol=1e-4)


def test_document_text_uses_a_template_not_raw_description():
    """Templated text avoids semantic dilution from long marketing copy."""
    from csearch.enrich.embedder import TextEmbedder

    e = TextEmbedder(MODEL_DIR)
    text = e.document_text(_doc("Running Shoe"))
    assert "Running Shoe" in text and "Nike" in text
    assert text.startswith("passage: ")


def test_query_text_uses_the_query_prefix():
    from csearch.enrich.embedder import TextEmbedder

    assert TextEmbedder(MODEL_DIR).query_text("zapatos") == "query: zapatos"


def test_spanish_query_retrieves_english_product():
    """The wedge, as a test. Cosine similarity must rank the right product first."""
    from csearch.enrich.embedder import TextEmbedder

    e = TextEmbedder(MODEL_DIR)
    products = [_doc("Nike Air Zoom Running Shoe"), _doc("Wireless Bluetooth Headphones", None)]
    vecs = [d.derived.text_vector for d in e.run(products)]
    qv = e.embed_query("zapatos para correr")
    sims = [sum(a * b for a, b in zip(qv, v, strict=True)) for v in vecs]
    assert sims[0] > sims[1], f"Spanish query failed to match the shoe: {sims}"


def test_batch_returns_one_vector_per_document():
    from csearch.enrich.embedder import TextEmbedder

    docs = TextEmbedder(MODEL_DIR).run([_doc("Shoe"), _doc("Sock"), _doc("Hat")])
    assert all(len(d.derived.text_vector) == 384 for d in docs)
    assert docs[0].derived.text_vector != docs[1].derived.text_vector
