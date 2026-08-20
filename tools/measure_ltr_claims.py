"""Measure the two LTR claims the serving design depends on.

Both come from the 2026-08-20 consult and were recorded as UNVERIFIED:
  1. "LightGBM on 500,000 interaction rows, 4 cores, < 20 seconds, < 500MB"
  2. "ONNX scoring of 50 documents with a 15-tree model, ~1.8ms on 1 core"

They matter because the whole latency argument -- replace the 154ms
cross-encoder with a tabular model on head queries -- collapses if (2) is wrong,
and the nightly-training argument collapses if (1) is wrong.

Ephemeral dependencies. Nothing is added to pyproject until Phase 3 decides.
"""
import os
import resource
import sys
import time

import numpy as np

CORES = 4
os.environ["OMP_NUM_THREADS"] = str(CORES)

import lightgbm as lgb  # noqa: E402

rng = np.random.default_rng(20260820)

# 500k rows shaped like our impressions: 10,000 queries x 50 rendered documents.
N_QUERIES, PER_QUERY = 10_000, 50
N = N_QUERIES * PER_QUERY
FEATURES = [
    "bm25", "vector_score", "rerank_score",
    "ctr_debiased", "cvr", "price_ratio", "attr_match",
]

X = np.column_stack([
    rng.gamma(2.0, 5.0, N),          # bm25, unbounded and skewed
    rng.beta(5, 2, N),               # cosine similarity
    rng.normal(0, 1.5, N),           # cross-encoder logit
    rng.beta(1.2, 30, N),            # debiased CTR, very small
    rng.beta(1.1, 200, N),           # conversion rate, smaller still
    rng.lognormal(0, 0.4, N),        # price / category average
    rng.integers(0, 8, N),           # attribute match count
]).astype(np.float32)

# Graded labels with position bias baked in, so the task is not trivial.
rel = (0.35 * X[:, 1] + 0.25 * X[:, 2] / 5 + 0.4 * X[:, 3] * 10)
y = np.clip((rel * 3 + rng.normal(0, 0.4, N)).astype(int), 0, 3)
groups = np.full(N_QUERIES, PER_QUERY)

print(f"  rows={N:,}  features={len(FEATURES)}  queries={N_QUERIES:,}  cores={CORES}")

# ── claim 1: training time ────────────────────────────────────────────────────
ds = lgb.Dataset(X, label=y, group=groups, feature_name=FEATURES, free_raw_data=False)
params = dict(
    objective="lambdarank", metric="ndcg", ndcg_eval_at=[10],
    num_leaves=31, learning_rate=0.1, num_threads=CORES, verbosity=-1,
)
t0 = time.perf_counter()
booster = lgb.train(params, ds, num_boost_round=100)
train_s = time.perf_counter() - t0
# ru_maxrss is KILOBYTES on Linux and BYTES on macOS. Getting this wrong is how
# the first run reported "0 MB" and nearly recorded it as a measurement.
_raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
rss_mb = _raw / 1024 if sys.platform.startswith("linux") else _raw / (1024 * 1024)
print(f"\n  CLAIM 1  train 100 rounds : {train_s:6.2f}s   (claimed < 20s)")
print(f"           peak RSS         : {rss_mb:6.0f} MB (claimed < 500MB)")
print(f"           trees            : {booster.num_trees()}")

# 15 trees, as the claim specifies for serving.
small = lgb.train({**params, "num_leaves": 15}, ds, num_boost_round=15)

# ── claim 2: scoring latency for one page of 50 documents ─────────────────────
page = X[:50]
for _ in range(50):
    small.predict(page)                      # warm up
samples = []
for _ in range(300):
    t0 = time.perf_counter()
    small.predict(page)
    samples.append((time.perf_counter() - t0) * 1000)
samples.sort()
print("\n  CLAIM 2  score 50 docs, 15 trees (native LightGBM)")
print(f"           p50 {samples[150]:.3f} ms   p95 {samples[285]:.3f} ms"
      f"   (claimed ~1.8ms)")

try:
    import onnxruntime as ort
    from onnxmltools import convert_lightgbm
    from onnxmltools.convert.common.data_types import FloatTensorType

    onx = convert_lightgbm(
        small, initial_types=[("input", FloatTensorType([None, len(FEATURES)]))],
        zipmap=False,
    )
    sess = ort.InferenceSession(
        onx.SerializeToString(),
        providers=["CPUExecutionProvider"],
    )
    name = sess.get_inputs()[0].name
    for _ in range(50):
        sess.run(None, {name: page})
    samples = []
    for _ in range(300):
        t0 = time.perf_counter()
        sess.run(None, {name: page})
        samples.append((time.perf_counter() - t0) * 1000)
    samples.sort()
    print(f"           ONNX Runtime: p50 {samples[150]:.3f} ms"
          f"   p95 {samples[285]:.3f} ms")
except Exception as exc:
    print(f"           ONNX conversion unavailable: {exc!r}")
