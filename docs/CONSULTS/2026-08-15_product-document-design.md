# Gemini consult — Anvi product document design

Model `gemini-3.5-flash` · finishReason `STOP` · 13,681 chars

---

Here is the direct, actionable blueprint for rewriting the Anvi product document today.

---

### 1. "Jo Dikhta Hai Wahi Bikta Hai" (The Visual Balance Rule)

**The Rule:** **Visual-First Anchoring (40% Visual, 60% Prose/Code).**
Do not gather screenshots into a "product gallery" at the beginning or end. This makes the document look like a marketing pitch or an afterthought. Instead, use a mechanical layout rule: **Every single page spread must lead with a visual anchor on the left, explained by dense, technical prose on the right.**

```
+------------------------------------------+
|                 PAGE SPREAD              |
| +--------------------+ +---------------+ |
| |                    | |               | |
| |  VISUAL ANCHOR     | |  TECHNICAL    | |
| |  (Screenshot or    | |  PROSE / CODE | |
| |   System Flow)     | |               | |
| |                    | |               | |
| +--------------------+ +---------------+ |
+------------------------------------------+
```

*   **Left Column (or Left Page):** The visual proof. This is either a high-resolution screenshot of the running UI (with real data, not placeholders) or a highly specific system flow diagram.
*   **Right Column (or Right Page):** The technical explanation, mathematical formulas, and JSON schemas.
*   **The Psychological Effect:** The business stakeholder looks at the left (UI/outcomes), sees the product is real, and feels safe. The search architect looks at the right (mechanics/proof), sees the depth, and trusts the system.

---

### 2. Diagram Audit: Keep, Merge, and Cut

Your list of 14 diagrams has too much filler. We must cut the noise so the high-value architectural diagrams get the attention they deserve.

#### The Ranking:
1.  **Rank 1: The 9-Stage Query Pipeline Swimlane (KEEP).** Architects live and die by the request lifecycle. Show exactly where parse, synonym expansion, page-matching, rules, Solr retrieval, RRF fusion, cross-encoder reranking, navigation, spellcheck, and presentation occur.
2.  **Rank 2: The Merchandising Resolution Walk (MERGE & KEEP).** Combine *Page resolution walk tree* and *Inspector verdict walk*. This is your core differentiator. Show a tree where a query runs down candidates and gets marked with explicit verdicts (`exact-skipped`, `matched`, `never-reached`).
3.  **Rank 3: The Endeca-to-Anvi Conceptual Map (NEW - See Q3).** Essential for the migration buyer.
4.  **Rank 4: Ingestion Lifecycle (MERGE & KEEP).** Combine *Claim/precedence flow* and *Blue-green reindex timeline*. Show how Postgres claims (PIM, ERP, WMS) resolve, write to the offline Solr index, run verification, and swap the alias.
5.  **Rank 5: The Latency/Accuracy Frontier (NEW - See Q3).**
6.  **Rank 6: Master Architecture (KEEP).** Show the single-port FastAPI/Django/Wagtail process talking to Postgres and the single Solr node.

#### The Cuts (Remove immediately):
*   **CUT: "Four problems of search" & "Why migrations stall".** This is generic sales deck fluff. Your audience already knows why they are reading this document.
*   **CUT: "Bi-encoder vs cross-encoder".** This is textbook NLP theory. Search architects already know this; managers do not care. Just state that you use E5-small and MiniLM-L6.
*   **CUT: "RRF fusion worked example".** Do not draw boxes for math. Write the actual algebraic formula and show a clean markdown table of scores instead.
*   **CUT: "Workbench screen map".** Do not map screens abstractly. Just show the actual high-quality screenshots of the Page Editor and Trigger Tree.
*   **CUT: "Deployment topology" & "Request security path".** Merge these into the Master Architecture diagram. A single-node deployment does not deserve its own diagram.

---

### 3. The Missing Visuals

You are missing two diagrams that directly address the pain points of an Endeca migration buyer:

#### Visual 1: The Endeca-to-Anvi Conceptual Map
A side-by-side transition table showing how their existing, multi-million dollar investments in Endeca configuration map directly to Anvi.

| Endeca Concept | Anvi Equivalent | Storage / Execution Layer |
| :--- | :--- | :--- |
| **Experience Manager (XM)** | Wagtail Page Editor | Postgres / FastAPI Router |
| **Dimension Hierarchies** | Solr Facets & Guided Nav | Solr 10 Aggregations |
| **Cartridges** | Presenter Components | FastAPI JSON Presentation Layer |
| **Triggers (Search/Dim)** | Page Match Engine | `csearch` Rule Engine |
| **Boost / Bury / Pin** | Merchandising Rules | Solr `bq` / `pq` / Query Elevation |

