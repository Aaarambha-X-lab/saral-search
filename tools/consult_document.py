"""Gemini consult: is the Anvi product document actually going to sell the product?

Follows the house convention: gemini-3.5-flash, 64k output budget, full context
rather than a thin prompt, finishReason logged, runaway guard, saved under
docs/CONSULTS/.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

KEYS = Path.home() / "Documents/projects/shrutam-website/safety/keys.json"
OUT = Path(__file__).resolve().parents[1] / "docs" / "CONSULTS"
MODELS = ["gemini-3.5-flash", "gemini-flash-latest", "gemini-2.5-flash"]

PROMPT = """
You are advising on a PRODUCT DOCUMENT (a PDF) for a commerce search platform.
Be opinionated, specific and prioritized. No generic fluff. Assume the reader of
your answer is the engineer who will rewrite the document today.

=====================================================================
THE PRODUCT — "Anvi"
=====================================================================
Commerce search platform. Python package `csearch`, Apache Solr 10, Postgres,
FastAPI. Self-hosted inside the customer's own VPC / on-prem. Positioned as an
ENDECA MIGRATION INSTRUMENT: Oracle Endeca is end-of-life, thousands of large
retailers still run revenue on it (plus ATG and WebSphere Commerce), and those
migrations stall for two reasons — (a) nobody can prove the replacement ranks as
well, decisions are made on demos not measurements; (b) years of merchandising
configuration (landing pages, dimension hierarchies, cartridges, boosts, buries,
pins, redirects, synonyms) would have to be rebuilt in a new vendor's model, and
the merchandising team correctly sees that as risk with no upside for them.

So Anvi deliberately PRESERVES the Endeca conceptual model (pages, triggers,
cartridges, guided navigation, depth-before-breadth resolution), ships an offline
nDCG evaluation harness so parity is a NUMBER, and spends most of its effort on
EXPLAINABILITY.

WHAT IS BUILT AND MEASURED (all real, all verified):
- 9-stage query pipeline: parse -> synonyms -> page -> rules -> retrieve ->
  rerank -> navigate -> spell -> present.
- Hybrid retrieval: lexical (edismax) + dense vector (multilingual-e5-small,
  384-dim, ONNX on CPU), fused with Reciprocal Rank Fusion IN THE APPLICATION
  LAYER (Solr silently drops `sort` when `rq={!rerank}` is present).
- Optional cross-encoder rerank (ms-marco-MiniLM-L6), opt-in per request.
- MEASURED on 4,998 real Amazon products with 5,482 HUMAN relevance judgements
  (ESCI dataset): lexical only nDCG@10 = 0.527; vector only = 0.492; fusion RRF
  = 0.533-0.537; fusion + cross-encoder rerank = 0.569. Latency on production
  hardware (4 CPU cores, no GPU): 112ms -> 266ms with rerank.
- We RETRACTED an earlier internal claim that "vector beats lexical by +0.206" —
  it had been measured against a judged set we wrote ourselves, full of
  deliberate vocabulary mismatches. On human judgements vector LOSES to lexical.
- Merchandiser workbench: 8 screens, Django/Wagtail MOUNTED INSIDE the FastAPI
  app (one process, one port): Inspector (why a page resolved), Trigger tree,
  Page editor, Preview, Schedule timeline, Query health, Synonyms, Wagtail admin.
- THE RESOLUTION INSPECTOR is the thing we believe is genuinely differentiated:
  when a merchandiser asks "why is this banner showing?", it prints the whole
  candidate walk with a verdict per candidate — absent / draft / expired /
  not-yet / archived / exact-skipped / matched / never-reached — because each
  implies a DIFFERENT corrective action.
- Ingestion: claim-based (PIM claims title, ERP claims price, WMS claims stock),
  monotonic guard against stale replays, configurable source precedence, orphan
  replay, blue/green reindex with verify-before-alias-swap.
- Security: bearer API keys -> Principal, scopes (admin does NOT imply search),
  tenant derived from the credential and no header can change it, DOCUMENT-LEVEL
  ENTITLEMENT TOKENS enforced during retrieval, per-credential rate limiting,
  append-only audit written in the SAME DB TRANSACTION as the change it records,
  tenant isolation tested at both the route layer and the store layer, CycloneDX
  SBOM + weekly CVE scan.
- Privacy: no personal data by default; behavioural capture exists but is OFF
  unless a pepper is configured; consent is an input with no default; HMAC
  pseudonymisation; DSAR export/erase; events never reach Solr (a rebuild would
  undo an erasure).
- Postgres is the source of truth, Solr is a disposable projection.

WHAT IS HONESTLY NOT BUILT:
- No platform connectors at all (ATG / WCS / Shopify / SFCC) — only a generic
  POST /feed/{domain} endpoint plus a stable adapter contract.
- No recommendations. No thesaurus (synonyms only). No SEO URL resolution.
- NO HIGH AVAILABILITY: single Solr node, single shard, no replication.
- No SSO/OIDC for merchandisers, no approval workflow, no learning-to-rank.
- CROSS-LINGUAL RETRIEVAL DOES NOT WORK: a Spanish query "ventilador de techo"
  against an English catalogue returns air vents, not ceiling fans. Two candidate
  causes not yet separated: the corpus may contain no Spanish fan products at
  all; and when the strict lexical pass finds nothing the pipeline loosens and
  injects ~1,800 weak matches into the fusion, drowning the vector branch.

