#!/usr/bin/env python3
"""Gemini consult — Solr-based e-commerce search platform (SaralSearch).
Convention: max output tokens (65536), full 500% context prompt, log finishReason,
runaway guard, model fallback chain, key rotation on 429.
"""
import json, os, sys, time, urllib.request, urllib.error, pathlib

KEYS_JSON = os.path.expanduser("~/Documents/projects/shrutam-website/safety/keys.json")
MODELS = ["gemini-3.5-flash", "gemini-flash-latest", "gemini-2.5-flash"]
MAX_OUTPUT_TOKENS = 65536
RUNAWAY_CHARS = 250_000


def load_keys():
    """Keys come ONLY from keys.json or the environment. Never hardcode secrets."""
    keys = []
    env = os.environ.get("GOOGLE_AI_API_KEY")
    if env:
        keys.append(env)
    try:
        with open(KEYS_JSON) as f:
            d = json.load(f)
        for k in ("GOOGLE_AI_API_KEY", "GOOGLE_AI_API_KEY_2", "GEMINI_API_KEY"):
            v = d.get(k)
            if isinstance(v, str) and v:
                keys.append(v)
        pool = d.get("GOOGLE_AI_API_KEYS")
        if isinstance(pool, str):
            pool = [p.strip() for p in pool.split(",")]
        if isinstance(pool, list):
            keys.extend([p for p in pool if isinstance(p, str) and p])
    except Exception as e:
        print(f"[warn] keys.json unreadable: {e}", file=sys.stderr)
    seen, out = set(), []
    for k in keys:
        if k not in seen:
            seen.add(k)
            out.append(k)
    if not out:
        raise SystemExit("no API key found in env or keys.json")
    print(f"[info] loaded {len(out)} key(s) from keys.json/env", file=sys.stderr)
    return out


