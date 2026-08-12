"""Rank retrieval configurations against the judged set. Run:
    uv run python tools/eval_configs.py

Answers the question the first harness could not: does one configuration
actually beat another? Reports mean nDCG@10 for lexical-only, vector-only, and
both fusion modes, plus the SPREAD between best and worst.

The spread is the headline number. If it is ~0 the judged set is not
discriminating and no conclusion may be drawn from the ranking -- that was
exactly the state of the 4-document seed set (all four scored 1.000).
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from csearch.enrich.embedder import TextEmbedder  # noqa: E402
from csearch.index.solr import SolrAdapter  # noqa: E402
from csearch.model.document import CPD, Content, Identity, Scope  # noqa: E402
from csearch.model.enums import RecordType  # noqa: E402
from csearch.model.plan import (  # noqa: E402
    Fusion,
    LexicalStrategy,
    RetrievalPlan,
    VectorStrategy,
)
from csearch.query.fusion import fuse  # noqa: E402
from tools.eval_ndcg import ndcg_at_k  # noqa: E402
from tools.judged_set import CORPUS, JUDGEMENTS  # noqa: E402

COLLECTION = "catalog_eval_v1"
SOLR_URL = "http://localhost:8983/solr"
MODEL_DIR = pathlib.Path("models/multilingual-e5-small-onnx")


def _doc(sku: str, title: str) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": title}, brand="Generic"),
    )


def _judged_ids(judged: dict[str, int]) -> dict[str, int]:
    """Judgements are written against SKUs; Solr ids are tenant!site!sku."""
    return {f"acme!US!{sku}": grade for sku, grade in judged.items()}


def main() -> int:
    if not (MODEL_DIR / "model.onnx").exists():
        print("model missing -- run ./ops/bin/fetch-models.sh")
        return 1

    embedder = TextEmbedder(MODEL_DIR)
    docs = embedder.run([_doc(sku, title) for sku, title in CORPUS])

    adapter = SolrAdapter(SOLR_URL)
    try:
        adapter.build_projection(COLLECTION, "catalog")
    except Exception:
        pass  # already exists
    adapter.delete_by_query(COLLECTION, "*:*")
    adapter.upsert(docs, COLLECTION)
    adapter.commit(COLLECTION)

    def lexical(query: str):
        return adapter.query(
            RetrievalPlan(
                strategies=[LexicalStrategy(fields={"title_en": 3.0}, query=query)],
                match_mode="any",
                rows=10,
            ),
            COLLECTION,
        )

    def vector(query: str):
        return adapter.query(
            RetrievalPlan(
                strategies=[
                    VectorStrategy(
                        field="text_vector", topk=50, vector=embedder.embed_query(query)
                    )
                ],
                rows=10,
            ),
            COLLECTION,
        )

    configs = {
        "lexical only": lambda q: lexical(q),
        "vector only": lambda q: vector(q),
        "fusion rrf": lambda q: fuse(lexical(q), vector(q), Fusion(mode="rrf")),
        "fusion weighted": lambda q: fuse(lexical(q), vector(q), Fusion(mode="weighted")),
    }

    print(f"judged set: {len(JUDGEMENTS)} queries over {len(CORPUS)} products\n")
    results: dict[str, float] = {}
    per_query: dict[str, dict[str, float]] = {}
    for label, run in configs.items():
        scores = {}
        for query, judged in JUDGEMENTS.items():
            ranking = [h.doc_id for h in run(query).hits]
            scores[query] = ndcg_at_k(_judged_ids(judged), ranking, 10)
        per_query[label] = scores
        results[label] = sum(scores.values()) / len(scores)
        print(f"  {label:18} mean nDCG@10 = {results[label]:.3f}")

    spread = max(results.values()) - min(results.values())
    best = max(results, key=results.get)
    print(f"\n  SPREAD (best - worst) = {spread:.3f}")
    if spread < 0.02:
        print("  -> judged set is NOT discriminating; draw no conclusion from the order")
    else:
        print(f"  -> best configuration: {best}")

    print("\n  queries where lexical alone scores zero (vocabulary mismatch):")
    zeros = [q for q, s in per_query["lexical only"].items() if s == 0.0]
    for q in zeros:
        print(f"    {q!r}: vector-only={per_query['vector only'][q]:.3f}  "
              f"rrf={per_query['fusion rrf'][q]:.3f}")
    if not zeros:
        print("    (none)")

    adapter.delete_by_query(COLLECTION, "*:*")
    print("\nNOTE: authored judgements, not observed. Good for regressions and for")
    print("ranking two candidates; not a production recall claim.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
