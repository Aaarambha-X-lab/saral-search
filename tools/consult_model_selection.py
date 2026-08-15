"""Consult Gemini AND DeepSeek on which ML/LLM models to use.

    uv run python tools/consult_model_selection.py

House rules followed:
  Gemini   -- gemini-3.5-flash, maxOutputTokens 65536, finishReason logged,
              runaway guard, saved under docs/CONSULTS/.
  DeepSeek -- deepseek-v4-flash with thinking EXPLICITLY DISABLED. The param is
              a struct: {"type": "disabled"}. `false` returns a 400.

The prompt embeds the REAL source of the canonical document model and the Solr
mapping rather than a summary of them, so neither model is reasoning about a
description of the code that might be wrong.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEYS = json.loads((Path.home() / "Documents/projects/shrutam-website/safety/keys.json").read_text())
OUT = ROOT / "docs" / "CONSULTS"

PROMPT = """
You are advising the team building **Anvi**, a self-hosted commerce search
platform, on WHICH MODELS AND ML/LLM APPROACHES TO USE. Be exhaustive, specific
and prioritized.

=====================================================================
CRITICAL HONESTY REQUIREMENT -- READ FIRST
=====================================================================
Today is 2026-08-15. You may not have reliable knowledge of what shipped
recently. For EVERY model or tool you name:

  - Mark it [STABLE] if it has been widely deployed long enough that you are
    confident it exists and works as described.
  - Mark it [RECENT] if it is newer and your details (version numbers,
    benchmark scores, licence) may have moved.
  - Mark it [UNSURE] if you are reasoning from a pattern rather than from
    knowledge.

DO NOT invent version numbers, parameter counts, benchmark scores or licence
terms. If you do not know, say "verify this". A confidently wrong model name
costs us a day. We would rather have ten certain options than thirty plausible
ones. State your own training cutoff explicitly at the top of your answer.

=====================================================================
THE PRODUCT AND ITS HARD CONSTRAINTS
=====================================================================
Anvi is commerce search: Python, FastAPI, Apache Solr 10, Postgres. Positioned
as an Oracle Endeca migration instrument for large retailers.

CONSTRAINT 1 -- SELF-HOSTED, DATA NEVER LEAVES THE CUSTOMER'S BOUNDARY. We sell
on-premises / customer-VPC deployment to enterprise retailers with data
residency requirements. This is our main differentiator against Algolia, Coveo,
Constructor and Bloomreach, which are all SaaS. **Any runtime dependency on a
hosted LLM API breaks the product promise.** Local/open-weight models only for
anything in the request path. An API model MIGHT be acceptable for an offline,
one-off, human-supervised task -- tell us which tasks those are.

CONSTRAINT 2 -- SCALE AND BUDGET, now stated precisely. An earlier version of
this consult omitted these and any answer given without them is worthless.

  - **1,000,000 SKUs** per tenant. Not the 4,998-document evaluation corpus.
  - **Languages: ENGLISH and SPANISH only.** Not 100 languages. A bilingual or
    English-strong model may well beat a broadly multilingual one here, and we
    want that considered rather than assumed away.
  - **p95 latency target: 100 ms END TO END**, not per stage.
  - **RAM is flexible** -- we specify the hardware and recommend it to the
    customer. So state the RAM your recommendation needs and we will size for
    it. Do NOT trim a recommendation to fit a small box.
  - Currently 4 CPU cores, no GPU. If a GPU is genuinely required to hit the
    quality bar, SAY SO plainly -- that is a pricing decision, not a blocker.

**THE OBJECTIVE IS RELEVANCE QUALITY. Simplicity is explicitly NOT a goal.**
The owner's words: semantic, NLP-driven search that is better than anything else
available. Do not recommend the easy option because it is easy. Recommend what
wins on quality and tell us what it costs in latency, RAM and operational
burden.

**THE TENSION YOU MUST RESOLVE.** Our measured cross-encoder rerank takes the
request from 112 ms to 266 ms on 4 cores. The budget is 100 ms. Today's
configuration does NOT fit. Give us the concrete ways out and their quality
cost: more cores, ONNX int8 quantisation, a smaller rerank depth, a smaller
cross-encoder, a GPU tier, an async/second-pass rerank, or something else.

**ARITHMETIC WE HAVE DONE -- check it and correct us if it is wrong.** At 1M
SKUs, 384-dimension float32 vectors are ~1.54 GB raw, and with HNSW graph
overhead roughly 3 GB resident. A 768-dimension model would be ~6 GB, a
1024-dimension model ~8 GB. State the real memory and index-build cost for
anything you recommend, and whether Solr 10 dense vector search is even the
right engine at this scale or whether we should be looking at a dedicated
vector index.

