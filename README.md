# Anvi Search — Sovereign In-VPC Hybrid Commerce Search & Explainable Merchandising

[![CI](https://github.com/Aaarambha-X-lab/saral-search/actions/workflows/ci.yml/badge.svg)](https://github.com/Aaarambha-X-lab/saral-search/actions/workflows/ci.yml) [![Security & SBOM](https://github.com/Aaarambha-X-lab/saral-search/actions/workflows/security.yml/badge.svg)](https://github.com/Aaarambha-X-lab/saral-search/actions/workflows/security.yml)

**Live Interactive Showroom:** [https://search.aarambhax.net](https://search.aarambhax.net) · **License:** [Free for Demo & Evaluation / Commercial License Required for Production](LICENSE)

**Anvi Search** (from Sanskrit **अन्वेषण** *anveshaṇa*: search, seeking, investigation) is a self-hosted, **In-VPC hybrid e-commerce search, cross-lingual vector retrieval, and explainable merchandising platform** built on **Apache Solr 10.0 (Lucene 10.3)**, **PostgreSQL 17**, **local CPU ONNX Runtime**, and a mounted **Wagtail Merchandiser Workbench**.

Rented SaaS search clouds (Algolia, Coveo, Constructor) send every shopper query outside your network and charge metered per-query fees; legacy on-prem platforms (Oracle Endeca, aging DIY Solr/Elasticsearch setups) trap merchandising teams in brittle keyword rules. **Anvi Search runs 100% inside your own cloud VPC with zero outbound network egress**, fusing lexical BM25 precision with 384-d multilingual semantic vectors while explaining every single ranking decision.

> **Package Naming Note:** Customer-facing product branding is **Anvi Search**; the internal Python package is `csearch` and stays that way so imports remain stable. See [docs/BRANDING.md](docs/BRANDING.md).

---

## Licensing: Free for Demo & Evaluation · Commercial License Required for Production

Anvi Search is published as **Source-Available Software** under the **[Anvi Search Source-Available Evaluation & Commercial License](LICENSE)**:

- **Permitted Free Use (Demo, PoC & Benchmarking):** Anyone may clone this repository, inspect the full architecture, run the 1,500+ automated test suite, and run Anvi Search locally or in a non-production sandbox to evaluate search quality, replay sample queries, or demonstrate capabilities.
- **Commercial & Production Use (Paid License Required):** You **may not** run Anvi Search (or derivative works) in production, serve live customer/storefront traffic, use it in internal commercial operations, or offer it as a hosted/managed/consulting service without a signed **Commercial License Agreement** and cryptographically signed `CSEARCH_LICENSE_KEY` from **AarambhaX Lab**.

### Offline Cryptographic License Attestation (Zero Phone-Home)

Because Anvi Search guarantees **0 bytes of outbound telemetry** inside a customer's VPC, it **never phones home** to a license server. Instead, commercial installations verify an offline **RSA-2048 signed token** (`CSEARCH_LICENSE_KEY`) via [src/csearch/auth/licensing.py](src/csearch/auth/licensing.py):

- Without `CSEARCH_LICENSE_KEY`, the server runs in `demo-evaluation` mode and stamps every HTTP response with `X-Anvi-License-Mode: demo-evaluation` (visible at `GET /license`, `GET /health`, and `GET /architecture`).
- With a valid signed commercial token, the server verifies the signature and expiry offline using AarambhaX Lab's public modulus and attests `edition: "commercial"` along with the licensed organization (`licensee`) and `license_id` (`X-Anvi-License-Id`).

To request a Commercial License for production deployment, multi-node HA, or enterprise support, open a licensing inquiry via [GitHub Issues](https://github.com/Aaarambha-X-lab/saral-search/issues) or visit [https://search.aarambhax.net](https://search.aarambhax.net).

---

## What Makes Anvi Search Different

1. **Hybrid BM25 + 384-d ONNX Vector Retrieval (`+0.035 nDCG@10` Measured on Amazon ESCI)**
   Fuses Apache Solr 10 `edismax` lexical retrieval, local CPU `multilingual-e5-small` 384-dimensional HNSW vector search via Reciprocal Rank Fusion (`RRF, k=60`), exact SKU/ASIN/GTIN `copyField` matching, and opt-in `ms-marco-MiniLM-L6-v2` cross-encoder reranking—with **zero GPU required**.
2. **Cross-Lingual Intent & Extractive Smart QA Snippets**
   Matches regional and Spanish shopper queries (e.g., `"ventilador de techo"`) directly to English catalog SKUs and answers natural-language product questions inline (`"how quiet is a bathroom exhaust fan?"`).
3. **11-Stage Deterministic & Self-Explaining Pipeline**
   Every response returns an explicit `diag` waterfall across all 11 ordered stages (`1. parse → 2. synonyms → 3. page → 4. rules → 5. retrieve → 6. rerank → 7. navigate → 8. attributes → 9. spell → 10. constraints → 11. present`). Merchandiser pins (`elevate_ids`) are locked so neural reranking never overrides campaign placements.
4. **Mounted Wagtail Merchandiser Workbench (`/workbench/`) in One Process**
   Merchandisers author boosts, buries, pins, synonyms, facets, and date-triggered landing pages inside the same FastAPI ASGI process—with an atomic PostgreSQL `audit_log` written in the same transaction as every rule change.
5. **PostgreSQL 17 Source of Truth → Disposable Blue/Green Solr 10 Projection**
   Multi-source claims (`PIM`, `ERP`, `WMS`, `DAM`) assemble deterministically in PostgreSQL 17 (`POST /feed/{domain}`), high-frequency price/stock updates patch Solr `DocValues` in place (`POST /price/{domain}`), and full reindexes build a shadow Solr collection and **verify document/recall gates before atomically swapping the live alias**.
6. **Portable Migration From Coveo, Algolia, Constructor, Elastic & Oracle Endeca**
   Preserves familiar merchandising concepts (pages, depth-before-breadth triggers, layout zones/cartridges, guided navigation, Dynamic Navigation Experience [DNE], boost/bury/pin rules, and B2B entitlement filters) so teams migrate without losing years of merchandising logic.

---

## System Architecture & Measured Benchmarks

![Anvi Search In-VPC System Topology](docs/product/diagrams/01-architecture.jpg)

![Anvi 11-Stage Deterministic Query Pipeline](docs/product/diagrams/03-pipeline.jpg)

![Measured Amazon ESCI Relevance Benchmark](docs/product/diagrams/06-measured.jpg)

### Empirical Amazon ESCI Benchmark (4,998 Real Products · 5,482 Human Judgements)

| Retrieval Configuration | `nDCG@10` | `Recall@50` | Engineering Finding |
|---|---|---|---|
| Dense Vector Only (`multilingual-e5-small` 384-d) | `0.492` | `0.575` | `0` zero-result queries; rescues cross-lingual & natural-language intent |
| Lexical BM25 Only (`all_partial` default) | `0.527` | `0.494` | Strong exact keyword, brand, and SKU baseline |
| **Hybrid RRF Fusion (`BM25 + 384-d Vector`)** | **`0.537`** | **`0.645`** | Wins on both metrics because lexical and vector fail on different queries |
| **Hybrid RRF + CPU ONNX Cross-Encoder (`rerank=true`)** | **`0.569`** | **`0.645`** | **`+0.035 nDCG@10`** (`3x` the fusion gain, opt-in per request on 4 CPU cores) |

### Full Engineering Blueprint Suite

| Blueprint | Scope |
|---|---|
| [01-architecture.jpg](docs/product/diagrams/01-architecture.jpg) | Zero-egress Customer VPC topology from upstream feeds to Storefront API & Wagtail Workbench |
| [02-migration-map.jpg](docs/product/diagrams/02-migration-map.jpg) | Portable merchandising mapping from Endeca, Coveo, and Algolia onto Anvi In-VPC |
| [03-pipeline.jpg](docs/product/diagrams/03-pipeline.jpg) | End-to-end 11-stage deterministic query pipeline (`parse` → `present`, ~51 ms hybrid p50) |
| [04-resolution.jpg](docs/product/diagrams/04-resolution.jpg) | Actionable depth-before-breadth page resolution walk (`absent` vs `draft` vs `renders`) |
| [05-ingestion.jpg](docs/product/diagrams/05-ingestion.jpg) | Multi-source claims assembly, hash-gated ONNX CPU enrichment, and blue/green verify-before-swap |
| [06-measured.jpg](docs/product/diagrams/06-measured.jpg) | Empirical Amazon ESCI `nDCG@10` benchmark across 4,998 products & 5,482 human judgements |

---

## How Google & Search Engines Crawl and Index Anvi Search

People discover Anvi Search on Google through **two coordinated crawl surfaces**:

1. **Public GitHub Repository Indexing (`github.com/Aaarambha-X-lab/saral-search`)**
   - Because this repository is public, Googlebot directly crawls this `README.md`, repository topics (`ecommerce-search`, `hybrid-search`, `apache-solr`, `vector-search`, `onnx`, `merchandising`, `endeca`, `coveo-alternative`, `in-vpc`), and the documentation under [docs/](docs/OVERVIEW.md).
2. **Live Web Portal & Structured SEO Metadata (`https://search.aarambhax.net`)**
   - **Pre-Rendered Static HTML (`Next.js Static Export`)**: `GET /` serves pre-rendered semantic HTML (`<h1>`, `<h2>`, comparison matrices, and architectural copy) immediately in the initial HTTP payload—without requiring Googlebot to execute client-side JavaScript first.
   - **Crawler Policy (`GET /robots.txt`)**: Explicitly allows search engine crawlers on public product/documentation routes (`Allow: /`) while protecting operational and privacy endpoints (`Disallow: /workbench/`, `Disallow: /admin/`, `Disallow: /privacy/`).
   - **XML Sitemap (`GET /sitemap.xml`)**: Publishes canonical URLs (`https://search.aarambhax.net/` and `/docs`) for Google Search Console submission and automatic crawler discovery.
   - **Rich Results & Social Cards (`Schema.org JSON-LD` + `OpenGraph`)**: `web/app/layout.tsx` embeds `application/ld+json` (`@type: "SoftwareApplication"`), canonical link tags, and OpenGraph/Twitter summary cards so Google Search, LinkedIn, and X render structured previews.
   - **Google Search Console Verification (1-Minute Operator Step)**: In Google Search Console, add property `https://search.aarambhax.net` and submit `https://search.aarambhax.net/sitemap.xml` under **Sitemaps** to trigger immediate indexing.

---

## Quickstart — Run Locally in Under 2 Minutes (Demo & Evaluation)

### Option A · Zero-Dependency Docker Compose (Linux, macOS, Windows)

Boots PostgreSQL 17, Apache Solr 10.0, builds the Warm-Paper Next.js showroom, seeds 18 multi-source bilingual showcase products + merchandising rules/pages/synonyms, and starts the single-process API + Wagtail Workbench:

```bash
docker compose up --build
```

### Option B · Local Native Setup (`make demo`)

```bash
cp .env.example .env
make demo                       # Installs deps, builds web UI, initializes PG17 + Solr 10 & seeds instant bilingual demo catalog
make serve                      # Starts FastAPI + Next.js Showroom + Wagtail Workbench on :8080
```

Open:
- **Search Showroom:** `http://localhost:8080/`
- **Wagtail Merchandiser Workbench:** `http://localhost:8080/workbench/` *(demo login: `demo` / `demo-anvi-2026`)*
- **OpenAPI Specification:** `http://localhost:8080/docs`
- **Offline License Attestation:** `http://localhost:8080/license`

### Verify Migration Coverage From Algolia, Coveo, or Endeca

```bash
uv run python tools/migration_coverage.py --vendor algolia --rules rules.json --synonyms synonyms.json
uv run python tools/migration_coverage.py --vendor coveo   --pipeline qpl.json
uv run python tools/migration_coverage.py --vendor endeca  --dimensions dimensions.xml --thesaurus thesaurus.xml
```

### Run the Full 1,500+ Automated Verification Suite

```bash
make lint                       # Ruff + architectural style checks
make test                       # Live Postgres 17 + Solr 10 suite (auto-restores dev schema afterwards)
make sbom                       # CycloneDX 1.6 runtime SBOM + pip-audit CVE scan
```

---

## Documentation Hub

- **[docs/QUERY_PIPELINES.md](docs/QUERY_PIPELINES.md)** — Exact specification of all 6 retrieval & ranking pipelines (Normal Lexical vs. 2-Branch Hybrid RRF vs. Cross-Encoder Neural Rerank vs. Typeahead `/suggest` vs. Category Browse vs. Agentic MCP & Structural Recommendations).
- **[docs/INDEXING_PIPELINES.md](docs/INDEXING_PIPELINES.md)** — Exact specification of all 4 indexing lanes (Lane A 12-step multi-source fragment assembly, Lane B in-place `docValues` fast-lane partial updates, Lane C zero-boundary bundle updates, and Lane D blue/green quarantined reindexing).
- **[docs/ROADMAP.md](docs/ROADMAP.md)** — Official v1.1 → v2.0 engineering roadmap: Storefront multi-select faceting, Kafka 3-lane partial indexing (Solr 10 + OpenSearch 3), dual-engine `OpenSearch3Adapter`, Coveo-class Automatic Relevance Tuning (ART v2 + DNE + ITD), and complete Merchandiser Workbench solutioning.
- **[docs/OVERVIEW.md](docs/OVERVIEW.md)** — Complete engineering overview: architecture, measured benchmarks, capabilities, and trade-offs.
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — Module boundaries, AST-enforced hexagonal layering, and the 11-stage query lifecycle.
- **[docs/SECURITY.md](docs/SECURITY.md)** — Scoped API credentials (`sk_live_...`), atomic audit log, CycloneDX SBOM, and threat model.
- **[docs/HARDENING.md](docs/HARDENING.md)** — Production In-VPC hardening checklist for self-hosted deployments.
- **[docs/PRIVACY.md](docs/PRIVACY.md)** — Consent-gated behavioral events, HMAC-SHA256 pseudonymization, and GDPR/DPDP export & erasure (`/privacy/export`, `/privacy/erase`).
- **[LICENSE](LICENSE) & [NOTICE](NOTICE)** — Demo/evaluation grant and commercial licensing terms.

## Core Architectural Invariant

> **PostgreSQL 17 is the single source of truth. Apache Solr 10 is a disposable projection.**

Any Solr collection can be rebuilt cleanly from PostgreSQL via blue/green `verify-before-swap` reindexing—and behavioral events never enter Solr so a reindex can never undo a GDPR/DPDP subject erasure.
