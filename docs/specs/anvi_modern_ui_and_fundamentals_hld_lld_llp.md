# ANVI Search — ModernUI Next.js Frontend, PWA Shell & Engineering Fundamentals Alignment (HLD / LLD / LLP)

## 1. Requirement Summary & Gate 0 Clarity Matrix
- **Problem Statement**: ANVI Search (`saral-search`, live at `https://search.aarambhax.net`) has a rock-solid 11-stage Solr 10 + PostgreSQL + ONNX hybrid search core, but its customer-facing UI (`console.html`) is a 3,100-line hand-coded monolith with `0` responsive `@media` rules, two runtime JS bugs (`SyntaxError` in local `master` and `ReferenceError: updatePipelineStrip` in live prod), factual copy drift (`"SolrCloud 9"` instead of **Solr 10**, 7 stages instead of 11, fake hardcoded swatches), and 8 backend micro-standard findings in `src/csearch`.
- **Target Personas & Viewports**:
  - Enterprise Search Evaluators, Storefront Engineers, and Merchandisers across **Mobile PWA (`390x844`)**, **Tablet (`768x1024`)**, **Desktop (`1440x900`)**, and **Wide/Print (`1440px+` / A4)**.
- **Hard Invariants**:
  - **Postgres is the single source of truth; Solr 10 is a disposable projection.**
  - **Zero data exfiltration / Zero outbound CDN requests** (`test_no_outbound_requests` enforced — 100% self-hosted `.woff2` fonts & SVG assets, `NEXT_PUBLIC_API_URL=""` same-origin API calls).
  - **0% AI-invented CSS themes**: Cloned directly from human-designed `ModernUI/cruip-open-dark` + `MobilePwaAppShell.tsx` with root token customization (`globals.css`), `>= 12px` typography floor, `>= 44x44px` mobile touch targets, and 4 explicit view states (`LOADING`, `EMPTY`, `ERROR` + retry, `READY`).
  - **Single-process in-VPC deployment preserved**: Next.js static export (`output: 'export'`) is served directly by FastAPI (`csearch.api.app:app`) alongside `/workbench/` (Wagtail) and all REST/MCP endpoints on port `8097` behind Apache.

---

## 2. High-Level Design (HLD) & Architecture Diagram

### 2.1 Open-Source & `ModernUI` Reuse Decision (Gates 1 & 2)
- **UI Template (Gate 2)**:
  - **Hero, Spotlight Bento & Dark/Light Token System**: `ModernUI/cruip-open-dark` (Next.js 15 + React 19 + Tailwind CSS v4 + self-hosted `Nacelle` & `Inter`/`DM Mono` fonts + mouse-tracking `<Spotlight>` cards).
  - **Mobile Native-App PWA Shell (Knob 11)**: `ModernUI/MobilePwaAppShell.tsx` (compact auto-hiding top bar, swipe-to-dismiss `popover="manual"` off-canvas Hamburger Drawer with `100svh` & `inert`, and thumb-zone bottom 4-tab bar with `env(safe-area-inset-bottom)`).
- **Backend Reuse (Gate 1)**:
  - **Tier A/B**: FastAPI + Pydantic v2 + SQLAlchemy Core + PostgreSQL + Apache Solr 10 + ONNX Runtime (`multilingual-e5-small` + `ms-marco-MiniLM-L6-v2`) + Wagtail `/workbench/`.
  - **Tier C (Core IP)**: 11-stage capability-resolved query pipeline (`parse -> synonyms -> page -> rules -> retrieve -> rerank -> navigate -> attributes -> spell -> constraints -> present`), RRF fusion, DNE, ART, In-Journey Personalization, Extractive QA Smart Snippets, and Endeca migration parity.

### 2.2 System Component Flow (`flowchart LR`)

