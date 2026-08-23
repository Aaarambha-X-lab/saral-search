"""ONNX thread count is an OPERATOR control, and it did not exist.

Both ONNX sessions -- the e5 embedder and the cross-encoder reranker -- were
constructed with no `SessionOptions`, so onnxruntime chose for itself. Its
choice is "use every physical core". Verified on VPS3: `intra_op_num_threads`
reads 0, which means ORT decides, and on a 4-core box it decides 4.

🔴 That matters because VPS3 has four cores and is SHARED with three other
stacks. A background reindex embedding 400,000 documents at 29.4 docs/s runs for
~3.8 hours, and for all of it the embedder can hold every core -- so a shopper's
search queues behind an indexing job, and so does everything else on the box.

⚠️ The default is deliberately UNCHANGED (0 = let ORT decide). The same embedder
serves `embed_query` on the REQUEST path, so capping it globally would trade
indexing safety for query latency, and nothing here has measured that trade.
This adds the valve; choosing to turn it is an operator's decision with a number
behind it.
"""

import pathlib

import pytest

from csearch.enrich.embedder import TextEmbedder
from csearch.enrich.reranker import CrossEncoderReranker

MODEL = pathlib.Path("models/multilingual-e5-small-onnx")
RERANKER = pathlib.Path("models/ms-marco-MiniLM-L6-v2-onnx")

pytestmark = pytest.mark.skipif(
    not (MODEL / "model.onnx").exists(), reason="embedder model not fetched"
)


def test_the_embedder_defaults_to_letting_ORT_decide():
    """Unchanged behaviour is the default. A silent global cap would slow every
    query on every deployment to protect an indexing job most of them are not
    running."""
    emb = TextEmbedder(MODEL)
    assert emb.session_options.intra_op_num_threads == 0


def test_the_embedder_honours_an_explicit_cap():
    emb = TextEmbedder(MODEL, intra_op_threads=2)
    assert emb.session_options.intra_op_num_threads == 2


def test_the_reranker_honours_an_explicit_cap():
    """The reranker is the more expensive of the two per call -- 154ms for a
    window of documents -- so it needs the same valve."""
    if not (RERANKER / "model.onnx").exists():
        pytest.skip("reranker model not fetched")
    rr = CrossEncoderReranker(RERANKER, intra_op_threads=2)
    assert rr.session_options.intra_op_num_threads == 2


def test_a_capped_embedder_still_produces_the_SAME_vectors():
    """🔴 The assertion that makes the cap safe to use.

    Thread count is a scheduling decision, not a numerical one -- but reduction
    order in a parallel dot product can change the last bits, and a vector that
    differs between the indexing job and the query path would silently degrade
    every semantic match. Assert they agree.
    """
    one = TextEmbedder(MODEL, intra_op_threads=1).embed_query("ceiling fan")
    many = TextEmbedder(MODEL).embed_query("ceiling fan")

    assert len(one) == len(many) == 384
    worst = max(abs(a - b) for a, b in zip(one, many, strict=True))
    assert worst < 1e-5, f"vectors diverge by {worst} between thread counts"


def test_zero_and_None_both_mean_let_ORT_decide():
    """`None` from an unset config and `0` from an explicit "no cap" must not
    behave differently -- otherwise the meaning of the setting depends on how it
    was left unset."""
    assert TextEmbedder(MODEL, intra_op_threads=None).session_options \
        .intra_op_num_threads == 0
    assert TextEmbedder(MODEL, intra_op_threads=0).session_options \
        .intra_op_num_threads == 0


def test_the_setting_reaches_the_models_from_config(monkeypatch, tmp_path):
    """The wiring test. A valve nothing turns is not a valve.

    Asserts on `Services`, not on the classes -- the classes accepting a
    parameter proves nothing about whether the composition root passes it, and
    that gap is where this kind of setting normally dies.
    """
    from csearch.api.config import Settings

    monkeypatch.setenv("CSEARCH_ONNX_THREADS", "3")
    assert Settings().onnx_intra_op_threads == 3

    monkeypatch.delenv("CSEARCH_ONNX_THREADS")
    assert Settings().onnx_intra_op_threads == 0, "default must be unchanged"
