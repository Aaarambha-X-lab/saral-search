"""Lane A step 7, the first genuine ML addition.

Two kinds of test here, and the split matters. The behavioural rules -- refuse
below a floor, refuse a coin-flip, show your working -- are checked against a
stub embedder, so they cannot be flaky. Whether e5 can actually tell a fan from
a dress is a `live` test against the real model, because a stub proving a model
works would be proving nothing.
"""

import pytest

from csearch.enrich.classify import DEFAULT_DESCRIPTORS, ZeroShotClassifier


class StubEmbedder:
    """Returns a fixed vector per text. Not a mock of the classifier's logic --
    the cosine, the thresholds and the ordering are all real."""

    def __init__(self, vectors: dict[str, list[float]]):
        self.vectors = vectors
        self.calls: list[str] = []

    def embed_query(self, text: str) -> list[float]:
        self.calls.append(text)
        return self.vectors.get(text, [0.0, 0.0, 1.0])


def build(query_vec, apparel, electronics, **kw) -> ZeroShotClassifier:
    descriptors = {"apparel": "A", "electronics": "E"}
    stub = StubEmbedder({"q": query_vec, "A": apparel, "E": electronics})
    return ZeroShotClassifier(stub, descriptors=descriptors, **kw)


def test_a_clear_winner_is_classified():
    c = build([1.0, 0.0], [1.0, 0.0], [0.0, 1.0], min_score=0.5, min_margin=0.1)
    result = c.classify("q")
    assert result.product_type == "apparel"
    assert result.confident is True


def test_a_score_below_the_floor_is_refused():
    """Everything is 'closest to' something. Without an absolute floor a garden
    hose is classified as apparel with a straight face."""
    c = build([1.0, 1.0], [1.0, -0.9], [-0.9, 1.0], min_score=0.95, min_margin=0.0)
    assert c.classify("q").product_type is None


def test_a_coin_flip_is_refused_even_when_both_scores_are_high():
    """0.71 apparel against 0.70 electronics is not a classification. A wrong
    product_type silently changes which attribute policy applies to the whole
    product, so the failure is invisible and wide."""
    c = build([1.0, 1.0], [1.0, 0.99], [0.99, 1.0], min_score=0.1, min_margin=0.05)
    result = c.classify("q")
    assert result.product_type is None
    assert result.margin < 0.05


def test_a_refusal_still_reports_its_numbers():
    """'Not confident, and here is how close it was' is actionable. A bare None
    is not, and a merchandiser cannot act on it."""
    c = build([1.0, 1.0], [1.0, 0.99], [0.99, 1.0], min_score=0.1, min_margin=0.5)
    result = c.classify("q")
    assert result.product_type is None
    assert result.runner_up is not None
    assert result.score > 0


def test_empty_text_is_refused_without_calling_the_model():
    stub = StubEmbedder({})
    c = ZeroShotClassifier(stub, descriptors={"apparel": "A"})
    assert c.classify("   ").product_type is None
    assert stub.calls == [], "an empty title must not cost an inference"


def test_descriptor_vectors_are_cached():
    """One encode per descriptor for the life of the classifier, not one per
    product. At 1M products the difference is the whole cost of the step."""
    stub = StubEmbedder({"q": [1.0, 0.0], "A": [1.0, 0.0], "E": [0.0, 1.0]})
    c = ZeroShotClassifier(stub, descriptors={"apparel": "A", "electronics": "E"})
    for _ in range(5):
        c.classify("q")
    assert stub.calls.count("A") == 1
    assert stub.calls.count("E") == 1


def test_mismatched_vector_lengths_score_zero_rather_than_raising():
    """A model swap that changes dimensions must not take ingestion down."""
    c = build([1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0], min_score=0.0,
              min_margin=0.0)
    assert c.classify("q").score >= 0.0


# ---------- the real model ----------

@pytest.mark.live
def test_the_real_model_separates_obviously_different_products():
    """A stub proving a model works proves nothing. This is the only test that
    says anything about whether zero-shot classification is viable at all."""
    import pathlib

    model_dir = pathlib.Path("models/multilingual-e5-small-onnx")
    if not (model_dir / "model.onnx").exists():
        pytest.skip("e5 model not present")

    from csearch.enrich.embedder import TextEmbedder

    c = ZeroShotClassifier(TextEmbedder(model_dir), min_score=0.0, min_margin=0.0)

    fan = c.classify("Panasonic WhisperCeiling 110 CFM Bathroom Ceiling Fan")
    dress = c.classify("Womens Floral Summer Midi Dress Cotton")

    assert fan.product_type != dress.product_type, (
        f"e5 put a ceiling fan ({fan.product_type} @ {fan.score:.3f}) and a "
        f"dress ({dress.product_type} @ {dress.score:.3f}) in the same class, "
        "so zero-shot classification is not viable with these descriptors"
    )
    assert dress.product_type == "apparel", (
        f"a floral midi dress classified as {dress.product_type}"
    )


@pytest.mark.live
def test_the_real_models_scores_are_reportable():
    """The differentiator is that the recommendation explains itself. If the
    margins are all ~0 the numbers are not worth showing a merchandiser."""
    import pathlib

    model_dir = pathlib.Path("models/multilingual-e5-small-onnx")
    if not (model_dir / "model.onnx").exists():
        pytest.skip("e5 model not present")

    from csearch.enrich.embedder import TextEmbedder

    c = ZeroShotClassifier(TextEmbedder(model_dir), min_score=0.0, min_margin=0.0)
    result = c.classify("Stainless Steel Kitchen Mixing Bowl Set")

    assert 0.0 < result.score <= 1.0
    assert result.product_type in DEFAULT_DESCRIPTORS
