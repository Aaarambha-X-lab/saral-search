"""Consult Gemini AND DeepSeek on hard commerce indexing problems.

    uv run python tools/consult_commerce_indexing.py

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

CPD = (ROOT / "src/csearch/model/document.py").read_text()
MAPPING = (ROOT / "src/csearch/index/mapping.py").read_text()
SCHEMA = (ROOT / "ops/solr/configsets/catalog/conf/managed-schema.xml").read_text()

PROMPT = f"""
You are advising the team building **Anvi**, a commerce search platform, on the
HARD PARTS OF COMMERCE INDEXING. Be exhaustive, opinionated and specific. The
reader is the engineer who will design and build this. No generic fluff, no
"it depends" without saying what it depends on.

=====================================================================
1. THE PRODUCT
=====================================================================
Anvi is a commerce search platform positioned as an **Endeca migration
instrument**: Oracle Endeca is end-of-life, thousands of large retailers still
run revenue on it (plus ATG and WebSphere Commerce), and those migrations stall
because (a) nobody can prove the replacement ranks as well, and (b) years of
merchandising configuration would have to be rebuilt.

Stack: Python, FastAPI, **Apache Solr 10**, Postgres. Self-hosted inside the
customer's own VPC / on-premises. Postgres is the source of truth; Solr is a
disposable projection that can always be rebuilt (blue/green with verify before
alias swap).

Query pipeline, 10 stages, in this order:
  parse -> synonyms -> page -> rules -> retrieve -> rerank -> navigate ->
  attributes -> spell -> present

Retrieval is hybrid: lexical (edismax) + dense vector (multilingual-e5-small,
384-dim, ONNX on CPU), fused with Reciprocal Rank Fusion (k=60, lexical weight
1.0, vector 0.4) IN THE APPLICATION LAYER, because Solr silently drops `sort`
when `rq={{!rerank}}` is present. Optional cross-encoder rerank (ms-marco-
MiniLM-L6), opt-in per request.

Merchandising already shipping: landing pages selected by trigger (page type +
navigation state + audience segment), depth-before-breadth resolution,
cartridges/widgets in zones, boost (multiplicative), bury, pin (Solr
QueryElevationComponent with forceElevation), redirect, filter, scheduling,
audience segments, query-side synonyms. Document-level entitlement tokens are
applied as a filter query during retrieval. Multi-tenant, tenant derived from
the API credential.

Measured on 4,998 real Amazon ESCI products with 5,482 human relevance
judgements: nDCG@10 lexical 0.527, vector 0.492, fusion 0.537, +rerank 0.569.

=====================================================================
2. THE CANONICAL PRODUCT DOCUMENT -- ACTUAL SOURCE, NOT A SUMMARY
=====================================================================
```python
{CPD}
```

=====================================================================
3. WHAT ACTUALLY REACHES SOLR -- ACTUAL SOURCE
=====================================================================
```python
{MAPPING}
```

=====================================================================
4. THE SOLR SCHEMA -- ACTUAL SOURCE
=====================================================================
```xml
{SCHEMA}
```

=====================================================================
5. WHAT WE HAVE VERIFIED IS MISSING (we read the code, these are facts)
=====================================================================
- `RetrievalPlan.collapse` exists and the adapter emits
  `{{!collapse field=X nullPolicy=expand}}`, but NOTHING in the application ever
  sets it and no request field exposes it. Variant rollup is therefore plumbed
  but unreachable.
- `Attribute.is_variant_axis` is in the model and is **NOT indexed**. At query
  time we cannot tell which attributes are variant axes.
- `Image.variant_axis_value` (the swatch image per variant value) is in the
  model and is **NOT indexed**.
- `Relationships.bundle_components`, `parent_id` and `children` are in the model
  and are **NOT indexed at all**. `RecordType` has BUNDLE and KIT values that
  nothing can act on.
- Prices are emitted as a dynamic field `price_grp_f_{{group}}` declared
  `indexed="false" stored="false" docValues="true"`. So a price can be SORTED
  and FACETED on but **cannot be filtered** (no price-range filter), and cannot
  be retrieved. The price returned in the display payload is
  `doc.prices[0].list_price` -- the FIRST price group in the list, not the
  price group belonging to the requesting customer.
- Availability (`availability_s`, `inv_total_i`) is indexed but never used in
  ranking or filtering. Out-of-stock ranks identically to in-stock.
- There is no typeahead/autocomplete endpoint, no recommendations, no
  thesaurus, no SEO URL resolution, no learning-to-rank, no image search query
  path (the `image_vector` field is indexed but never queried).

