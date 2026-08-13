"""Does a cross-encoder beat fusion RRF on the human judged set?

    uv run python tools/eval_rerank.py

The gate was already passed (spec 3.9): 84.8% of queries have an Exact document
inside the fusion top-50, so there is something to promote. This measures
whether promoting it actually helps, and what it costs.

Deliberately uses a 22M ENGLISH model. The judged set is ESCI US, entirely
English, so a multilingual 568M model would cost 25x the parameters for
capability this measurement cannot see. If 22M moves nDCG, a bigger one will
move it further and the download becomes an informed decision.
"""

import json
import os
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from csearch.enrich.embedder import TextEmbedder  # noqa: E402
from csearch.enrich.reranker import CrossEncoderReranker  # noqa: E402
from csearch.index.solr import SolrAdapter  # noqa: E402
from csearch.model.plan import (  # noqa: E402
    Fusion,
    LexicalStrategy,
    RetrievalPlan,
    VectorStrategy,
)
from csearch.query.fusion import fuse  # noqa: E402
from tools.eval_ndcg import ndcg_at_k  # noqa: E402

COLLECTION = "catalog_esci_v1"
SOLR = "http://localhost:8983/solr"
EMB = pathlib.Path("models/multilingual-e5-small-onnx")
RER = pathlib.Path(os.environ.get("RERANKER_DIR", "models/ms-marco-MiniLM-L6-v2-onnx"))


def main() -> int:
    judged = json.loads(pathlib.Path("tools/judged_set_esci.json").read_text())
    adapter = SolrAdapter(SOLR)
    embedder = TextEmbedder(EMB)
    reranker = CrossEncoderReranker(RER)
    queries = list(judged)

    def pool(q: str, rows: int):
        lex = adapter.query(RetrievalPlan(
            strategies=[LexicalStrategy(fields={"title_en": 3.0}, query=q)],
            match_mode="any", rows=rows), COLLECTION)
        vec = adapter.query(RetrievalPlan(
            strategies=[VectorStrategy(field="text_vector", topk=rows,
                                       vector=embedder.embed_query(q))],
            rows=rows), COLLECTION)
        return fuse(lex, vec, Fusion(mode="rrf"))

    # Titles come back in display_min_s; the reranker needs the TEXT, and a
    # pool whose titles are missing would silently rerank empty strings.
    def title_of(hit) -> str:
        raw = hit.fields.get("display_min_s")
        if not raw:
            return ""
        try:
            return json.loads(raw).get("title", "") or ""
        except (ValueError, TypeError):
            return ""

    print(f"{len(queries)} queries · 4,998 products · 5,482 human judgements\n")
    print(f"{'configuration':28} {'nDCG@10':>8} {'delta':>8} {'ms/query':>9}")
    print("-" * 58)

    t0 = time.perf_counter()
    base = [ndcg_at_k(judged[q], [h.doc_id for h in pool(q, 10).hits], 10) for q in queries]
    base_mean = sum(base) / len(base)
    base_ms = (time.perf_counter() - t0) / len(queries) * 1000
    print(f"{'fusion rrf (baseline)':28} {base_mean:8.3f} {'—':>8} {base_ms:9.1f}")

    for depth in (25,):
        t0 = time.perf_counter()
        scores = []
        empty_titles = 0
        for q in queries:
            hits = pool(q, depth).hits
            titles = [title_of(h) for h in hits]
            empty_titles += sum(1 for t in titles if not t)
            order = reranker.rerank(q, titles)
            scores.append(ndcg_at_k(judged[q], [hits[i].doc_id for i in order][:10], 10))
        mean = sum(scores) / len(scores)
        ms = (time.perf_counter() - t0) / len(queries) * 1000
        print(f"{'rrf + rerank@' + str(depth):28} {mean:8.3f} {mean - base_mean:+8.3f} {ms:9.1f}")
        if empty_titles:
            print(f"  ⚠️ {empty_titles} documents had no title -- reranked as empty strings")

    print("\nNOTE: measured on Apple Silicon. VPS3 has 4 CPU cores and no GPU,")
    print("so production latency will be materially worse than the numbers above.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
