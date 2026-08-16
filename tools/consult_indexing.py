"""Consult Gemini and DeepSeek on INDEXING ONLY.

    uv run python tools/consult_indexing.py

Written fresh rather than derived from another consult by regex substitution --
that is what silently produced an unterminated string literal last time, while
the background wrapper still reported exit code 0 and I reported the consult as
done. It had not run. This script verifies its own output files exist on disk
before claiming anything.

The attribute schema is embedded from the file rather than summarised, because
the previous consult answered field policy and document granularity having seen
only a five-line summary of it.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEYS = json.loads((Path.home() / "Documents/projects/shrutam-website/safety/keys.json").read_text())
OUT = ROOT / "docs" / "CONSULTS"
SCHEMA_SPEC = (ROOT / "docs/superpowers/specs/2026-08-15-attribute-schema.md").read_text()

PROMPT = f"""
You are advising on the **INDEXING AND INGESTION LAYER ONLY** of a commerce
search platform. Do NOT discuss query features, ranking, reranking, facet UX,
typeahead, recommendations or personalisation. If an answer touches query, say
only what the INDEX must carry for it, then move on.

=====================================================================
THE SYSTEM
=====================================================================
Apache Solr 10, Postgres, Python/FastAPI, self-hosted in the customer's data
centre. Postgres is the source of truth; Solr is a disposable projection.

SCALE: 1,000,000 SKUs per tenant. English + Spanish. Multi-tenant. Hardware is
ours to specify -- state what your recommendation needs.

OUR CURRENT INGESTION IS 8 STEPS AND THERE IS ONLY ONE PATH:
1 receive claims at POST /feed/(domain) · 2 validate · 3 monotonic guard (stale
replays dropped and reported) · 4 orphan park/replay · 5 precedence merge into a
canonical document · 6 hash-gated enrichment (embeddings) · 7 map to Solr fields
· 8 blue/green build, verify, alias swap.

Everything goes through all 8, including one inventory number changing.

FACTS WE MEASURED IN THE CODE TODAY -- not assumptions:
- The canonical model has 72 leaf attributes; the mapping emits 37 Solr fields.
  41 model attributes never reach the index at all. A separate attribute
  catalogue puts a REAL commerce SKU at ~154 universal attributes plus 13-26 per
  vertical -- that is the target a registry must govern, NOT the size of our
  model today. An earlier version of this brief conflated the two and said
  "~154 universal attributes ... 30 never reach the index", which is
  self-contradictory; answers given against it should be re-taken.
- Four fields are indexed=true with neither stored nor docValues, so ANY
  non-in-place atomic update silently destroys them: title_es, brand_text,
  attr_t_*, exclude_from_search_b.
- 8 emitted fields are indexed=false so they cannot be filtered -- including
  BOTH price group fields and inv_total_i.
- Solr in-place update requires indexed=false stored=false docValues=true.
  inv_total_i qualifies. availability_s is indexed=true stored=true, so any
  atomic update touching it forces a FULL document reindex.
- The schema has no _root_ and no _nest_path_, so block-join / nested documents
  are impossible without a schema change and a full reindex.
- list_price is dropped whenever a sale price exists (the mapping emits
  "sale_price or list_price"), so "show me discounted items" is impossible.
- Fitment / auto-parts is explicitly PARKED. Do not spend answer on it.

=====================================================================
THE TARGET SCHEMA WE HAVE JUST DESIGNED -- REVIEW IT
=====================================================================
This is the actual specification, not a summary. Critique it hard.

{SCHEMA_SPEC}

=====================================================================
QUESTIONS -- INDEXING ONLY, numbered, in depth
=====================================================================
1. REVIEW THE SCHEMA ABOVE. What is wrong, missing or dangerous? Be specific
   about individual fields and their I/S/D policy. Where does it fail at 1M SKUs?

2. THE AVAILABILITY SPLIT. We propose inv_total_i (n/n/y, in-place, fast lane)
   as the truth, with availability_s (y/y/n, filterable) derived in the slow
   lane, never written in the same update. Is this the standard resolution? What
   breaks? What is the staleness window between them and does it matter?