```mermaid
flowchart LR
    subgraph Client["ModernUI Next.js 15 + React 19 + PWA Shell (web/)"]
        Shell["MobilePwaAppShell + Header"]
        Views["OverviewView / ConsoleView / ArchitectureView (<=220L)"]
        Hooks["useAnviSearch / useHealthProbe (<=180L)"]
        SvcFE["search.service.ts (<=250L)"]
        Views --> Hooks --> SvcFE
    end

    subgraph FastAPI["FastAPI Single-Process Composition Root (:8097)"]
        StaticMount["Static Export + /static/fonts + /workbench (Wagtail)"]
        Routes["Thin Route Modules (api/routes/*.py)"]
        CapResolver["Capability Resolver + A/B ExperimentOrchestrator"]
        Pipeline["11-Stage Query Pipeline (csearch.query)"]
    end

    subgraph Storage["In-VPC Data & ONNX Runtime"]
        PG[("PostgreSQL 17\n(Source of Truth)")]
        Solr[("Apache Solr 10\n(BM25 + 384-d HNSW)")]
        ONNX["ONNX Runtime CPU\n(e5-small + MiniLM-L6)"]
    end

    SvcFE -- "Same-Origin /search, /suggest, /health" --> Routes
    Routes --> CapResolver --> Pipeline
    Pipeline --> Solr
    Pipeline --> ONNX
    Pipeline --> PG
```

---

## 3. Low-Level Design (LLD)

### 3.1 5-Layer Frontend & Backend File Map & Line Budgets

| Layer | Exact File Path | Max Lines | Responsibility |
| :--- | :--- | :--- | :--- |
| **FE Models & Enums** | `web/src/modules/search/models/search.model.ts` | `<= 150` | `AsyncViewStatus`, `SearchMatchMode`, `SortOption`, frozen TypeScript interfaces for `/search`, `/suggest`, `/health`, and 11-stage architecture specs |
| **FE Architecture Spec Data** | `web/src/modules/search/models/architecture.data.ts` | `<= 150` | Verified Solr 10 11-stage `SKELETON` metadata, 3 ingestion lanes, 8 workbench screens, and ESCI human-judged benchmarks (`0.527` BM25, `0.537` RRF, `0.569` Rerank) |
| **FE Repository / API Client** | `web/src/modules/search/repositories/search.repository.ts` | `<= 220` | Same-origin (`""`) fetch client for `POST /search`, `GET /suggest`, `GET /health`, `POST /events` with timeout & typed `SearchApiError` |
| **FE Service** | `web/src/modules/search/services/search.service.ts` | `<= 250` | Query payload builder, facet filter serializer, real hit attribute extractor (zero fake swatches), RRF stage timing formatter |
| **FE Hooks** | `web/src/modules/search/hooks/useAnviSearch.ts` | `<= 180` | 4-state search state machine (`IDLE`, `LOADING`, `EMPTY`, `ERROR`, `READY`), debounced typeahead, facets, pagination, health modal |
| **FE Views (`ModernUI`)** | `web/src/modules/search/views/OverviewHeroView.tsx`<br>`web/src/modules/search/views/SearchConsoleView.tsx`<br>`web/src/modules/search/views/PipelineStripView.tsx`<br>`web/src/modules/search/views/ProductResultsView.tsx`<br>`web/src/modules/search/views/ArchitectureSpecView.tsx` | `<= 220` each | Human-designed `cruip-open-dark` Spotlight cards + responsive 4-breakpoint grids + mobile filter drawer + 11-stage live telemetry waterfall + Smart Snippet banner |
| **FE App Shell & Page** | `web/src/components/pwa/MobilePwaAppShell.tsx`<br>`web/src/app/page.tsx` | `<= 220`<br>`<= 60` | Responsive desktop top nav + mobile bottom 4-tab bar + swipeable `popover="manual"` drawer |
| **BE Settings & Health** | `src/csearch/api/config.py`<br>`src/csearch/api/routes/health_routes.py` | `<= 150`<br>`<= 120` | Centralized `Settings` (including `capabilities_deployment` & `workbench_*`) + `/health`, `/health/live`, `/health/ready` |
| **BE Domain Route Modules** | `src/csearch/api/routes/search_routes.py`<br>`src/csearch/api/routes/merchandising_routes.py`<br>`src/csearch/api/routes/feed_routes.py`<br>`src/csearch/api/routes/agent_routes.py`<br>`src/csearch/api/app.py` | `<= 220` each | Cleanly extracted FastAPI routers wired in `create_app()` (`app.py <= 220L`) serving built `web/out` + `/static` + `/workbench` |