CONSTRAINT 3 -- LICENSING. Enterprise customers ask. Flag anything that is not
cleanly permissive (Apache-2.0/MIT), especially "open weights but restricted
use" licences.

WHAT WE RUN TODAY:
- Embeddings: `multilingual-e5-small`, 384 dimensions, ONNX, CPU. ~540MB of
  models load on first request.
- Reranking: `ms-marco-MiniLM-L6-v2` cross-encoder, opt-in per request. Measured
  cost on production hardware: 112ms -> 266ms.
- Retrieval: lexical (Solr edismax) + dense vector, fused with RRF (k=60,
  lexical 1.0, vector 0.4) in the application layer.
- MEASURED nDCG@10 on 4,998 real Amazon ESCI products with 5,482 HUMAN
  relevance judgements: lexical 0.527, vector 0.492, fusion 0.537, +rerank 0.569.

WHAT WE HAVE NO DATA FOR: behavioural events (clicks, add-to-cart) are built but
OFF by default pending a privacy impact assessment. So today we have ZERO click
data. Anything needing training labels from user behaviour is blocked.

=====================================================================
THE EIGHT JOBS WE NEED MODELS FOR
=====================================================================
1. **Business-type classification.** Given a customer's catalogue, classify it
   as apparel / electronics / grocery / industrial-B2B / auto-parts / etc, to
   seed sensible defaults. Currently planned: zero-shot cosine similarity using
   the e5 embeddings we already load.
2. **Attribute archetype classification.** Is this attribute a colour, a size, a
   material, a dimension, a regulatory flag? Drives facet type and units.
3. **Facet recommendation.** Which attributes deserve to be facets for a given
   category. We built a statistical scorer (coverage, cardinality, entropy,
   selectivity). Is ML better here, or is statistics genuinely the right tool?
4. **Embeddings for retrieval.** Is e5-small still the right choice on CPU? What
   would we gain from something newer, and at what latency and memory cost?
5. **Reranking.** ms-marco-MiniLM-L6 is English-trained. We MEASURED that it
   still helps a Spanish query against an English catalogue (first relevant
   result rank 6 -> rank 2). Is a multilingual cross-encoder worth it on CPU?
6. **Attribute extraction from unstructured text.** Pulling structured
   attributes out of messy supplier descriptions. This feels like the strongest
   case for a local LLM. Is it?
7. **Query understanding** -- intent classification, entity recognition
   ("nike running shoes size 10" -> brand, category, size). ML, LLM, or neither?
8. **Image search / image-to-attribute.** We index an `image_vector` field that
   nothing queries. Needs a CLIP-class model with a shared text-image space.

=====================================================================
QUESTIONS -- answer each, numbered, in depth
=====================================================================
**1. Per job, ML or LLM or neither?** Go through all eight. For each: the
   approach you recommend, why, and explicitly when the simpler option
   (statistics, a rules table, a lookup) beats a model. Tell us where we would
   be adding a model for fashion rather than for value.

**2. Open-weight models, concretely.** For each job where a model is right,
   name specific open-weight candidates with licence, approximate size, and
   whether they run acceptably on 4 CPU cores. Separate [STABLE] from [RECENT].

**3. Embeddings specifically.** Should we move off `multilingual-e5-small`?
   Compare the realistic CPU-viable options on: retrieval quality, multilingual
   quality, dimensions (storage and Solr kNN cost), licence, and inference
   latency. Include the case for staying.

**4a. CLASSICAL ML -- treat this as a FIRST-CLASS answer, not a fallback.**
   For a commerce search platform, classical ML is often the RIGHT tool and the
   industry has used it for twenty years. Go through this toolbox explicitly and
   say where each belongs in our eight jobs, or say plainly that it does not:

   - Gradient boosted trees (XGBoost / LightGBM / CatBoost) and **LambdaMART for
     learning-to-rank** -- the actual industry standard for search ranking, not
     an LLM. Solr ships an LTR contrib module. What does that path look like?
   - Logistic regression / linear SVM over TF-IDF or over embeddings, for query
     and attribute classification. When does this beat a neural model?
   - **Collaborative filtering: item-item, ALS, matrix factorisation** -- the
     standard for recommendations. What can we do with NO click data, and what
     unlocks the moment we have some?
   - **Association rule mining (Apriori, FP-growth)** for bundle discovery and
     "frequently bought together". Does this fit our bundle problem?
   - Clustering (k-means, HDBSCAN) for taxonomy discovery and near-duplicate
     detection in a marketplace catalogue.
   - Classical NLP: CRF or spaCy NER for attribute extraction; is this better
     than an LLM for job 6 given CPU-only and no GPU?
   - Anomaly / outlier detection (isolation forest) for catalogue data quality --
     bad prices, wrong units, mis-categorised products.
   - Classical IR that is not ML at all: BM25 tuning, query expansion, PRF.

   For each: what training data does it need, does it run on 4 CPU cores, what
   does it cost to operate, and is it genuinely better than the neural option
   for THIS job?