PROMPT = r"""
You are a principal search-relevance engineer with deep, hands-on Apache Solr,
Lucene, Querqy and e-commerce search experience, advising on an actual product
build. Be opinionated, specific, numeric and prioritized. NO generic fluff, no
"it depends" without immediately giving your default choice.

================================================================================
1. THE PRODUCT
================================================================================
Working name: SaralSearch. An open-source-based **e-commerce site search SaaS**
for the Indian market — a genuinely affordable alternative to Algolia / Coveo
Commerce / Searchspring / Bloomreach.

Buyer: Indian D2C and mid-market online retailers (fashion, electronics,
grocery, pharma, B2B industrial catalogs). These are price-sensitive customers
who currently either (a) use their platform's built-in SQL LIKE search, which is
terrible, or (b) can't afford Algolia's per-search pricing at Indian AOVs.

Positioning hypotheses (please challenge these, hard):
  H1. Price — 1/5th of Algolia at Indian scale.
  H2. Indic + Hinglish query handling. Real Indian queries are code-mixed and
      transliterated: "kurti", "chappal", "saree red color", "मोबाइल कवर",
      "ladies purse", "sasta laptop", "bacchon ke jute". Algolia/Coveo handle
      Devanagari and Hinglish transliteration poorly.
  H3. Transparent relevance — we ship Quepid (open-source relevance lab) so the
      customer's own merchandiser can rate results and watch nDCG move. Coveo's
      ranking is a black box.
  H4. Data residency — India-hosted, no data leaves the country.

Team reality: effectively a solo technical founder working with AI coding
agents. This is the single most important constraint. Anything requiring a
dedicated ML team or 6 months of infra work is out of scope. Optimize your
advice for "smallest thing that is genuinely good", not "correct at Google".

================================================================================
2. SCALE AND CONSTRAINTS (real numbers)
================================================================================
- Catalog ceiling: **1,000,000 SKUs max**. (Open question we want your view on:
  whether that ceiling is per-merchant or platform-wide changes the tenancy
  design — please answer for BOTH readings and tell us which you'd design for.)
- Expected tenants: unknown; plausibly 10-100 merchants in year one, catalogs
  ranging 2,000 to 1,000,000 SKUs. Long tail of small catalogs is likely.
- Latency budget: p95 <= 150ms end-to-end for search; <= 60ms for autocomplete
  per keystroke. This is a hard product requirement — Indian mobile users on 4G.
- Update pattern: price and stock change constantly (hourly to real-time);
  full catalog re-index is nightly at most.
- Query mix: heavily short queries — 1 to 3 tokens is the norm in e-commerce,
  with high head/tail skew and lots of brand + attribute queries.

INFRASTRUCTURE WE ALREADY OWN (Hostinger KVM VPS, India/EU region):
- VPS1 "DATA box" 88.222.213.151 — PostgreSQL (shared with other products),
  pgvector, and a llama-server running on :8088 for local embeddings/inference.
- VPS2 "APPS box" 69.62.74.125 — all web apps, cron, deploys via git push.
- Both are modest KVM boxes, NOT big-memory machines. No GPU. Budget matters —
  adding a third box is possible but adding four is not.

================================================================================
3. THE ARCHITECTURE WE HAVE PROVISIONALLY CHOSEN (please stress-test it)
================================================================================
Engine: **Apache Solr 10.0.0** (released 3 March 2026, Java 21, Lucene 10.3) or
fall back to Solr 9.10.1 if plugin compatibility forces it.

Why Solr over alternatives (our reasoning — tell us if it's wrong):
- Apache-2.0, so zero licensing constraint on a commercial closed-source SaaS.
  Elasticsearch is AGPL-3.0 now (network copyleft = unacceptable for SaaS).
  Typesense is GPL-3.0. OpenSearch and Vespa are Apache-2.0 and were considered.
- Best-in-class faceting (json.facet, {!tag}/{!ex} multi-select) which is the
  core of e-commerce category navigation.
- Lucene's Indic analyzer stack (HindiAnalyzer, IndicNormalizationFilter,
  HindiStemFilter, ICU folding) supports H2 above.
- Built-in modules that map 1:1 to paid Coveo features:
  QueryElevationComponent (pinned results), the `ltr` module (Coveo's Automatic
  Relevance Tuning), ManagedSynonymGraphFilterFactory + the
  /schema/analysis/synonyms/ REST endpoint (thesaurus editable with no reindex),
  SuggestComponent (query suggestions).
- Solr 10 specifically added ScalarQuantizedDenseVectorField (4-bit / 7-bit
  scalar quantization), cuVS GPU codec, efSearch/efSearchScaleFactor HNSW
  tuning, patience-based early termination for kNN, and LTR feature-vector
  caching now used in BOTH feature logging and reranking.

Open-source components we plan to adopt (all verified Apache-2.0):
- **Querqy** (github.com/querqy/querqy, active, last push 2026-07-31) — query
  rewriting / rules engine. This replaces building our own "query pipeline".
- **Quepid** (o19s/quepid, very active, last push 2026-08-10) — relevance lab.
- **RRE / Rated Ranking Evaluator** (SeaseLtd, last push 2025-11-21) — CI
  relevance regression testing.
- **Chorus** (querqy/chorus) — reference stack, to study not to ship.
- **SMUI** (querqy/smui) — search management UI. WARNING: last push 2025-06-23,
  i.e. ~14 months stale, only 57 stars. We plan to study its data model and
  build our own admin console instead. Do you agree?
- ClickHouse for clickstream analytics; Valkey (BSD-3, not Redis — Redis went
  RSALv2/SSPL in 2024) for queues/cache; PostgreSQL for rules and tenant config;
  React for the search UI SDK.
- XGBoost or LightGBM to train LambdaMART models exported to Solr LTR JSON.

Planned service topology:
  Shopify/WooCommerce/CSV -> Ingest Worker (normalize, embed, atomic price/stock
  updates) -> Solr (Querqy plugin + ltr module) <- Query Service (Querqy rules,
  hybrid BM25+kNN with RRF fusion, elevate, optional cross-encoder rerank) <-
  React Search SDK. Plus: Admin Console -> Postgres rules DB; event pipeline ->
  ClickHouse -> XGBoost -> LTR model.

================================================================================
4. WHAT WE MOST WANT FROM YOU: VECTOR / EMBEDDING STRATEGY
================================================================================
This is the part we are least sure about and where we want maximum depth.
E-commerce search is dominated by SHORT queries (1-3 tokens), and the literature
(BEIR, and the WANDS benchmark where BM25 and pure kNN were statistically
indistinguishable at NDCG ~0.698) suggests dense retrieval is NOT reliably
better than BM25 here — the gain comes from fusion. We need to know exactly how
to spend our vector budget, or whether to spend it at all in v1.

================================================================================
5. NUMBERED QUESTIONS — answer every one, in order, concretely
================================================================================

ENGINE AND TENANCY
Q1. Is Solr genuinely the right engine for this product, or are we rationalizing
    a preference? Compare honestly against OpenSearch (built-in hybrid
    normalization-processor and RRF score-ranker-processor) and Vespa for THIS
    workload (<=1M SKU, multi-tenant, <=150ms p95, solo founder, no GPU).
    Give a clear verdict and the conditions under which you'd switch.
Q2. Solr 10 vs Solr 9.10.1: given that Querqy is a Java plugin JAR coupled to a
    Solr version, and Solr 10 only shipped in March 2026, which do we start on?
    What is the actual risk of Querqy lagging Solr major versions, and what is
    the migration cost if we start on 9.10.1?
Q3. Multi-tenancy: collection-per-tenant vs one shared collection with a
    server-injected tenant_id filter and composite routing. Specifically:
    (a) How bad is the BM25 IDF-pollution problem in practice when unrelated
        catalogs share a collection? Give a realistic magnitude, not a hand-wave.
        Does Solr's ExactStatsCache / stats caching help or is it irrelevant here?
    (b) At what tenant count does SolrCloud collection-per-tenant actually break
        down? Is it 100? 500? 5,000? What's the failure mode (ZooKeeper watches,
        overseer, heap, file handles)?
    (c) Your recommended design for BOTH the "1M SKU per merchant, few merchants"
        and the "1M SKU total, many small merchants" readings.

EMBEDDINGS — THE CORE ASK
Q4. Which embedding model would you actually pick for Indian e-commerce product
    search, and why? Consider: BGE-M3, multilingual-e5 (small/base/large),
    MuRIL, IndicBERT, LaBSE, jina-embeddings-v3, gte-multilingual, Cohere
    embed-multilingual, OpenAI text-embedding-3-small. Requirements: handles
    Hinglish/code-mixed and Latin-script transliteration of Hindi, short queries,
    brand names and alphanumeric model codes; must run on CPU on a modest VPS or
    be cheap via API; MUST be commercially licensed (flag any CC-BY-NC or other
    non-commercial licenses explicitly — this is a hard blocker for us).
    Give a first choice and a fallback, with dimension counts.
Q5. Dimensionality and quantization. Given Solr 10's ScalarQuantizedDenseVectorField
    at 4-bit vs 7-bit: what is the realistic recall loss on SHORT product queries?
    Is Matryoshka-style dimension truncation (e.g. 1024 -> 256) a better lever
    than scalar quantization, or should we use both? Give us the memory math for
    1M SKUs at your recommended configuration.
Q6. WHAT do we embed? Product title only, title+brand+category, a templated
    natural-language sentence, or the full description? Does including the
    description hurt on short queries (dilution)? Is multi-vector per product
    (title vector + attribute vector) worth the cost in Solr, which — unlike
    Vespa — does not support multiple vectors per document natively?
Q7. Query-side vs document-side asymmetry: models like e5 need "query: " and
    "passage: " prefixes. How much does getting this wrong cost? Any other
    common asymmetry mistakes in production e-commerce vector search?
Q8. Should we embed the QUERY at request time (adds model latency to every
    search) or cache query embeddings? Given a 150ms p95 budget on CPU, what's
    the realistic per-query embedding latency for your recommended model, and
    what caching strategy do you recommend given e-commerce head/tail skew?
Q9. CRITICAL OPERATIONAL TRAP we want confirmed or denied: in Solr/Lucene, an
    atomic update (e.g. setting a new price) internally deletes and reindexes the
    document from stored fields. What happens to a DenseVectorField on atomic
    update — must it be stored to survive? If so, what's the memory/disk cost of
    storing 1M vectors, and what's the correct pattern for frequent price/stock
    updates on documents that carry embeddings? This directly threatens our
    ingest design, so be precise.

HYBRID SEARCH AND RANKING
Q10. Hybrid fusion: RRF vs weighted linear combination for e-commerce. Where
     should fusion happen — in Solr via {!bool should=$lex should=$knn}, or in
     our application layer? Give the concrete Solr query shape you'd use and the
     RRF k value you'd start with.
Q11. FACET CORRECTNESS TRAP: when you fuse a lexical branch and a kNN branch,
     what result set do facet counts come from? Naively the facets reflect only
     one branch, which produces wrong counts on category pages. How do you solve
     this correctly in Solr? This is a real product-breaking issue for us.
Q12. Is a cross-encoder reranker (e.g. bge-reranker-v2-m3) viable at all on CPU
     within a 150ms p95 budget? If not, what's the cheapest reranking that still
     helps — and at what top-k?
Q13. Solr's `ltr` module: what is the realistic minimum click volume before a
     LambdaMART LTR model beats well-hand-tuned boosts? Per merchant or pooled
     across merchants? What's the cold-start strategy for a brand-new merchant
     with zero clicks? Can we pool click data across tenants legally/technically
     to bootstrap, and is that a good idea?
Q14. Known interaction risk we could not find documentation for: do
     QueryElevationComponent (pinned/elevated docs) and LTR reranking conflict?
     Are elevated documents excluded from rerank, or can the model reorder them?
     What's the correct configuration if a merchandiser's pin must always win?

THE GAPS
Q15. Typo tolerance is Solr's genuine weakness vs Algolia/Typesense. Give a
     concrete, implementable strategy to close this gap: SpellCheckComponent vs
     edge-ngram fields vs a learned correction model from query logs vs using
     the embedding as a fuzzy fallback. What do serious Solr e-commerce shops
     actually do? Include the Indic/transliteration case ("kurthi" -> "kurti").
Q16. Query understanding / attribute extraction ("red nike shoes size 9" ->
     structured filters). Is this worth building in v1? spaCy NER vs a small
     LLM call at query time vs dictionary/gazetteer matching against the
     catalog's own attribute values. Latency and maintenance implications.
Q17. Zero-result queries: what's the correct fallback ladder to guarantee we
     never show an empty page, without showing garbage?
Q18. Autocomplete at <=60ms per keystroke: SuggestComponent vs a separate
     dedicated index vs an in-memory FST service. What do you recommend, and how
     do we make suggestions popularity-weighted and per-tenant?

BUSINESS AND SCOPE
Q19. Given the solo-founder constraint, what is the MINIMUM feature set for a
     first PAYING customer within 90 days? Be ruthless — tell us explicitly what
     to CUT from the architecture above for v1. Should vectors be in v1 at all?
Q20. Where does our infrastructure break first (VPS1 + VPS2, no GPU, modest RAM)?
     Give us the sizing math and the first bottleneck we'll hit.
Q21. Challenge our positioning hypotheses H1-H4. Which are real moats and which
     are delusions? Is Indic/Hinglish handling actually defensible or will
     Algolia close it with one model update? Be blunt.
Q22. What do teams building e-commerce search on Solr most commonly get WRONG?
     Give us the top 5 mistakes with the specific symptom each produces.
Q23. Anything important we have not asked about but should have.

================================================================================
Answer with concrete configs, field types, query syntax, numbers and named
models. Prioritize: mark each recommendation as [V1], [V2] or [SKIP].
Be opinionated, specific, prioritized — no generic fluff.
"""