### 3.2 Request & Fail-Closed Sequence Diagram (`sequenceDiagram`)

```mermaid
sequenceDiagram
    autonumber
    actor Shopper as Evaluator / Shopper
    participant View as SearchConsoleView
    participant Hook as useAnviSearch
    participant Repo as SearchRepository
    participant API as FastAPI /search
    participant Pipe as 11-Stage Pipeline (Solr 10 + ONNX + PG)

    Shopper->>View: Enters query or taps Quick Prompt / Facet
    View->>Hook: executeSearch(query, filters, sort, semantic, rerank)
    Hook->>View: status = AsyncViewStatus.LOADING (renders Skeletons)
    Hook->>Repo: postSearch(SearchRequestDto)
    Repo->>API: POST /search (same-origin)
    API->>Pipe: capabilities(tenant) -> pipeline.run(ctx)
    alt Retrieval Succeeds
        Pipe-->>API: QueryContext (hits, refinements, smart_snippet, 11-stage diag)
        API-->>Repo: 200 OK SearchResponseDto
        Repo-->>Hook: Validated DTO
        Hook->>View: status = READY (or EMPTY if total == 0)
    else Network / 429 / 503 Failure
        API-->>Repo: HTTP 4xx/5xx detail
        Repo-->>Hook: throws SearchApiError(code, message)
        Hook->>View: status = ERROR (renders ErrorState + Retry button)
    end
```

### 3.3 View State Machine (`stateDiagram-v2`)

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> LOADING : searchSubmitted / demoTabOpened
    LOADING --> READY : hits.length > 0
    LOADING --> EMPTY : hits.length == 0
    LOADING --> ERROR : SearchApiError
    ERROR --> LOADING : onRetry()
    READY --> LOADING : facetChanged / pageChanged / querySubmitted
    EMPTY --> LOADING : clearFilters() / didYouMeanClicked
```

---

## 4. Low-Level Plan (LLP — Step-by-Step Execution Runbook)
1. **Step 1 (`RED` TDD Tests)**: Write `tests/api/test_anvi_ui_and_fundamentals.py` testing `/health/live`, `/health/ready`, `Settings` centralization, `PresentStage` JSON error handling, `ExperimentOrchestrator` (`experiment_engine.py`), and zero outbound URLs / zero `"SolrCloud 9"` drift. Confirm `RED`.
2. **Step 2 (`GREEN` Backend Fundamentals Alignment)**:
   - Centralize `CSEARCH_CAPABILITIES` in `Settings` (`src/csearch/api/config.py`).
   - Replace bare `except Exception:` in `present.py` (`json.JSONDecodeError, TypeError`) and `events/store.py` (`SQLAlchemyError`) with structured logging.
   - Rename/alias `ab_router.py` logic into `experiment_engine.py` (keeping backward-compatible re-export in `ab_router.py` `<= 40L` so all existing imports pass `run_code_review_gate.py` `<= 60L` cap).
   - Fix `ruff E501` in `src/csearch/index/solr.py:390` and clean `# placeholder` wording in `events/service.py:88`.
   - Split `src/csearch/api/app.py` (`1,176L`) into `src/csearch/api/routes/{health,search,merchandising,feed,agent}_routes.py` + `src/csearch/api/security.py`, keeping `create_app()` and `app` in `src/csearch/api/app.py` (`<= 220L`).
   - Fix `src/csearch/api/static/console.html` JS `SyntaxError`, `updatePipelineFlow` call, `"SolrCloud 10"`, and remove `console.html.bak`.
