"""nDCG@10 over a judged set. Run: uv run python tools/eval_ndcg.py

Phase 1's exit criterion. Per spec §7, a ranking change must move this number or
it is not a change worth making.

The judged set below is a SEED, not a benchmark. It exists so the harness can be
run at all; replace it with real judgements before quoting a score anywhere.
"""

import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))

from csearch.index.solr import SolrAdapter  # noqa: E402
from csearch.model.plan import LexicalStrategy, RetrievalPlan  # noqa: E402

COLLECTION = "catalog_test_v1"
SOLR_URL = "http://localhost:8983/solr"

# query -> {doc_id: graded relevance}. 3 = perfect, 2 = good, 1 = marginal.
JUDGEMENTS: dict[str, dict[str, int]] = {
    "running shoe": {"acme!US!S1": 3, "acme!US!S2": 1},
    "headphones": {"acme!US!S3": 3},
}

# Documents the harness indexes so the seed judgements refer to something real.
CORPUS = [
    ("S1", "Nike Air Zoom Running Shoe"),
    ("S2", "Trail Running Sandal"),
    ("S3", "Wireless Bluetooth Headphones"),
    ("S4", "Leather Office Chair"),
]


def dcg(gains: list[float]) -> float:
    """Discounted cumulative gain. Rank i (0-based) is discounted by log2(i + 2)."""
    return sum(g / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at_k(judged: dict[str, int], ranking: list[str], k: int) -> float:
    """nDCG@k for one query.

    `judged` maps doc_id to graded relevance; `ranking` is the returned doc_ids
    in order.

    A retrieved document with no judgement scores ZERO gain. That is a real
    limitation, not a detail: this harness cannot tell "irrelevant" from
    "nobody judged it", so a system that surfaces good-but-unjudged documents is
    penalised. Say so whenever the number is quoted.
    """
    if not judged:
        raise ValueError("no judgements for this query; nDCG is undefined, not 1.0")
    gains = [float(judged.get(doc_id, 0)) for doc_id in ranking[:k]]
    ideal = sorted((float(v) for v in judged.values()), reverse=True)[:k]
    best = dcg(ideal)
    return dcg(gains) / best if best else 0.0


def _seed(adapter: SolrAdapter) -> None:
    from csearch.model.document import CPD, Content, Identity, Scope
    from csearch.model.enums import RecordType

    docs = [
        CPD(
            identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
            scope=Scope(
                tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"
            ),
            content=Content(title={"en-US": title}, brand="Generic"),
        )
        for sku, title in CORPUS
    ]
    adapter.delete_by_query(COLLECTION, "*:*")
    adapter.upsert(docs, COLLECTION)
    adapter.commit(COLLECTION)


def main() -> int:
    adapter = SolrAdapter(SOLR_URL)
    _seed(adapter)

    scores = []
    for query, judged in JUDGEMENTS.items():
        plan = RetrievalPlan(
            strategies=[LexicalStrategy(fields={"title_en": 3.0}, query=query)],
            match_mode="any",
            rows=10,
        )
        ranking = [h.doc_id for h in adapter.query(plan, COLLECTION).hits]
        score = ndcg_at_k(judged, ranking, 10)
        scores.append(score)
        print(f"  {query:20}  nDCG@10={score:.3f}  returned={len(ranking)}")

    if scores:
        print(f"\n  MEAN nDCG@10 = {sum(scores) / len(scores):.3f}")
    print("\nNOTE: seed judgements over a 4-document corpus. Unjudged hits count")
    print("as zero gain. This measures that the harness works, not that ranking is good.")

    adapter.delete_by_query(COLLECTION, "*:*")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