=====================================================================
THE DOCUMENT AS IT STANDS — AND WHY THE OWNER IS UNHAPPY
=====================================================================
I produced a 27-page A4 PORTRAIT PDF with 20 sections and exactly ONE diagram
(a wide left-to-right master architecture diagram). Everything else is prose,
tables and a couple of code blocks. Sections: how to read this / executive
summary / the name / a plain-language primer on how search works / the problem /
what the industry lacks / architecture / ingestion / NLP & enrichment / the query
pipeline / semantic search / merchandising & personalisation / the workbench /
explainability / measured parity / analytics / security & privacy / deployment /
capability matrix / what is not built / appendix.

The owner's reaction, verbatim and angry:
  1. "I asked for more diagrams, flows etc — you created just wording."
  2. "decide first WHERE you will build WHAT" (i.e. plan placement before writing)
  3. "does it look professional?"
  4. "document does not show WHAT WE ARE BUILDING — jo dikhta hai wahi bikta hai"
     (Hindi: 'what is visible, is what sells').

Point 4 is the one I most need your help with. He is saying the document is
abstract: it TALKS about a workbench and an inspector and a search console, but
it never SHOWS them. The product is real and running — I can capture real
screenshots of all 8 workbench screens, the search console, real result sets,
and real JSON diagnostics.

DECISIONS ALREADY LOCKED BY THE OWNER (do not relitigate):
- Palette: navy (#12294A) + copper (#B5651D) on warm paper. Enterprise, not
  startup-green.
- Format: FULL A4 LANDSCAPE throughout, two-column body text.
- Audience, in his words: "friends, search architects, tech people and managers"
  — so a genuinely mixed readership, from non-technical to deeply technical.

MY CURRENT PLAN (critique it hard — tell me what to cut):
14 diagrams, one per concept: the four problems of search; why migrations stall;
master architecture (built); claim/precedence flow; blue-green reindex timeline;
bi-encoder vs cross-encoder; 9-stage pipeline swimlane; RRF fusion worked
example; page resolution walk tree; workbench screen map; inspector verdict walk;
nDCG bar chart; request security path; deployment topology.

=====================================================================
QUESTIONS — answer each explicitly, numbered, in order
=====================================================================
1. "Jo dikhta hai wahi bikta hai." Concretely: what is the right BALANCE and
   ORDER of (a) real product screenshots, (b) abstract diagrams, (c) prose, for
   THIS audience? Should screenshots lead each section, or be gathered into a
   "the product" section early? Give me a rule I can apply mechanically.

2. Which of my 14 diagrams genuinely earn their page, and which are filler that
   a smart reader will skim? Rank them. Tell me which to CUT.

3. What diagrams or visuals am I MISSING that would land the value faster? Think
   specifically about what makes an Endeca migration buyer or a search architect
   sit up.

4. What is the strongest possible NARRATIVE ORDER for this document given the
   mixed audience? Should the executive summary be page 1, or should a visual
   "here is the product" spread come first? Give me a concrete section running
   order with page-count budgets.

5. How should the honest gaps (no connectors, no HA, cross-lingual broken) be
   presented so the document reads as CREDIBLE rather than as unfinished? Is a
   dedicated "what is not built" section right, or should gaps be inline?

6. Is full landscape + two columns actually right for a document that mixes wide
   screenshots, wide diagrams and prose? Any traps?

7. What would make a search architect specifically trust this document? What
   detail do they look for that a marketing document always omits?

8. What is the single biggest weakness in the plan above that I have not asked
   you about?

Be opinionated, specific, prioritized — no generic fluff.
"""


def ask(model: str, key: str) -> tuple[str, str]:
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
        data=json.dumps({
            "contents": [{"parts": [{"text": PROMPT}]}],
            "generationConfig": {"maxOutputTokens": 65536, "temperature": 0.7},
        }).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.load(r)
    c = d["candidates"][0]
    txt = "".join(p.get("text", "") for p in c.get("content", {}).get("parts", []))
    return txt, c.get("finishReason", "?")


def main() -> None:
    key = json.loads(KEYS.read_text())["GOOGLE_AI_API_KEY"]
    for model in MODELS:
        try:
            txt, reason = ask(model, key)
        except Exception as e:  # noqa: BLE001 - try the next model
            print(f"{model}: {type(e).__name__}: {str(e)[:160]}")
            continue
        # Runaway guard: 2.5-flash has produced megabyte repetition loops.
        if not txt or len(txt) > 250_000:
            print(f"{model}: unusable output ({len(txt):,} chars) -- next model")
            continue
        print(f"MODEL {model} | finishReason={reason} | {len(txt):,} chars")
        if reason == "MAX_TOKENS":
            print("WARNING: truncated -- the answer is incomplete")
        OUT.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y-%m-%d")
        p = OUT / f"{stamp}_product-document-design.md"
        head = (f"# Gemini consult — Anvi product document design\n\n"
                f"Model `{model}` · finishReason `{reason}` · {len(txt):,} chars\n")
        p.write_text(f"{head}\n---\n\n{txt}\n")
        print(f"saved {p}")
        return
    raise SystemExit("every model failed")


if __name__ == "__main__":
    main()