def call(model, key, prompt):
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{model}:generateContent?key={key}")
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "maxOutputTokens": MAX_OUTPUT_TOKENS,
            "temperature": 0.4,
        },
    }).encode()
    req = urllib.request.Request(url, data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.load(r)


def main():
    # Optional: consult.py <prompt_file> <output_md>  — falls back to the built-in PROMPT
    prompt = PROMPT
    out_path = "/private/tmp/search-consult/2026-08-11_solr-ecommerce-search-platform.md"
    if len(sys.argv) >= 3:
        prompt = pathlib.Path(sys.argv[1]).read_text()
        out_path = sys.argv[2]

    keys = load_keys()
    print(f"[info] prompt chars = {len(prompt)}", file=sys.stderr)
    for model in MODELS:
        for ki, key in enumerate(keys):
            try:
                t0 = time.time()
                data = call(model, key, prompt)
            except urllib.error.HTTPError as e:
                msg = e.read().decode()[:300]
                print(f"[warn] {model} key#{ki} HTTP {e.code}: {msg}", file=sys.stderr)
                if e.code in (429, 503):
                    time.sleep(2)
                    continue
                break
            except Exception as e:
                print(f"[warn] {model} key#{ki} error: {e}", file=sys.stderr)
                continue

            cands = data.get("candidates") or []
            if not cands:
                print(f"[warn] {model} no candidates: {str(data)[:400]}", file=sys.stderr)
                continue
            fr = cands[0].get("finishReason")
            parts = cands[0].get("content", {}).get("parts", []) or []
            txt = "".join(p.get("text", "") for p in parts)
            usage = data.get("usageMetadata", {})
            print(f"[info] model={model} key#{ki} finishReason={fr} "
                  f"chars={len(txt)} usage={usage} elapsed={time.time()-t0:.1f}s",
                  file=sys.stderr)

            if not txt or len(txt) > RUNAWAY_CHARS:
                print(f"[warn] {model} runaway/empty (chars={len(txt)}) -> next model",
                      file=sys.stderr)
                break
            if fr == "MAX_TOKENS":
                print("[warn] TRUNCATED at MAX_TOKENS — saving anyway, flag to user",
                      file=sys.stderr)

            out = pathlib.Path(out_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(
                f"# Gemini consult — Solr e-commerce search platform\n\n"
                f"- Date: 2026-08-11\n- Model: {model}\n- finishReason: {fr}\n"
                f"- Output chars: {len(txt)}\n- Usage: {usage}\n\n---\n\n{txt}\n"
            )
            print(f"[ok] saved -> {out}", file=sys.stderr)
            print(txt)
            return 0
    print("[fail] all models/keys exhausted", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