3. **Step 3 (`ModernUI` Next.js 15 + PWA Frontend in `web/`)**:
   - Scaffold `web/` from `/Users/ajayagrawal/Documents/projects/ModernUI/cruip-open-dark` (`output: "export"`, self-hosted `.woff2` fonts, zero Google Fonts outbound fetches).
   - Implement 5-layer `web/src/modules/search/` + `MobilePwaAppShell.tsx` across 4 responsive breakpoints (`390x844` mobile PWA with bottom tab bar, mobile facet drawer & `>=44px` touch targets, `768px` tablet, `1440x900` 3-column search console + 11-stage live pipeline waterfall + Smart Snippets + real product cards).
   - Build static export (`NEXT_PUBLIC_API_URL=""`) and serve from FastAPI root `/` (with `/legacy-console` fallback route if ever needed for comparison, and `/static/fonts`, `/workbench/`, `/docs`, `/search`, `/suggest`, `/health*` all coexisting cleanly).
4. **Step 4 (Verification Gates)**:
   - Run `uv run ruff check src/ tests/`, `run_code_review_gate.py src/csearch`, and `uv run pytest` (then restore dev DB/workbench via `./ops/bin/init-db.sh && ./ops/bin/init-workbench.sh`).
   - Start local `uvicorn` and verify Desktop (`1440x900`) and Mobile (`390x844`) screenshots + `0px` horizontal overflow via Playwright.
5. **Step 5 (Commit & Live Deployment to `search.aarambhax.net`)**:
   - Stage explicit files, commit cleanly, ship git bundle + built static export to `root@<SEARCH_HOST>:/opt/saral-search`, run `collectstatic`, restart `saral-search-api`, and verify live `https://search.aarambhax.net` via `/health/ready`, `/search` parity check, and live Playwright Desktop + Mobile screenshots.

---

## 5. Agile User Stories & Acceptance Criteria (`US-001`..`US-004`)

| Story ID | User Story | Target Files | Given-When-Then Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| **`US-001`** | **As a** platform operator, **I want** 3-tier health probes and 100% clean backend micro-standards, **so that** `src/csearch` passes automated gates with zero silent exceptions or config drift. | `src/csearch/api/config.py`<br>`src/csearch/api/routes/*.py`<br>`src/csearch/api/app.py` | - `test_given_running_api_when_health_live_called_then_returns_200_healthy`<br>- `test_given_healthy_dependencies_when_health_ready_called_then_returns_200_ready`<br>- `test_given_corrupt_display_json_when_present_stage_runs_then_logs_and_degrades_safely` |
| **`US-002`** | **As an** enterprise evaluator on Desktop (`1440x900`), **I want** a `ModernUI` flagship overview, 11-stage live pipeline visualizer, and Solr 10 architecture explorer, **so that** every claim matches the real measured engine. | `web/src/modules/search/views/OverviewHeroView.tsx`<br>`ArchitectureSpecView.tsx`<br>`PipelineStripView.tsx` | - `test_given_rendered_ui_when_scanned_then_makes_zero_outbound_requests`<br>- `test_given_rendered_ui_when_inspected_then_references_solr_10_and_all_11_pipeline_stages` |
| **`US-003`** | **As a** shopper or evaluator on Mobile (`390x844`), **I want** a native-feel PWA shell with bottom tabs, swipeable drawer, mobile facet sheet, and `>=44px` controls, **so that** search works effortlessly with zero horizontal overflow. | `web/src/components/pwa/MobilePwaAppShell.tsx`<br>`SearchConsoleView.tsx`<br>`ProductResultsView.tsx` | - Verified via Playwright `390x844`: `scrollWidth <= clientWidth`, `>=44px` touch targets, `>=16px` search input (zero iOS zoom), and all 4 states (`LOADING`, `EMPTY`, `ERROR`, `READY`). |
| **`US-004`** | **As a** stakeholder visiting `https://search.aarambhax.net`, **I want** the latest Phase 2/3 backend engines (DNE, A/B router, ART, Smart Snippets) and the new `ModernUI` frontend live in production, **so that** the public demo works end-to-end. | `/opt/saral-search` on `<SEARCH_HOST>` | - Live `https://search.aarambhax.net/health/ready` returns `200`, `POST /search` returns `85` ceiling fan hits with 11-stage `diag`, and live Playwright Desktop & Mobile screenshots pass visual inspection. |
