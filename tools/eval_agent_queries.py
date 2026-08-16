"""How does this pipeline do on AGENT-shaped queries?

Our nDCG comes from ESCI: HUMAN queries averaging 6.2 words. Agent queries are
longer, natural-language and constraint-bearing -- "a waterproof hiking boot in
size 10 for under 150 dollars". We do not know how we perform on them, and
neither does any competitor, which is the opportunity.

🔴 THE LIMITATION, STATED FIRST
--------------------------------
The QUERIES are synthetic; the JUDGEMENTS are human. Each agent-shaped query is
generated from a real ESCI query and scored against that query's real human
relevance labels.

That is a weaker claim than ESCI and a much stronger one than authoring both.
This repo has already retracted a result measured against a judged set it wrote
itself -- "an exam written around the candidate" -- and the difference must be
written down rather than implied.

What it CAN say: whether a longer, more conversational phrasing of the same
shopper intent retrieves the same products. That is the core agent risk.
What it CANNOT say: whether real agent traffic looks like this.

    uv run python tools/eval_agent_queries.py
"""

import json
import pathlib
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from csearch.index.solr import SolrAdapter  # noqa: E402
from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan  # noqa: E402
from tools.eval_ndcg import ndcg_at_k  # noqa: E402

COLLECTION = "catalog_esci_v1"
SOLR = "http://localhost:8983/solr"
JUDGED = pathlib.Path(__file__).parent / "judged_set_esci.json"

# Templates that lengthen and conversationalise WITHOUT adding information the
# original query did not carry. Adding a constraint would change what "relevant"
# means, and the human labels would no longer apply.
TEMPLATES = (
    "I am looking for {q}",
    "can you find me a good {q} that is well reviewed",
    "what is the best {q} to buy right now",
    "show me options for {q} that would make a good gift",
    "I need {q} — something reliable and reasonably priced",
)


def _hits(adapter, query: str, rows: int = 10, mode: str = "all_partial",
          vector=None) -> list[str]:
    """🔴 `all_partial` is TWO PASSES, and the adapter does not know that.

    RetrieveStage requires every term, and only if that finds nothing does it
    loosen to `any` -- the policy lives in the pipeline because "retry with a
    looser rule" is a decision, not a query. An earlier version of this harness
    passed all_partial straight to the adapter and measured a single pass, which
    is a path production never runs. It reported nDCG 0.000 on every
    conversational query, and the number was an artefact of the harness.
    """
    if mode == "all_partial":
        strict = _single_pass(adapter, query, rows, "all", vector)
        return strict if strict else _single_pass(adapter, query, rows, "any",
                                                  vector)
    return _single_pass(adapter, query, rows, mode, vector)


def _single_pass(adapter, query: str, rows: int, mode: str,
                 vector=None) -> list[str]:
    strategies = [LexicalStrategy(
        fields={"title_en": 3.0, "brand_text": 1.0, "desc_en": 0.5},
        query=query)]
    if vector is not None:
        from csearch.model.plan import VectorStrategy

        strategies.append(VectorStrategy(field="text_vector", topk=rows,
                                         vector=vector))
    plan = RetrievalPlan(
        strategies=strategies,
        filters=[Filter(field="tenant_id", eq="acme")],
        match_mode=mode, rows=rows)
    return [h.doc_id for h in adapter.query(plan, COLLECTION).hits]


def main() -> int:
    judged = json.loads(JUDGED.read_text())
    adapter = SolrAdapter(SOLR)
    queries = list(judged)

    baseline = [ndcg_at_k(judged[q], _hits(adapter, q), 10) for q in queries]
    base_mean = statistics.mean(baseline)
    base_len = statistics.mean(len(q.split()) for q in queries)

    print(f"{len(queries)} ESCI queries, 5,482 human judgements\n")
    print(f"{'phrasing':46} {'words':>6} {'nDCG@10':>8} {'delta':>8}")
    print("-" * 72)
    print(f"{'as the shopper typed it':46} {base_len:6.1f} {base_mean:8.3f} "
          f"{'—':>8}")

    for template in TEMPLATES:
        shaped = [template.format(q=q) for q in queries]
        scores = [ndcg_at_k(judged[q], _hits(adapter, s), 10)
                  for q, s in zip(queries, shaped, strict=True)]
        mean = statistics.mean(scores)
        length = statistics.mean(len(s.split()) for s in shaped)
        label = template.format(q="…")[:44]
        print(f"{label:46} {length:6.1f} {mean:8.3f} {mean - base_mean:+8.3f}")

    # 🔴 The collapse above is a MATCH MODE failure, not a retrieval failure.
    # all_partial demands a proportion of the query's terms appear in a product,
    # and a 16-word query is 10 words of conversational filler that appears in
    # no title. Measured here rather than reasoned about.
    print("\n" + "=" * 72)
    print("Same conversational queries, different retrieval configurations\n")
    print(f"{'configuration':46} {'nDCG@10':>8} {'delta':>8}")
    print("-" * 72)

    shaped = [TEMPLATES[1].format(q=q) for q in queries]

    for label, kwargs in (
        ("conversational · all_partial", {"mode": "all_partial"}),
        ("conversational · any", {"mode": "any"}),
    ):
        scores = [ndcg_at_k(judged[q], _hits(adapter, s, **kwargs), 10)
                  for q, s in zip(queries, shaped, strict=True)]
        mean = statistics.mean(scores)
        print(f"{label:46} {mean:8.3f} {mean - base_mean:+8.3f}")

    model_dir = pathlib.Path("models/multilingual-e5-small-onnx")
    if (model_dir / "model.onnx").exists():
        from csearch.enrich.embedder import TextEmbedder

        embedder = TextEmbedder(model_dir)
        for label, mode in (("conversational · hybrid all_partial", "all_partial"),
                            ("conversational · hybrid any", "any")):
            scores = [
                ndcg_at_k(judged[q],
                          _hits(adapter, s, mode=mode,
                                vector=embedder.embed_query(s)), 10)
                for q, s in zip(queries, shaped, strict=True)
            ]
            mean = statistics.mean(scores)
            print(f"{label:46} {mean:8.3f} {mean - base_mean:+8.3f}")

    print("\n🔴 The queries are synthetic; the JUDGEMENTS are human. This says "
          "whether a longer,\n   conversational phrasing of the SAME intent "
          "retrieves the same products. It does\n   NOT say what real agent "
          "traffic looks like.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
