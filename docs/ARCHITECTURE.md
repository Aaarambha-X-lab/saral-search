# saral-search — how it fits together

Commerce search on **Solr 10**, built as an **Endeca migration instrument**: parity features exist so
an Endeca deployment can be moved across and *measured*, and the differentiator is cross-lingual
semantic retrieval.

> **Everything below is drawn from the code, 2026-08-13 (`5fb01e7`).** Boxes are marked ⬜ when they
> do **not** exist yet. Read those marks — this system's recurring failure is the thing that looks
> configured and does nothing, so a diagram that flatters it is worse than no diagram.

---

## 1 · The whole system

```mermaid
flowchart LR
    subgraph SRC["1 · Source systems"]
        direction TB
        PIM["PIM"]:::ext
        ERP["ERP"]:::ext
        WMS["WMS"]:::ext
    end

    subgraph WRITE["2 · Ingest — feed/"]
        direction TB
        FEED["POST /feed/{domain}<br/>one domain per request"]:::built
        GUARD["monotonic guard<br/>stale replays dropped"]:::built
        PREC["precedence<br/>whose PIM beats whose ERP"]:::built
        ORPH["orphan replay<br/>unresolved keys held"]:::built
        FEED --> GUARD --> PREC --> ORPH
    end

    PG[("3 · Postgres<br/><b>SOURCE OF TRUTH</b><br/>fragments · rules<br/>synonyms · pages")]:::built

    subgraph ENRICH["4 · Enrich — enrich/"]
        direction TB
        EMB["e5-small multilingual<br/>ONNX · 384-dim<br/>HASH-GATED"]:::built
        RERANK["cross-encoder reranker<br/>NOT wired in"]:::todo
    end

    SOLR[("5 · Solr 10 · SolrCloud<br/><b>DISPOSABLE PROJECTION</b><br/>lexical + dense vector")]:::built

    subgraph READ["6 · Query — query/"]
        direction TB
        PIPE["8-stage pipeline<br/>(see §2)"]:::built
    end

    subgraph SURF["7 · Surfaces"]
        direction TB
        API["POST /search"]:::built
        CONSOLE["/ search console"]:::built
        WB["/workbench/<br/>merchandiser UI"]:::built
    end

    subgraph ANALYTICS["NOT BUILT"]
        direction TB
        EVENTS["event capture<br/>clicks · impressions"]:::todo
        QLOG["query logging"]:::todo
        LTR["Learning to Rank"]:::todo
        EVENTS --> LTR
    end

    SRC --> FEED
    ORPH --> PG
    PG --> EMB
    EMB --> SOLR
    PG -. "blue/green reindex<br/>verify BEFORE alias swap" .-> SOLR

    SOLR --> PIPE
    PG --> PIPE
    PIPE --> API
    API --> CONSOLE
    PG <--> WB

    API -. "nothing is recorded" .-> EVENTS
    QLOG -. "so Query Health<br/>cannot be built" .-> WB

    classDef built fill:#eaf7f1,stroke:#0a7f5f,color:#12352b
    classDef todo fill:#f4f5f7,stroke:#b0bcc6,color:#6b7c8c,stroke-dasharray: 5 4
    classDef ext fill:#eef4fb,stroke:#2b5f9e,color:#1c3b5e
```

**The one rule that governs storage:** Postgres is the source of truth and **Solr is disposable**.
Any Solr collection can be rebuilt from Postgres, which is why reindex is blue/green with a verify
step before the alias swaps — a bad build never serves.

---

## 2 · Query path, and where personalisation happens

Stage **order is the design, not a list**. Each arrow is a stage that may only shape what follows.

