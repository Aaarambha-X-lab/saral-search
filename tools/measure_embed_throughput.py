"""The embedder's REAL end-to-end rate, with provenance this time.

Not raw ORT: the actual TextEmbedder path a feed runs, including tokenization,
the forward pass, mean pooling, L2 normalisation and the per-document
`vec.tolist()` that turns 384 numpy floats into Python floats.

The 29.4 docs/s this project has quoted for weeks has NO recorded measurement
behind it anywhere in the repo. It reached four Gemini consults through our own
context and came back quoted as "KNOWN, measured on VPS3" -- which is how an
unverified number becomes an established fact.
"""
import pathlib
import random
import sys
import time

sys.path.insert(0, "/opt/saral-search/src")
from csearch.enrich.embedder import TextEmbedder  # noqa: E402

MODEL = pathlib.Path("/opt/saral-search/models/multilingual-e5-small-onnx")
random.seed(20260823)
WORDS = ("ceiling fan bronze outdoor led quiet bathroom exhaust inch remote "
         "control energy star damp rated reversible blades white nickel").split()

emb = TextEmbedder(MODEL)

# What document_text() actually produces: "passage: title: X | brand: Y | category: Z"
def realistic(_i):
    title = " ".join(random.choices(WORDS, k=random.randint(3, 12)))
    return f"passage: title: {title} | brand: Honeywell | category: Ceiling Fans"

for n in (200, 600):
    texts = [realistic(i) for i in range(n)]
    emb._encode(texts[:30])                                   # warm
    t0 = time.perf_counter()
    for i in range(0, n, 128):
        vecs = emb._encode(texts[i:i + 128])
        [v.tolist() for v in vecs]                            # what run() does
    dt = time.perf_counter() - t0
    print(f"  {n:4d} docs   {n/dt:6.1f} docs/s   400k -> {400_000/(n/dt)/3600:4.1f} h")