=====================================================================
6. THE THREE PROBLEMS THE PRODUCT OWNER RAISED, IN HIS WORDS
=====================================================================
He is an experienced commerce search practitioner. Quoting him:

  "variants, what I have seen is colour/size variants -- that's multiple, but
   only COLOUR variants would work as we need to roll up and show the swatches
   and how many variants available based on colours"

  "second, sometimes we see BUNDLES where bundle is not a product but individual
   products associated with a dummy product"

  "MULTI-TIER PRICING -- same product price might differ for different customers
   based on customer type, points etc"

  "and there are 1000 more of this kind of situation for indexing"

=====================================================================
7. QUESTIONS -- answer every one, numbered, in order, in depth
=====================================================================

**7.1 VARIANT ROLLUP.** Design it properly for Solr 10.
   a. How should the rollup axis be CONFIGURED? It differs by category (shoes
      roll up by colour, not size) and by retailer. Where does that config live
      -- in the document, in the category, in merchandising rules?
   b. How do we return swatches and "available in 7 colours" in the result?
      What must be indexed that is not indexed today?
   c. **The hard case:** the shopper filters `size=10`. The colour swatches
      shown must be only those colours available IN SIZE 10, and the count must
      change accordingly. How is that done in Solr without a second round trip
      per result row? Compare `{{!collapse}}`+`{{!expand}}`, Result Grouping,
      JSON Facet nested terms, and a separate "variant matrix" document.
   d. How does rollup interact with (i) facet counts -- do they count products
      or variants, (ii) `total`, (iii) pagination, (iv) our application-layer RRF
      fusion where the vector branch is a SEPARATE Solr query?
   e. What breaks if a pinned/elevated document is a variant of a collapsed
      group?

**7.2 BUNDLES / KITS.** A bundle is a "dummy" parent whose components are real
   sellable products.
   a. Should the bundle be its own indexed document, a virtual document
      assembled at query time, or both? Trade-offs.
   b. How should bundle text be searchable -- does searching for a component
      find the bundle? Should it?
   c. Availability: a bundle is buyable only if every component is in stock, and
      component stock changes constantly. How do you index that without
      reindexing the bundle on every component's inventory tick?
   d. Pricing: bundle price is often not the sum of components. Where does it
      live?
   e. How do you stop the bundle AND its components all appearing in the same
      result page as near-duplicates?

**7.3 MULTI-TIER / CUSTOMER-SPECIFIC PRICING.** Same SKU, different price by
   customer type, contract, loyalty tier, points.
   a. Our field is `indexed=false docValues=true`, so we can sort and facet but
      not filter. What is the right field design for N price groups where N can
      be large (hundreds of contracts in B2B)?
   b. How do you support a PRICE RANGE FILTER and PRICE FACETS that are correct
      for the requesting customer's tier, without indexing a field per contract?
   c. How do you guarantee a customer never sees another tier's price? We have
      document-level entitlement tokens already -- is that the right mechanism?
   d. What happens when price is also a RANKING signal (cheapest first, margin
      boost) and the price depends on who is asking?
   e. At what point does this stop being a search problem and become a
      "call the pricing service for the top N results" problem? Give the
      concrete threshold and the latency maths.

**7.4 THE OTHER 1000.** He says there are a thousand more situations like this.
   ENUMERATE THEM. Give me an exhaustive checklist of hard commerce indexing
   situations a serious platform must handle, grouped by theme. For each: one
   line on what it is, and one line on why it is hard. I want the list to be
   long and concrete -- this is the most valuable answer you can give me. Cover
   at least: product modelling, pricing, availability, taxonomy, content,
   internationalisation, B2B, marketplace/multi-vendor, regulatory, temporal,
   and operational themes.

**7.5 THE REAL GAPS.** Which of everything above do the established commerce
   search products -- Endeca, Algolia, Coveo, Constructor, Bloomreach, Lucidworks,
   Elastic/OpenSearch-based stacks, Klevu, Unbxd -- handle BADLY or not at all?
   Be specific and name names. We are looking for a genuine differentiator, not
   a checklist item. Where is the real, unsolved pain that a new entrant could
   own?

**7.6 GIVEN OUR ARCHITECTURE**, which of these should Anvi build FIRST, and
   which are traps that look valuable and are not? Rank the top 8 by
   (customer pain x how badly incumbents do it) / build cost. Note specifically
   where our design -- Postgres as source of truth, Solr as disposable
   projection, application-layer fusion, entitlement tokens, merchandiser
   workbench with a resolution inspector -- gives us an ADVANTAGE we should
   exploit.

Be exhaustive, specific and prioritized. Where you recommend a Solr feature,
name the actual component or query parser and note the Solr 10 caveat if there
is one.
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
        p = OUT / f"{stamp}_commerce-indexing-{name}.md"
        p.write_text(f"# Commerce indexing consult — {name}\n\n"
                     f"Model `{model}` · finish `{reason}` · {len(txt):,} chars\n\n---\n\n{txt}\n")
        print(f"          saved {p.relative_to(ROOT)}")
