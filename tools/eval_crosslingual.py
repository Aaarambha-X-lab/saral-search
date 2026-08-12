"""Measure cross-lingual retrieval on a judged set. Run: uv run python tools/eval_crosslingual.py

Reports Recall@1 and MRR for the embedder WITH and WITHOUT e5's query:/passage:
prefixes. Prior evidence is contradictory: two LLM consults claimed a 20-25% NDCG
penalty for omitting them; a 4-query probe showed none. This decides it with data.
"""

import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))

from csearch.enrich.embedder import TextEmbedder  # noqa: E402

MODEL_DIR = pathlib.Path("models/multilingual-e5-small-onnx")

PRODUCTS = [
    "Nike Air Zoom Running Shoe",
    "Wireless Bluetooth Headphones",
    "Non-stick Frying Pan",
    "Leather Office Chair",
    "Stainless Steel Cookware Set",
    "Cordless Drill 20V",
    "Red Floral Summer Dress",
    "Kids Waterproof Rain Boots",
    "Memory Foam Mattress",
    "Ceramic Coffee Mug Set",
]

# (spanish query, index of the correct product)
JUDGED = [
    ("zapatos para correr", 0),
    ("audifonos inalambricos", 1),
    ("sarten antiadherente", 2),
    ("silla de oficina de cuero", 3),
    ("juego de ollas de acero", 4),
    ("taladro inalambrico", 5),
    ("vestido floral rojo", 6),
    ("botas de lluvia para ninos", 7),
    ("colchon de espuma", 8),
    ("tazas de ceramica", 9),
]


def evaluate(embedder: TextEmbedder, use_prefixes: bool) -> tuple[float, float]:
    def enc(texts, prefix):
        return embedder._encode([prefix + t for t in texts])

    pv = enc(PRODUCTS, "passage: " if use_prefixes else "")
    hits, rr = 0, 0.0
    for query, gold in JUDGED:
        qv = enc([query], "query: " if use_prefixes else "")[0]
        order = np.argsort(-(pv @ qv))
        rank = int(np.where(order == gold)[0][0]) + 1
        hits += rank == 1
        rr += 1.0 / rank
    n = len(JUDGED)
    return hits / n, rr / n


def main() -> int:
    if not (MODEL_DIR / "model.onnx").exists():
        print("model missing — run ./ops/bin/fetch-models.sh")
        return 1
    e = TextEmbedder(MODEL_DIR)
    print(f"judged set: {len(JUDGED)} Spanish queries over {len(PRODUCTS)} English products\n")
    for label, use in (("WITH prefixes", True), ("WITHOUT prefixes", False)):
        r1, mrr = evaluate(e, use)
        print(f"  {label:18}  Recall@1={r1:.2f}  MRR={mrr:.3f}")
    print("\nNOTE: 10 queries is still a small set. Treat a <0.1 difference as noise.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