#### Visual 2: The Latency vs. Accuracy Frontier
A scatter plot showing the exact trade-offs of your four retrieval modes. This proves you are not hand-waving performance.

*   **X-axis:** Latency (ms) [0 to 300ms]
*   **Y-axis:** nDCG@10 [0.45 to 0.60]
*   Plot four distinct points with labels:
    1.  *Lexical Only* (112ms, 0.527 nDCG)
    2.  *Vector Only* (135ms, 0.492 nDCG)
    3.  *RRF Hybrid* (160ms, 0.537 nDCG)
    4.  *Hybrid + Cross-Encoder Rerank* (266ms, 0.569 nDCG)

---

### 4. The Strongest Narrative Order (16-Page Budget)

Structure the document to hook the business decision-maker in the first 4 pages, then dive deep into the technical implementation details for the architect.

| Page | Section | Visual Anchor (Left) | Core Content (Right) |
| :--- | :--- | :--- | :--- |
| **1** | **Cover** | High-end Navy/Copper graphic | Title: *Anvi: The Endeca Migration Engine* |
| **2** | **The Parity Proof** | Latency vs. Accuracy Frontier Plot | Executive Summary. Why migrations stall, and how we prove parity with a number (nDCG@10 = 0.569). |
| **3** | **Endeca Preservation** | Endeca-to-Anvi Conceptual Map | How we protect years of merchandising work without rebuilding the data model. |
| **4** | **The Workbench** | Screenshot: Page Editor & Trigger Tree | How merchandisers control the experience without developer tickets. |
| **5** | **The Inspector** | Screenshot: Resolution Inspector UI | The killer feature: instantly answering "Why is this banner showing?" |
| **6** | **Resolution Mechanics** | Resolution Walk Tree Diagram | The technical logic of candidate evaluation (`exact-skipped`, `matched`, etc.). |
| **7** | **The Query Pipeline** | 9-Stage Pipeline Swimlane | Step-by-step lifecycle of a search query from request to response. |
| **8** | **Hybrid Retrieval** | Code Block: FastAPI RRF Implementation | Lexical (edismax) + Dense Vector (E5 ONNX). Why RRF is in the app layer. |
| **9** | **Reranking Engine** | MiniLM Cross-Encoder Flow | The opt-in reranker. Latency/relevance trade-offs. |
| **10** | **Ingestion Pipeline** | Claim-based Ingestion Sequence | Source precedence (PIM vs. ERP) and the blue/green swap lifecycle. |
| **11** | **Security & Isolation** | Unified Security Architecture Diagram | API keys, scopes, tenant derivation, and document-level entitlement tokens. |
| **12** | **Privacy First** | Data Flow (No-PII architecture) | Behavioural capture off-by-default, HMAC pseudonymisation, Solr bypass. |
| **13** | **Operational Guardrails** | "What is Honestly Not Built" Table | Transparent limitations: No HA, no connectors, Spanish vector dilution. |
| **14** | **The API Contract** | Code Block: Complete Request/Response JSON | The exact inputs and outputs of the `/search` endpoint. |
| **15** | **The Evaluation Harness** | Screenshot: Offline nDCG CLI / Report | How to run the ESCI evaluation dataset on customer data. |
| **16** | **Back Cover** | Minimalist Navy/Copper branding | Technical requirements, hardware specs, and contact details. |

---

### 5. Framing the Honest Gaps

Do not hide your limitations in an appendix. Present them as **deliberate architectural choices** that favor simplicity, predictability, and speed.

*   **No High Availability (Single Solr Node):**
    *   *The Pitch:* **"Operational Simplicity over Distributed Complexity."**
    *   *The Reality:* SolrCloud with ZooKeeper is the leading cause of search downtime in production. Anvi treats Solr as a disposable, single-node projection of Postgres. Because Postgres is the source of truth, a corrupted or lost Solr index can be rebuilt from scratch in minutes.
    *   *How to scale:* If read-scalability is required, run multiple stateless FastAPI/Solr containers behind a load balancer, treating them as read-only replicas populated from the shared Postgres instance.
*   **No Platform Connectors:**
    *   *The Pitch:* **"Zero Vendor Lock-In."**
    *   *The Reality:* Out-of-the-box connectors to legacy systems like ATG or WCS are fragile and break during upgrades. Anvi provides a single, high-performance, validated `POST /feed/{domain}` endpoint. We provide clean Python adapter templates instead of expensive, black-box connectors.
