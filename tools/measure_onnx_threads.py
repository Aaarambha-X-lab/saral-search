"""Cost of capping ONNX intra-op threads, measured at the ORT level.

Uses raw onnxruntime rather than csearch.TextEmbedder so it measures the RUNTIME
tradeoff independent of which version of our code the box happens to be running.

Bounded on purpose -- 300 docs per arm. VPS3 is shared with the algo-us /
charteq-us / shrutam-us stacks; saturating four cores for a long run to prove a
point would be spending someone else's latency.
"""
import random
import time

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

MODEL = "/opt/saral-search/models/multilingual-e5-small-onnx"

random.seed(20260823)
WORDS = ("ceiling fan bronze outdoor led quiet bathroom exhaust 52 inch remote "
         "control energy star damp rated reversible blades white nickel").split()
DOCS = ["passage: " + " ".join(random.choices(WORDS, k=random.randint(4, 40)))
        for _ in range(300)]

tok = Tokenizer.from_file(f"{MODEL}/tokenizer.json")
tok.enable_padding()
tok.enable_truncation(max_length=512)


def run(session, docs, batch=128):
    for i in range(0, len(docs), batch):
        enc = tok.encode_batch(docs[i:i + batch])
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        names = {i.name for i in session.get_inputs()}
        if "token_type_ids" in names:
            feed["token_type_ids"] = np.zeros_like(ids)
        session.run(None, {k: v for k, v in feed.items() if k in names})


print(f"  {len(DOCS)} mixed-length documents per arm\n")
base = None
for threads in (0, 3, 2, 1):
    so = ort.SessionOptions()
    if threads:
        so.intra_op_num_threads = threads
    sess = ort.InferenceSession(f"{MODEL}/model.onnx", sess_options=so,
                                providers=["CPUExecutionProvider"])
    run(sess, DOCS[:30])                                   # warm
    t0 = time.perf_counter()
    run(sess, DOCS)
    dt = time.perf_counter() - t0
    rate = len(DOCS) / dt
    if threads == 0:
        base = rate
    label = "default (ORT decides)" if threads == 0 else f"capped at {threads}"
    rel = "" if threads == 0 else f"  {rate / base * 100:5.1f}% of default"
    print(f"  {label:22} {rate:6.1f} docs/s{rel}   400k -> {400000/rate/3600:4.1f}h")