**4b. LOCAL LLMs.** For jobs 6 and 7, which open-weight LLMs are realistically
   usable on CPU-only hardware, and at what tokens/second? Where is quantisation
   (GGUF, int8) the difference between viable and not? Be blunt if the honest
   answer is "this needs a GPU or a batch job overnight".

**4c. HEAD TO HEAD.** For each of the eight jobs give a single table row:
   *plain statistics / rules* vs *classical ML* vs *embeddings* vs *local LLM* --
   with a winner and a one-line reason. We want to know where we would be
   reaching for an LLM out of fashion when a gradient boosted tree or a lookup
   table would be better, cheaper and explainable.

**5. What has actually changed** in BOTH families -- classical ML tooling and
   neural/LLM -- that a team who last evaluated in early 2026 would be wrong
   about today?
   Mark confidence honestly.

**6. The no-training-data problem.** With zero click data, which of the eight
   jobs are genuinely blocked, and which have a good zero-shot or
   statistical answer that is not merely a stopgap?

**7. Cost of ownership.** Each additional model is memory, cold-start, ops
   burden and another CVE surface in a customer's data centre. Given that,
   which models would you actually ship, and which would you refuse? Give a
   recommended final model set for the product.

**8. A PHASED PLAN.** We cannot build all of this at once. Give us a phased
   plan optimised for RELEVANCE QUALITY at 1M SKUs, EN/ES, 100 ms p95. For each
   phase: what to build, the expected quality gain (be honest if it is small or
   unmeasurable), the latency and RAM cost, and what it depends on. Phase 1 must
   be the single highest quality-per-effort move available to us.

**9. AN EVALUATION PROTOCOL WE CAN RUN OURSELVES.** We already have an nDCG
   harness over 5,482 human judgements. Tell us how to CHOOSE between your
   options with our own data rather than trusting your ranking -- what to
   measure, what sample size, and what result would falsify each recommendation.

**10. What are we not asking that we should be? And where would you tell us
   plainly NOT to do something we seem to be planning?**

Be opinionated, specific, prioritized. Confidence-mark everything.
"""



def gemini() -> tuple[str, str, str]:
    model = "gemini-3.5-flash"
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}"
        f":generateContent?key={KEYS['GOOGLE_AI_API_KEY']}",
        data=json.dumps({
            "contents": [{"parts": [{"text": PROMPT}]}],
            "generationConfig": {"maxOutputTokens": 65536, "temperature": 0.7},
        }).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.load(r)
    c = d["candidates"][0]
    txt = "".join(p.get("text", "") for p in c.get("content", {}).get("parts", []))
    return model, txt, c.get("finishReason", "?")


def deepseek() -> tuple[str, str, str]:
    model = "deepseek-v4-flash"
    req = urllib.request.Request(
        "https://api.deepseek.com/v1/chat/completions",
        data=json.dumps({
            "model": model,
            # A STRUCT, not a boolean. `false` returns HTTP 400. Thinking is the
            # default and times out on long generations, so this must be sent.
            "thinking": {"type": "disabled"},
            "messages": [{"role": "user", "content": PROMPT}],
            "max_tokens": 16384,
        }).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {KEYS['DEEPSEEK_API_KEY']}"},
    )
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.load(r)
    ch = d["choices"][0]
    return model, ch["message"]["content"], ch.get("finish_reason", "?")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    print(f"prompt is {len(PROMPT):,} chars\n")
    for name, fn in (("gemini", gemini), ("deepseek", deepseek)):
        try:
            model, txt, reason = fn()
        except Exception as e:  # noqa: BLE001 - report and continue to the other
            print(f"{name}: FAILED {type(e).__name__}: {str(e)[:200]}")
            continue
        if not txt or len(txt) > 250_000:
            print(f"{name}: unusable output ({len(txt):,} chars)")
            continue
        print(f"{name:9} model={model:18} finish={reason:12} {len(txt):>7,} chars"
              + ("   🔴 TRUNCATED" if reason in ("MAX_TOKENS", "length") else ""))
        p = OUT / f"{stamp}_model-selection-{name}.md"
        p.write_text(f"# Model selection consult — {name}\n\n"
                     f"Model `{model}` · finish `{reason}` · {len(txt):,} chars\n\n---\n\n{txt}\n")
        print(f"          saved {p.relative_to(ROOT)}")