```mermaid
flowchart TB
    REQ["request<br/>q · site · <b>nav_state</b> · <b>profile</b> · page_type"]:::inp

    PARSE["<b>parse</b><br/>normalise"]:::built
    SYN["<b>synonyms</b><br/>expand before rules read the query"]:::built
    PAGE["<b>page</b> ⭐<br/>resolve ONE page from the trigger<br/>widgets → plan + zones"]:::hot
    RULES["<b>rules</b><br/>layer on top of the page's plan"]:::built
    RETR["<b>retrieve</b>"]:::built
    NAV["<b>navigate</b><br/>guided navigation from facet counts"]:::built
    SPELL["<b>spell</b><br/>only fires on zero results"]:::built
    PRES["<b>present</b><br/>layout slots, fixed zone order"]:::built

    subgraph BRANCHES["retrieve runs TWO branches"]
        LEX["lexical<br/>edismax · mm=all_partial"]:::built
        VEC["vector kNN<br/>e5-small · POST only"]:::built
    end
    FUSE["fuse in the APPLICATION layer<br/>RRF (lex 1.0 / vec 0.4)"]:::built

    REQ --> PARSE --> SYN --> PAGE --> RULES --> RETR
    RETR --> LEX --> FUSE
    RETR --> VEC --> FUSE
    FUSE --> NAV --> SPELL --> PRES --> OUT["layout · refinements · diag"]:::inp

    classDef built fill:#eaf7f1,stroke:#0a7f5f,color:#12352b
    classDef hot fill:#fff4e5,stroke:#a8620a,color:#5c360a
    classDef inp fill:#eef4fb,stroke:#2b5f9e,color:#1c3b5e
```

**Why fusion happens in the application layer and not in Solr:** Solr answers `rq={!rerank}` *plus*
`sort` by keeping the rerank and **silently discarding the sort**. Running two branches and merging
here is what lets the Endeca sort stack and semantic ranking both survive.

### Personalisation — one mechanism, not two

The `profile` (segment) is **part of the page trigger**, so personalisation is page resolution. There
is no separate targeting system, and that is a deliberate decision (2026-08-13): *"why did this boost
apply?"* must have exactly one answer.

```mermaid
flowchart TB
    T["request at <b>mens &gt; shoes</b><br/>profile = <b>test_a</b>"]:::inp
    W["walk candidates, MOST SPECIFIC FIRST"]:::built
    C1["category:mens&gt;shoes@test_a"]:::hot
    C2["category:mens&gt;shoes@"]:::built
    C3["category:mens@test_a"]:::built
    C4["category:mens@"]:::built
    C5["category:@ &nbsp;(default)"]:::built
    WIN["first LIVE page wins.<br/>status + schedule filter CANDIDACY,<br/>so a draft simply never competes"]:::built

    subgraph EFFECT["the winning page's widgets"]
        BOOST["boost_bury → plan.boosts<br/><i>factor &lt; 1 IS the bury</i>"]:::hot
        PIN["pinned_products → plan.elevate_ids"]:::hot
        CONTENT["banner · rich_text · carousel<br/>→ layout zones"]:::built
    end

    T --> W --> C1 --> C2 --> C3 --> C4 --> C5
    C1 -.->|"if live"| WIN
    WIN --> BOOST
    WIN --> PIN
    WIN --> CONTENT

    classDef built fill:#eaf7f1,stroke:#0a7f5f,color:#12352b
    classDef hot fill:#fff4e5,stroke:#a8620a,color:#5c360a
    classDef inp fill:#eef4fb,stroke:#2b5f9e,color:#1c3b5e
```

Two rules make this behave:

1. **Depth before breadth.** A deeper `nav_state` always outranks a shallower one.
2. **Profile before generic, at the same depth ONLY.** A segment page at depth 2 beats a generic page
   at depth 2, but never beats a generic page at depth 3.

That second rule is what makes **A/B testing and personalisation the same mechanism** rather than two
subsystems. A segment with no variant falls back to the generic page — personalisation never means
"no merchandising for everyone else".

> ⚠️ **The segment is RECEIVED with the request, never computed here.** Membership belongs to the
> commerce platform. There is no segment store and no sync — `profile` is a string the caller sends.

> 🔴 **Until `5fb01e7`, `boost_bury` and `pinned_products` did nothing at all.** They were stored,
> validated and shown in the editor while `PageStage` never touched the query plan. They now write
> the same `plan.boosts` / `plan.elevate_ids` that the rule engine writes — one mechanism, not two.

---

