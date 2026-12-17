# Defect RCA & TDD Report: ANVI Search UI & Backend Engineering Fundamentals (`DEF-ANVI-001..005`)

## 1. Root Cause Analysis (RCA) & Defect Inventory

| Defect ID | Symptom | Affected Layer & File (Exact Lines) | Root Cause | Why Existing Tests Missed It |
| :--- | :--- | :--- | :--- | :--- |
| **`DEF-ANVI-001`** | Entire `<script>` block fails to parse in local `master` (`SyntaxError: missing ) after argument list`) — zero buttons, tabs, or searches work. | `src/csearch/api/static/console.html` (`L2801`, `L2838`, `L2884`) | Commit `d6e2f0a` replaced `box.innerHTML = \`...\`;` with `setStaticHtml(box, \`...` and dropped the closing `)` before `;` in three functions (`renderFlowInspector`, `renderLaneInspector`, `renderWorkbenchScreen`). | `tests/workbench/test_design_system.py` scans `console.html` only for outbound URLs and `@font-face` files — no JS syntax (`node --check`) or Playwright runtime test existed. |
| **`DEF-ANVI-002`** | Live `https://search.aarambhax.net/#console` crashes mid-search (`ReferenceError: updatePipelineStrip is not defined`), leaving header stuck on `"Executing hybrid retrieval... 0.0ms"` and skipping pagination & Did-You-Mean. | `src/csearch/api/static/console.html` (`L1860` vs `L2709`) | `run()` calls `updatePipelineStrip(currentDiagData, elapsed, d.total)` at `L2709`, whereas the defined function at `L1860` is `updatePipelineFlow(d, diag, elapsed, q)`. | Backend `/search` tests test FastAPI JSON directly without executing client JS in a headless browser. |
| **`DEF-ANVI-003`** | Mobile viewport (`390x844`) overflows horizontally, clips header tabs (`7` buttons in 1 nowrap row) and SEARCH button, crushes 3-column search grid (`290px 1fr 310px`), and renders sub-12px (`9px–11px`) text & `12x12px` swatches. | `src/csearch/api/static/console.html` (`L1-L886`, `0` `@media` rules) | Hand-coded 3,100-line AI HTML/CSS monolith built without `ModernUI` human-designed templates, responsive breakpoints, or `MobilePwaAppShell.tsx`. | Zero Playwright `390x844` mobile overflow/touch-target assertions. |
| **`DEF-ANVI-004`** | Factual & domain truth drift in UI: claims `"SolrCloud 9"` (system runs **Solr 10.0.0**), shows 7 pipeline cards instead of the 11-stage `SKELETON`, and injects fake hardcoded color swatches & `"🟢 In Stock"` on every card. | `src/csearch/api/static/console.html` (`L926`, `L1021-1023`, `L1148-1183`, `L2483-2525`) | Copy and mock UI arrays were hardcoded in `console.html` instead of reading live `/architecture` & document fields. | No UI contract test cross-checked rendered stages/attributes against `csearch.capability.declare.SKELETON` and real hit payloads. |
| **`DEF-ANVI-005`** | `run_code_review_gate.py` & `ruff` report violations in `src/csearch`: swallowed `except Exception: pass` (`present.py:107`, `events/store.py:124`), scattered `os.environ` (`deps.py:234`, `app.py:1142`), `_router.py` naming cap (`ab_router.py`), `# placeholder` comment (`events/service.py:88`), `ruff E501` (`solr.py:390`), and oversized `api/app.py` (`1,176L`). | `src/csearch/query/stages/present.py`, `src/csearch/events/store.py`, `src/csearch/events/service.py`, `src/csearch/api/deps.py`, `src/csearch/api/config.py`, `src/csearch/api/app.py`, `src/csearch/index/solr.py`, `src/csearch/query/ab_router.py` | Code added prior to running `run_code_review_gate.py` and `cicd-deployment-guardian` pre-commit checks. | CI gate script was not wired into test verification. |

## 2. Blast-Radius Audit
- Checked all `.html` and `.js` files across `src/csearch/api/static/` and `src/csearch/workbench/static/`:
  - `workbench/static/workbench/editor.js` has valid JS syntax.
  - `api/static/console.html.bak` is a leftover backup file (`923L`) that violates clean-repo hygiene and will be removed.
  - Checked all `tests/` for references to `console.html`, `ab_router.py`, and `api/app.py` (`tests/workbench/test_design_system.py`, `tests/api/test_isolation_boundary.py`, `tests/query/test_ab_router.py`) so every architectural invariant test remains 100% intact.

## 3. Strangler-Fig & TDD Execution Plan (`RED -> GREEN -> REFACTOR`)
1. **Strangler-Fig Extraction**:
   - Replace the 3,100-line hand-coded UI monolith with a clean **ModernUI Next.js 15 + React 19 + TypeScript + Tailwind v4** frontend in `web/` cloned from `ModernUI/cruip-open-dark` + `MobilePwaAppShell.tsx` (`static export` served seamlessly by FastAPI in one process, zero outbound requests, self-hosted fonts).
   - Extract route groups out of `src/csearch/api/app.py` (`1,176L`) into clean domain route modules under `src/csearch/api/routes/` while keeping `create_app()` and `app` in `csearch.api.app` so `uvicorn csearch.api.app:app` and all 1,457+ existing tests work unchanged.
2. **`RED` Failing Tests First**:
   - Write `tests/api/test_anvi_ui_and_fundamentals.py` with `test_given_<state>_when_<action>_then_<outcome>` tests asserting:
     - Zero JS syntax errors in static scripts & zero `SolrCloud 9` factual drift
     - `/health/live` and `/health/ready` 3-tier probes return structured status
     - `PresentStage` handles malformed `display_min_s` JSON specifically (`json.JSONDecodeError`) with structured logging instead of bare `except Exception: pass`
     - `Settings.capabilities_deployment` centralizes `CSEARCH_CAPABILITIES` instead of scattered `os.environ` in `deps.py`
3. **`GREEN` & `REFACTOR`**:
   - Fix all backend violations until `run_code_review_gate.py src/csearch` reports **`0 findings`** and `ruff check src/` reports **`0 errors`**.
   - Build `web/` (`NEXT_PUBLIC_API_URL="" npm run build`) and verify Desktop (`1440x900`) and Mobile (`390x844`) via Playwright screenshots (`0px` horizontal overflow).