3. HOW MANY LANES AND WHAT STEPS IN EACH? We propose three: catalogue (12
   steps), price/stock (4 steps, atomic only), relations (dependency-driven).
   Right number? Give the exact step list per lane and say which of our 8 steps
   each lane skips and why.

4. PARTIAL UPDATES AT 1M. Atomic vs in-place: real constraints, commit strategy
   (commitWithin, soft vs hard), segment merge impact, and at what update rate
   does this stop working and you must return to batch?

5. DOCUMENT GRANULARITY. Variant-as-document, product-as-document, or
   parent+child blocks -- judged on INDEX cost at 1M: index size, update
   amplification, ingest cost. We have no _root_/_nest_path_ today, so blocks
   mean a schema change and a full reindex. Worth it? Must it be decided before
   the first large customer?

6. SOLR 10 AT INDEX TIME. What are we not using -- Update Request Processors,
   signature/dedup, classification, field mutation, language detection, atomic
   update handlers, DenseVectorField HNSW tuning (M, efConstruction) at 1M docs.
   Mark [STABLE] / [RECENT] / [UNSURE]. Do not invent parameter names or values.

7. UNIT OF MEASURE. A product sold per each / per metre / per pallet, where both
   price and quantity are UoM-dependent. Is our uom + uom_conv_f + price_basis +
   unit_price_f design right? This blocks B2B industrial for us.

8. CONTRACT PRICING. Hundreds of per-customer contract prices cannot be a field
   per contract. We propose tiers in the index, exact contract price hydrated
   after retrieval for the rows actually shown. Right? At what result-set size
   does hydration become the bottleneck?

9. quantity_by_location. Thousands of stores. A field per location does not
   scale. What is the correct index design for store-level stock and price?

10. DELETES, DELISTS, TENANCY. Hard vs soft delete, what happens when a document
    vanishes from a feed, and how a 1M-SKU rebuild for one tenant avoids
    disturbing another.

11. WHAT BREAKS FIRST going from 5,000 to 1,000,000 SKUs? Name the order of
    failure and the approximate number at which each one fails.

12. THE INGESTION SPEC YOU WOULD WRITE given all of the above: lanes, steps,
    field policy, update strategy, document granularity. This is what we build
    against.

Be specific and prioritized. Index and ingest only.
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
            # A STRUCT, not a boolean -- `false` returns HTTP 400, and thinking
            # is the default and times out on long generations.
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


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"prompt: {len(PROMPT):,} chars (schema spec embedded: {len(SCHEMA_SPEC):,})")
    for name, fn in (("gemini", gemini), ("deepseek", deepseek)):
        try:
            model, txt, reason = fn()
        except Exception as e:  # noqa: BLE001 - report and try the other model
            print(f"{name}: FAILED {type(e).__name__}: {str(e)[:200]}")
            continue
        if not txt or len(txt) > 250_000:
            print(f"{name}: unusable output ({len(txt):,} chars)")
            continue
        p = OUT / f"2026-08-15_indexing-{name}.md"
        p.write_text(f"# Indexing consult - {name}\n\nModel `{model}` - finish "
                     f"`{reason}` - {len(txt):,} chars\n\n---\n\n{txt}\n")
        flag = "  TRUNCATED" if reason in ("MAX_TOKENS", "length") else ""
        print(f"{name:9} {model:20} finish={reason:10} {len(txt):>7,} chars{flag}")

    # Verify rather than trust. Last time the wrapper reported exit code 0 for a
    # script that never parsed, and the files were claimed but absent.
    print("\nVERIFICATION - files actually on disk:")
    ok = True
    for name in ("gemini", "deepseek"):
        p = OUT / f"2026-08-15_indexing-{name}.md"
        if p.exists():
            print(f"  {p.name:38} EXISTS  {p.stat().st_size:,} bytes")
        else:
            print(f"  {p.name:38} MISSING")
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