## 3 · Process and deployment

One process. The workbench is **mounted inside** the search API, not deployed beside it.

```mermaid
flowchart TB
    NET["public internet"]:::ext
    CF["Cloudflare (proxied)"]:::ext
    AP["Apache · search.aarambhax.net<br/><b>Basic auth = the ONLY public door</b>"]:::built

    subgraph BOX["VPS3 · 2.25.146.97"]
        subgraph PROC["ONE uvicorn process · 127.0.0.1:8097"]
            FAST["FastAPI<br/>/ · /search · /pages · /rules · /feed"]:::built
            MOUNT["Django + Wagtail ASGI<br/>mounted at /workbench<br/><i>root_path → SCRIPT_NAME</i>"]:::built
        end
        SOLRU["saral-solr · 127.0.0.1:8983<br/><b>no auth at all</b>"]:::warn
        PGU[("Postgres · saral_search")]:::built
    end

    NET --> CF --> AP --> FAST
    AP --> MOUNT
    FAST --> SOLRU
    FAST --> PGU
    MOUNT --> PGU

    classDef built fill:#eaf7f1,stroke:#0a7f5f,color:#12352b
    classDef warn fill:#fdecea,stroke:#b3261e,color:#5c1512
    classDef ext fill:#eef4fb,stroke:#2b5f9e,color:#1c3b5e
```

Both Solr and the API bind to **127.0.0.1 only**; Apache is the sole public door. Solr has no
authentication whatsoever — anything that reaches `:8983` can delete every collection.

**Two identity systems, deliberately different:**

| Surface | Tenancy from | Spoofable? |
|---|---|---|
| `POST /search` and the rest of the API | `X-Tenant-Id` header | **Yes** — a placeholder for real auth; must be set by an authenticating gateway |
| `/workbench/` | the Django **session**, via `WorkbenchProfile` | No — a `?tenant=` in the URL is ignored, and a login with no profile is 403 |

---

## 4 · What is deliberately NOT built

Stating this is the point of the document.

| | Why not |
|---|---|
| **Event capture** (clicks, impressions) | Nothing is recorded. Every CTR-shaped metric therefore does not exist, and must not be shown as zero — an empty metric reads as "no clicks", not as "not measured". |
| **Query logging** | Also absent, which is why the workbench's Query Health screen is not built. |
| **Learning to Rank** | Needs real click traffic. A model trained on synthetic clicks is a model of nothing. |
| **Cross-encoder reranker** | Written and evaluated (gated GO at pool depth 50), but **not wired into the pipeline**. Only `tools/eval_rerank.py` imports it. |
| **Segment sync** | `profile` arrives with the request; there is no segment store. |
| **Audit trail** | Wagtail brings the machinery; nothing is wired to it. `PostgresPageStore.put` overwrites. |
| **Image search** | `image_vector` and the orchestrator are ready, but e5-small is text-only — a CLIP-class model produces a **different vector space**, so image and text vectors cannot be compared without a shared encoder. |

---

## 5 · What has actually been measured

On **4,998 real Amazon products with 5,482 human judgements** (ESCI) — not a judged set we wrote.

| | nDCG@10 | recall@50 (grade ≥ 2) |
|---|---|---|
| lexical only | 0.527 | 0.133 `all` · 0.494 `all_partial` · 0.613 `any` |
| vector only | 0.492 | 0.575 |
| **fusion RRF** | **0.537** | **0.645** |

- 🔴 **RETRACTED: "vector beats lexical by +0.206."** That was measured against a judged set we wrote
  ourselves, full of deliberate vocabulary mismatches — an exam written around the candidate. On
  human judgements, vector **loses** to lexical.
- 🟢 Fusion wins on both metrics, and earns it: the branches fail on different queries. Vector's
  distinct contribution is **coverage** — 0 zero-result queries against lexical's 5.
- 🔴 **RRF vs weighted is still undecided** (0.002 apart). Three judged sets have failed to separate
  them.
- ⚠️ The corpus **is** the judged set, so production recall will be lower. These numbers rank
  configurations; they are not a production recall claim.
