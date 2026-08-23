#!/usr/bin/env python3
"""Does embedding the DESCRIPTION help or hurt the vector branch?

    uv run python tools/eval_embed_description.py

`TextEmbedder.document_text()` deliberately excludes the description:

    "Templated, NOT the full description -- long marketing copy dilutes the
     vector and makes short queries match on incidental words."

That is a plausible claim and it has never been measured here. It matters more
than it looks: `desc_en` is searched LEXICALLY at boost 0.5 and is present on
4,558 of the 4,998 ESCI products, but it is invisible to the vector branch --
so any query that paraphrases what a product DOES, rather than naming it, can
only match by keyword.

This isolates the variable. It scores the VECTOR BRANCH ALONE, in numpy,
against the ESCI human judgements. No Solr, no fusion, no reranker: adding
those would let a fusion weight absorb the difference and report "no change"
for a change that was real.

⚠️ Vector-only nDCG is 0.492 here, BELOW lexical's 0.527. This experiment is not
asking "is vector good" -- it is asking whether one recipe for the document text
beats another. A win here is a lead, and it must then be re-measured in fusion.
"""

import json
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

import httpx  # noqa: E402

from csearch.enrich.embedder import TextEmbedder  # noqa: E402
from tools.eval_ndcg import ndcg_at_k  # noqa: E402

SOLR = "http://localhost:8983/solr"
COLLECTION = "catalog_esci_v1"
MODEL = pathlib.Path("models/multilingual-e5-small-onnx")
JUDGED = pathlib.Path(__file__).parent / "judged_set_esci.json"
K = 10


def fetch_corpus() -> list[dict]:
    """Every indexed product with the text each recipe needs."""
    docs, start = [], 0
    with httpx.Client(timeout=60.0) as client:
        while True:
            r = client.get(
                f"{SOLR}/{COLLECTION}/select",
                params={
                    "q": "*:*",
                    "fl": "id,title_en,desc_en,brand_text,category_paths",
                    "rows": 1000,
                    "start": start,
                    "wt": "json",
                    "sort": "id asc",
                },
            )
            r.raise_for_status()
            page = r.json()["response"]["docs"]
            if not page:
                return docs
            docs.extend(page)
            start += len(page)


def _first(value) -> str:
    if isinstance(value, list):
        return str(value[0]) if value else ""
    return str(value or "")


def _join(value) -> str:
    if isinstance(value, list):
        return " ".join(str(v) for v in value)
    return str(value or "")


def recipe_title(doc: dict) -> str:
    """What we ship today: title, brand, leaf category."""
    parts = [f"title: {_first(doc.get('title_en'))}"]
    if doc.get("brand_text"):
        parts.append(f"brand: {_first(doc['brand_text'])}")
    if doc.get("category_paths"):
        cats = doc["category_paths"]
        parts.append(f"category: {cats[-1] if isinstance(cats, list) else cats}")
    return "passage: " + " | ".join(parts)


def recipe_with_desc(doc: dict, limit: int = 400) -> str:
    """The same, plus the description -- truncated, because e5 is a 512-token
    model and an untruncated description would silently push the title out of
    the window, which would test something quite different."""
    base = recipe_title(doc)
    desc = _join(doc.get("desc_en"))[:limit]
    return f"{base} | description: {desc}" if desc else base


def embed_all(emb: TextEmbedder, texts: list[str], label: str) -> np.ndarray:
    t0 = time.perf_counter()
    out = []
    for i in range(0, len(texts), 128):
        out.append(emb._encode(texts[i : i + 128]))
    vecs = np.vstack(out)
    print(f"  embedded {label:16} {len(texts):5d} docs in {time.perf_counter()-t0:5.1f}s")
    return vecs


def main() -> int:
    print(f"  corpus: {COLLECTION}")
    docs = fetch_corpus()
    ids = [d["id"] for d in docs]
    with_desc = sum(1 for d in docs if d.get("desc_en"))
    print(f"  {len(docs)} products, {with_desc} with a description "
          f"({with_desc/len(docs)*100:.0f}%)\n")

    emb = TextEmbedder(MODEL)
    arms = {
        "title only (today)": embed_all(
            emb, [recipe_title(d) for d in docs], "title only"
        ),
        "title + description": embed_all(
            emb, [recipe_with_desc(d) for d in docs], "with description"
        ),
    }

    judged: dict[str, dict[str, int]] = json.loads(JUDGED.read_text())
    indexed = set(ids)
    # Only queries whose judgements actually reach this corpus. Scoring a query
    # whose judged documents are all absent measures the corpus, not the recipe.
    usable = {
        q: rel for q, rel in judged.items()
        if any(d in indexed for d in rel) and any(g >= 2 for g in rel.values())
    }
    print(f"\n  {len(usable)} judged queries land in this corpus\n")

    qtexts = [f"query: {q}" for q in usable]
    qvecs = []
    for i in range(0, len(qtexts), 128):
        qvecs.append(emb._encode(qtexts[i : i + 128]))
    qvecs = np.vstack(qvecs)

    results = {}
    for name, dvecs in arms.items():
        scores = qvecs @ dvecs.T                       # both are L2-normalised
        total = 0.0
        for row, rel in zip(scores, usable.values(), strict=True):
            top = np.argpartition(-row, K)[:K]
            top = top[np.argsort(-row[top])]
            total += ndcg_at_k(rel, [ids[i] for i in top], K)
        results[name] = total / len(usable)

    print("  vector branch only, nDCG@10 over the ESCI human judgements\n")
    for name, score in results.items():
        print(f"    {name:24} {score:.4f}")
    delta = results["title + description"] - results["title only (today)"]
    print(f"\n    delta {delta:+.4f}")

    if abs(delta) < 0.002:
        print("\n  -> INDISTINGUISHABLE. The docstring's claim is neither "
              "confirmed nor refuted;\n     on this corpus the recipe does not "
              "matter, and neither choice is wrong.")
    elif delta > 0:
        print("\n  -> The description HELPS. The exclusion is costing recall; "
              "re-measure in\n     FUSION before changing document_text().")
    else:
        print("\n  -> The description HURTS, as the docstring said. The "
              "exclusion is earned;\n     record the number so nobody re-opens "
              "it on intuition.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