*   **Cross-Lingual is Broken (Spanish):**
    *   *The Pitch:* **"Strict Guardrails Against Noise."**
    *   *The Reality:* We do not allow weak vector matches to pollute the search results. In hybrid search, if the strict lexical pass returns zero results for a Spanish query against an English index, the pipeline prevents low-scoring vector noise from drowning out the results. Workaround: We recommend deploying separate monolingual indexes for multi-lingual catalogs.

---

### 6. Landscape + Two-Column Layout: Traps & Rules

A4 Landscape is excellent for wide diagrams and screenshots, but it is dangerous for prose.

#### The Traps:
*   **The "Where do I read next?" Trap:** If a wide diagram spans across columns, the reader does not know whether to read down the column or skip across the diagram.
*   **The Line-Length Trap:** A single column stretching across a landscape page is unreadable (over 150 characters per line).
*   **The Page-Overflow Trap:** If text flows naturally from one landscape page to the next, it breaks the visual alignment of the diagrams.

#### The Rules:
1.  **Strict Page-as-a-Spread Constraint:** Every page must be a self-contained unit of information. Text must never overflow to the next page. If you have too much text, edit the prose down or split the topic into a new page.
2.  **The 3-Column Grid System:** Divide your landscape page into a 3-column grid.
    *   *Layout A (Visual-Heavy):* Visual spans Columns 1 & 2. Prose occupies Column 3.
    *   *Layout B (Text-Heavy):* Visual occupies Column 1. Prose occupies Columns 2 & 3.
3.  **Optimal Line Length:** Keep your text columns between 50 to 60 characters wide to ensure high readability.

---

### 7. Winning the Search Architect's Trust

Search architects are highly skeptical of marketing claims. To win them over, you must include specific, technical details that marketing documents always omit:

1.  **The Exact RRF Formula:**
    Show the mathematical formula you use in the FastAPI application layer:
    $$RRF\_Score(d \in D) = \sum_{m \in M} \frac{1}{k + r_m(d)}$$
    *State clearly:* "We set $k = 60$. $M$ contains two models: Lexical (Solr edismax) and Dense Vector (E5-small). If a document does not appear in the top 100 results of a model, its rank $r_m(d)$ is treated as $\infty$."
2.  **Explain the Solr `rq` Rerank Bypass:**
    Explain the exact technical reason why RRF is calculated in the FastAPI layer:
    *"We bypass Solr's native `{!rerank}` query parser because Solr silently drops custom sort fields when the `rq` parameter is present. To support merchandising pins and boosts alongside vector search, we perform reciprocal rank fusion (RRF) in the FastAPI application layer."*
3.  **Document-Level Entitlements Implementation:**
    Do not just say "it is secure." Explain *how* it works:
    *"During retrieval, the user's entitlement tokens are appended as a filter query (`fq=entitlements:(token_a OR token_b)`) directly to the Solr query. This ensures document-level security is enforced at the index layer before scoring or reranking occurs."*

---

### 8. The Single Biggest Weakness in Your Plan

The single biggest weakness in your plan is **claiming to be an "Endeca Migration Instrument" while offering no High Availability (HA) and running a single Solr node.**

#### Why this is a critical issue:
Oracle Endeca was legendary for its rock-solid reliability. Its core search engine (the MDEX) was an in-memory, C++ process that routinely delivered sub-10ms query times with 99.999% uptime. 

If you tell an enterprise search architect that their multi-billion dollar e-commerce site will run on a **single Solr node with no replication and a 266ms latency profile**, they will reject the proposal immediately.

#### How to fix this in the document today:
You must reframe your "No HA" limitation. Explain that **high availability is managed at the application layer, not the database layer**:

```
                 [ Load Balancer ]
                         |
        +----------------+----------------+
        |                                 |
 [ App Node 1 ]                    [ App Node 2 ]
  - FastAPI                         - FastAPI
  - Solr 10 (Read-Only Replica)     - Solr 10 (Read-Only Replica)
        |                                 |
        +----------------+----------------+
                         |
               [ Postgres (Primary) ]
```

1.  **Stateless Search Nodes:** Explain that the search nodes (FastAPI + Solr) are completely stateless, read-only replicas.
2.  **Horizontal Scaling:** To scale query traffic or ensure high availability, the customer simply runs multiple instances of the stateless container behind a load balancer.
3.  **Active-Passive Indexing:** Show that indexing runs on a separate worker node writing to Postgres, which then streams updates to the read-only Solr instances. This eliminates the need for complex SolrCloud/ZooKeeper deployments.
