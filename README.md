# Anvi Search

**Sovereign In-VPC hybrid commerce search, cross-lingual retrieval, and self-explaining merchandising.** Anvi pairs Apache Solr 10 lexical + 384-d ONNX vector RRF fusion with a Wagtail Merchandiser Workbench — backed by PostgreSQL 17 as the single source of truth, running 100% inside your own VPC with zero per-query SaaS fees.

Whether you are launching a modern storefront, eliminating metered search clouds (Coveo, Algolia, Constructor), or migrating off legacy on-prem platforms (Oracle Endeca, DIY Solr/Elastic) without retraining merchandisers, every ranking decision and recall delta is measured rather than argued on faith.

*Anvi* — from Sanskrit **अन्वेषण** *anveshaṇa*: search, seeking, investigation.

> The Python package is `csearch` and stays that way. A brand is what customers
> read; a package name is what imports resolve. See [docs/BRANDING.md](docs/BRANDING.md).

---

## System Architecture & Visual Blueprints

![Anvi Search In-VPC System Topology](docs/product/diagrams/01-architecture.jpg)

![Anvi 11-Stage Deterministic Query Pipeline](docs/product/diagrams/03-pipeline.jpg)

![Measured Amazon ESCI Relevance Benchmark](docs/product/diagrams/06-measured.jpg)

| Blueprint | Engineering Scope |
|---|---|
| [01-architecture.jpg](docs/product/diagrams/01-architecture.jpg) | Zero-egress Customer VPC topology from upstream feeds to Storefront API & Wagtail Workbench |
| [02-migration-map.jpg](docs/product/diagrams/02-migration-map.jpg) | Portable merchandising mapping from Endeca, Coveo, and Algolia onto Anvi In-VPC |
| [03-pipeline.jpg](docs/product/diagrams/03-pipeline.jpg) | End-to-end 11-stage deterministic query pipeline (`parse` → `present`, ~51 ms hybrid p50) |
| [04-resolution.jpg](docs/product/diagrams/04-resolution.jpg) | Actionable depth-before-breadth page resolution walk (`absent` vs `draft` vs `renders`) |
| [05-ingestion.jpg](docs/product/diagrams/05-ingestion.jpg) | Multi-source claims assembly, hash-gated ONNX CPU enrichment, and blue/green verify-before-swap |
| [06-measured.jpg](docs/product/diagrams/06-measured.jpg) | Empirical Amazon ESCI nDCG@10 benchmark across 4,998 products & 5,482 human judgements |

---

## Start here

**[docs/OVERVIEW.md](docs/OVERVIEW.md)** — the whole system in one document: what it
is, how it works, what was measured, what is deployed, and what does not work.

| | |
|---|---|
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Diagrams, data flow, the 11-stage query pipeline |
| [SECURITY.md](docs/SECURITY.md) | Gap analysis and the seven items, all built |
| [HARDENING.md](docs/HARDENING.md) | The self-hosted customer's guide |
| [PRIVACY.md](docs/PRIVACY.md) | Behavioural data, consent, subject rights |
| [BRANDING.md](docs/BRANDING.md) | Why the package is not renamed |
| `CLAUDE.md` | Working hub — including every trap this repo has paid for |

## Run it

```bash
./ops/bin/start-dev.sh          # Postgres + Solr
./ops/bin/init-db.sh            # application schema  -- REQUIRED after every test run
./ops/bin/init-workbench.sh     # Django + Wagtail    -- REQUIRED after every test run
uv run pytest                   # 1,500+ automated tests
uv run uvicorn csearch.api.app:app --port 8080
```

The API, Next.js static commerce portal (`/`), and merchandiser workbench (`/workbench/`) run inside **one process**: the workbench is a Django/Wagtail app mounted at `/workbench/` inside the FastAPI application.

## The one rule everything follows

> **Postgres is the source of truth. Solr is a disposable projection.**

Any Solr collection can be rebuilt from Postgres — which is why reindex is
blue/green with verify-before-swap, and why behavioural events never enter Solr
(a rebuild would undo a GDPR erasure).
