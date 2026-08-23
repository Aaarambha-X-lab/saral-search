"""One place that builds an ONNX session, so its options cannot diverge.

Both models -- the e5 embedder and the cross-encoder reranker -- were each
constructing `ort.InferenceSession` with no `SessionOptions`, which means
onnxruntime picks the thread count. Its pick is "every physical core".

🔴 On a 4-core box shared with three other stacks, an embedding job that holds
all four cores for the 3.8 hours a 400k reindex takes is not just this product's
problem. The valve lives here so both call sites get it and neither can quietly
lose it.
"""

import pathlib

import onnxruntime as ort


def build_session(
    model_path: pathlib.Path, intra_op_threads: int | None = None
) -> tuple[ort.InferenceSession, ort.SessionOptions]:
    """An ONNX CPU session, plus the options it was built with.

    The options are RETURNED rather than discarded so a test can assert what was
    asked for. Reading it back off the session is not possible -- ORT does not
    expose the effective value -- so "we set it" would otherwise be unfalsifiable.

    `None` and `0` both mean "let ORT decide", and they must: `None` is an unset
    config and `0` is an explicit no-cap, and a setting whose meaning depends on
    how it was left unset is a trap.
    """
    options = ort.SessionOptions()
    if intra_op_threads:
        options.intra_op_num_threads = intra_op_threads
    session = ort.InferenceSession(
        str(model_path), sess_options=options, providers=["CPUExecutionProvider"]
    )
    return session, options
