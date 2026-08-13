"""Recall@K over the ESCI judged set. Run:
    uv run python tools/eval_recall.py

THE GATE FOR RERANKING. A cross-encoder reranker only reorders the candidates
retrieval already found; it cannot conjure a document the pool never contained.
So the question "is a reranker worth building" is answered here, not by the
reranker: if recall@50 is high, reranking has room to work, and if it is low the
bottleneck is retrieval and a reranker would measure as a null result.

nDCG answers "is the order good". This answers "is the right answer present at
all". They are different questions and only the second one gates a reranker.

Measured against catalog_esci_v1: 4,998 real Amazon products and 5,482 HUMAN
judgements. Every distinct judged document is in the index (verified), so recall
of 1.0 is actually reachable -- a recall number computed against judgements
whose documents were never indexed is bounded below 1 for a reason that has
nothing to do with retrieval.

TWO RELEVANCE THRESHOLDS are reported because ESCI grades are not binary and the
choice changes the answer:
    grade >= 2  Exact + Substitute -- "would the shopper buy this"
    grade == 3  Exact only         -- "is this the thing they asked for"
Reporting one alone invites picking whichever flatters the conclusion.

DEVIATION FROM PRODUCTION, stated so the number is not over-claimed: this drives
SolrAdapter directly, as tools/eval_configs.py does, so it excludes the tenant /
site / entitlement filters RetrieveStage injects and the synonym and rule stages.
It measures the RETRIEVAL branches, not the whole pipeline.
"""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from csearch.enrich.embedder import TextEmbedder  # noqa: E402
from csearch.index.solr import SolrAdapter  # noqa: E402
from csearch.model.plan import (  # noqa: E402
    Fusion,
    LexicalStrategy,
    RetrievalPlan,
    VectorStrategy,
)
from csearch.query.fusion import fuse  # noqa: E402

COLLECTION = "catalog_esci_v1"
SOLR_URL = "http://localhost:8983/solr"
MODEL_DIR = pathlib.Path("models/multilingual-e5-small-onnx")
JUDGED = pathlib.Path(__file__).parent / "judged_set_esci.json"

# Retrieve once at DEPTH, then truncate to score every K. Re-querying per K
# would triple the Solr traffic to produce identical prefixes.
DEPTH = 200
KS = (10, 24, 50, 100, 200)

# Production field weights, from RetrieveStage. Using the stage's real weights
# rather than a simpler pair keeps this comparable to what ships.
FIELDS = {"title_en": 3.0, "brand_text": 1.5}


def recall_at_k(relevant: set[str], ranking: list[str], k: int) -> float:
    """Fraction of the relevant documents that appear in the top k.

    Undefined, not 1.0, when a query has no relevant documents -- callers must
    filter those out rather than let them average in as free wins.
    """
    if not relevant:
        raise ValueError("no relevant documents; recall is undefined")
    return len(relevant & set(ranking[:k])) / len(relevant)


def main() -> int:
    if not (MODEL_DIR / "model.onnx").exists():
        print("model missing -- run ./ops/bin/fetch-models.sh")
        return 1

    judged: dict[str, dict[str, int]] = json.loads(JUDGED.read_text())
    embedder = TextEmbedder(MODEL_DIR)
    adapter = SolrAdapter(SOLR_URL)

    def lexical(query: str, mode: str):
        return adapter.query(
            RetrievalPlan(
                strategies=[LexicalStrategy(fields=FIELDS, query=query)],
                match_mode=mode,
                rows=DEPTH,
            ),
            COLLECTION,
        )

    def vector(query: str):
        return adapter.query(
            RetrievalPlan(
                strategies=[
                    VectorStrategy(
                        field="text_vector",
                        topk=DEPTH,
                        vector=embedder.embed_query(query),
                    )
                ],
                rows=DEPTH,
            ),
            COLLECTION,
        )

    labels = (
        "lexical all",
        "lexical all_partial",
        "lexical any",
        "vector",
        "fusion rrf",
    )
    # label -> threshold -> list of per-query recalls, one entry per K
    acc = {lab: {2: {k: [] for k in KS}, 3: {k: [] for k in KS}} for lab in labels}
    empty = {lab: 0 for lab in labels}

    for n, (query, grades) in enumerate(sorted(judged.items()), start=1):
        lex_all = lexical(query, "all")
        lex_any = lexical(query, "any")
        # MatchAllPartial as RetrieveStage implements it, NOT as the adapter
        # does: the adapter maps `all_partial` to mm=100% exactly like `all`,
        # because the retry is pipeline policy (retrieve.py). Asking the adapter
        # for `all_partial` here would report the mode as broken when it is
        # merely implemented one layer up.
        lex_ap = lex_all if lex_all.total > 0 else lex_any
        vec = vector(query)
        rankings = {
            "lexical all": [h.doc_id for h in lex_all.hits],
            "lexical all_partial": [h.doc_id for h in lex_ap.hits],
            "lexical any": [h.doc_id for h in lex_any.hits],
            "vector": [h.doc_id for h in vec.hits],
            # Fuse the DEEP pools, then truncate. That is the realistic shape of
            # "retrieve wide, rerank the top K", and it is not the same as
            # fusing two already-truncated lists.
            "fusion rrf": [
                h.doc_id for h in fuse(lex_any, vec, Fusion(mode="rrf")).hits
            ],
        }
        for lab, ranking in rankings.items():
            if not ranking:
                empty[lab] += 1
            for thr in (2, 3):
                relevant = {d for d, g in grades.items() if g >= thr}
                if not relevant:
                    continue
                for k in KS:
                    acc[lab][thr][k].append(recall_at_k(relevant, ranking, k))
        if n % 50 == 0:
            print(f"  ... {n}/{len(judged)} queries", file=sys.stderr)

    for thr, name in ((2, "grade >= 2  (Exact + Substitute)"), (3, "grade == 3  (Exact only)")):
        print(f"\n=== RECALL@K -- {name} ===")
        print("  " + "config".ljust(20) + "".join(f"{'@' + str(k):>9}" for k in KS))
        for lab in labels:
            row = "".join(
                f"{sum(acc[lab][thr][k]) / len(acc[lab][thr][k]):>9.3f}" for k in KS
            )
            print(f"  {lab:20}{row}")

    print("\n=== QUERIES RETURNING ZERO DOCUMENTS ===")
    for lab in labels:
        print(f"  {lab:20} {empty[lab]:3d} / {len(judged)}")

    best = max(
        labels, key=lambda lab: sum(acc[lab][2][50]) / len(acc[lab][2][50])
    )
    r50 = sum(acc[best][2][50]) / len(acc[best][2][50])
    print(f"\n=== GATE: best recall@50 = {r50:.3f}  ({best}, grade>=2) ===")
    if r50 > 0.85:
        print("  -> STRONG. The relevant documents are already in the pool;")
        print("     a reranker has room to work. Build it.")
    elif r50 >= 0.60:
        print("  -> PARTIAL. Reranking will help, but widen the candidate pool")
        print("     (or improve recall) to get the full benefit.")
    else:
        print("  -> WEAK. Retrieval is the bottleneck, not ordering. A reranker")
        print("     would measure as a null result. Fix recall first.")

    print("\nNOTE: the corpus IS the judged set (4,998 products, 4,998 judged docs),")
    print("so every indexed document was judged for some query. That removes the")
    print("unjudged-document problem but makes the corpus easier than production,")
    print("where most of the catalogue is irrelevant to any given query.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
