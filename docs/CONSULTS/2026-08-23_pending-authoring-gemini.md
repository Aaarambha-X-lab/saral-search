# Gemini consult — pending-authoring-gemini

**Model:** `gemini-3.7-flash` · **finishReason:** `STOP` · **35,626 chars** · 2026-08-23

> ⚠️ An LLM consult is an OPINION, not evidence. The last one got three of four claims about this codebase wrong — including one whose proposed fix would have emptied every catalogue. Verify every claim against the code before acting on it.

---

### Epistemic Bounds & Verification Ledger

| Item | Status | Basis / Verification Source |
|---|---|---|
| Module layering & 19-package layout | **KNOW** | Declared in Part B architecture specification. Enforced via `tests/test_layering.py`. |
| ONNX / e5-small / ms-marco-MiniLM-L6 envelope | **KNOW** | Measured on target hardware VPS3 (4 cores, 15 GB RAM, no GPU): Embedder 29.4 docs/s, Cross-encoder 112ms $\to$ 266ms. |
| Ranking baselines ($n\text{DCG}@10$ on 5,482 human judgements) | **KNOW** | Lexical only: 0.527, Vector only: 0.492, RRF Fusion: 0.537, RRF + Cross-encoder: 0.569. |
| In-process Wagtail mount | **KNOW** | Mounted directly inside FastAPI at `/workbench` on the same ASGI process and port. |
| Customer CMS topologies | **INFER** | Enterprise Endeca migrations (SAP Commerce/Hybris, Adobe Experience Manager, Bloomreach, Commercetools) almost universally maintain an external master CMS. Wagtail inside Anvi acts strictly as an experience layout orchestrator unless operating in headless isolation. |
| PII Redaction / Ledger architecture | **KNOW** | `subject_ledger` maps via `HMAC(pepper, tenant ‖ raw)` to internal random UUID; `events` & `query_impressions` partition by month; PII redaction zero false-positive over 26,416 queries. |

---

### Part 1: The Four Open Authoring Surface Questions

#### 1. The `content_id` Dilemma: Inline Payload vs. Wagtail Page Pointer

```
                  ┌────────────────────────────────────────┐
                  │          Storefront Client             │
                  └──────────────────┬─────────────────────┘
                                     │
                        GET /experience?nav_state=...
                                     │
                  ┌──────────────────▼─────────────────────┐
                  │      Anvi Experience Engine (FastAPI)  │
                  └──────┬──────────────────────────┬──────┘
    MODE A: INLINE       │                          │  MODE B: EXTERNAL CMS
   (Zero-dep payload)    │                          │ (Enterprise decoupled)
┌────────────────────────▼───┐          ┌───────────▼────────────────┐
│  Widget: Inline Rich Text  │          │  Widget: CMS Reference     │
│  - body_html: "<p>...</p>" │          │  - external_cms_id: "hero" │
│  - cta_url: "/sale"        │          │  - fallback_inline: {...}  │
└────────────────────────────┘          └───────────┬────────────────┘
                                                    │
                                        ┌───────────▼────────────────┐
                                        │ Customer Master CMS (AEM/  │
                                        │ Contentful/Sanity/Strapi)  │
                                        └────────────────────────────┘
```

##### The Decision
Implement a **Tagged Union (Hybrid-Discriminated) Content Schema** where `inline` is the default concrete payload, and `external_ref` is a first-class alternative with mandatory inline fallback. Do **NOT** bind the production runtime response to internal Wagtail page IDs (`wagtailcore_page.id`).

##### Why
1. **Target Persona Reality**: Retailers migrating from Endeca (SAP Commerce/Hybris, AEM, Bloomreach) already have a headless CMS or DAM. If Anvi forces them to author copy inside Wagtail, Anvi creates a duplicate content silo that content teams will reject on Day 1.
2. **Failure Semantics**: Storing a raw internal Wagtail Foreign Key means unpublishing or re-creating a page in Wagtail produces an unresolvable dangling ID at search runtime, resulting in either a `500 Internal Server Error` or a silently stripped widget.
3. **Storefront Decoupling**: Storefronts consume search responses via JSON APIs. An inline contract provides immediate rendering payloads; an external reference contract provides the foreign content key (e.g., Contentful entry ID, AEM path) so the storefront's native frontend renderer fetches from its own CMS.

##### Concrete Pydantic Schema (`experience/models.py`)

```python
from typing import Annotated, Literal, Union
from pydantic import BaseModel, Field, HttpUrl

class InlineBannerPayload(BaseModel):
    kind: Literal["inline"] = "inline"
    title: str = Field(..., max_length=120)
    subtitle: str | None = Field(None, max_length=255)
    image_url: HttpUrl
    alt_text: str = Field(..., max_length=100)
    target_url: str = Field(..., max_length=500)

class ExternalCMSBannerPayload(BaseModel):
    kind: Literal["external_ref"] = "external_ref"
    cms_source: str = Field(..., description="e.g. contentful, aem, sanity")
    external_content_id: str = Field(..., max_length=255)
    fallback: InlineBannerPayload | None = None

class BannerWidget(BaseModel):
    slot: str = Field(..., max_length=64)
    content: Annotated[
        Union[InlineBannerPayload, ExternalCMSBannerPayload],
        Field(discriminator="kind")
    ]
```

##### Reversibility Cost
Low to Moderate. Migrating an `inline` payload to support `external_ref` is purely additive. Migrating a system coupled to Wagtail `content_id` FKs out to headless CMS references requires schema migrations across Postgres JSON fields and breaking contract changes for storefront consumers.

---

#### 2. S1 Resolution Diagnostics: Distinguishing "Missing" from "Inactive / Date-Filtered"

##### The Problem
When the storefront calls the Experience API, receiving an empty widget array (`{"widgets": []}`) collapses two distinct domain states:
* **State A (No match)**: No rule or dynamic landing page targets this `(page_type, nav_state, profile)`.
* **State B (Matched but suppressed)**: A page targets the state, but failed status checks (`status != 'active'`), date range gates (`now < effective_from` or `now > effective_to`), or capability gates.

Merchandisers cannot triage production without knowing which state occurred.

##### The Solution
Introduce an explicit `DiagnosticResolution` block in the engine response, exposed unconditionally in development/staging and gated behind the `admin` API scope in production. Update the HTTP response envelope from returning a naked array to a structured payload.

##### API Contract Specification

```json
{
  "page": {
    "page_type": "category",
    "nav_state": "cat:appliances/fans",
    "widgets": [],
    "applied_rules": []
  },
  "_diagnostic": {
    "resolution_status": "MATCHED_INACTIVE",
    "evaluated_candidates": 3,
    "matched_candidate_id": "exp_01J9H2XZ...",
    "rejection_reason": "DATE_OUT_OF_RANGE",
    "rejection_detail": {
      "effective_from": "2026-09-01T00:00:00Z",
      "effective_to": "2026-09-07T23:59:59Z",
      "engine_time_utc": "2026-08-22T14:30:00Z"
    }
  }
}
```

##### Status Enum (`experience/models.py`)
```python
from enum import Enum

class ResolutionStatus(str, Enum):
    NO_MATCH = "NO_MATCH"
    MATCHED_ACTIVE = "MATCHED_ACTIVE"
    MATCHED_INACTIVE = "MATCHED_INACTIVE"
    MATCHED_DRAFT = "MATCHED_DRAFT"
    CAPABILITY_DISABLED = "CAPABILITY_DISABLED"
```

##### Reversibility Cost
Low. Adding diagnostic metadata to the response root is backward-compatible if storefronts deserialize page payloads from `response["page"]`.

---

#### 3. Product Picker Integrity: Live Index vs. Deindexed SKUs

```
+-----------------------------------------------------------------------------+
|                          PRODUCT PICKER LIFECYCLE                           |
+-----------------------------------------------------------------------------+
 1. Merchandiser searches LIVE index -> Selects SKU_1001 (In Stock, Indexed)
 2. Merchandiser pins SKU_1001 to "cat:fans" -> Page published to Postgres
 3. Product Feed Ingestion (Overnight) -> SKU_1001 drops out (Discontinued)
 4. Query Pipeline Execution:
    Retrieval Stage:
      - Raw Solr Retrieval finds [SKU_2002, SKU_3003, SKU_4004]
      - Pinned Rule injects [SKU_1001] at Rank 1
    Attributes Stage (Hydration & Guarding):
      - Query Postgres `fragments` for SKU_1001, SKU_2002, SKU_3003, SKU_4004
      - SKU_1001 NOT FOUND in active catalog projection
      - Filter SKU_1001 -> Emit dropped pin telemetry metric
    Presentation Stage:
      - Render [SKU_2002, SKU_3003, SKU_4004] safely to shopper
+-----------------------------------------------------------------------------+
```

##### The Decision
**Runtime Filtering with Hydration Guard + Feed Verification Sweep.** 
* Do **NOT** block publish validation exclusively, because catalogue feeds mutate asynchronously after publication.
* Do **NOT** let pinned IDs bypass existence checks at search time.

##### The Mechanism
1. **Workbench Search Time**: Merchandiser searches the live Solr index to locate products.
2. **Publish Time (Soft Warning)**: Validate all pinned IDs against Postgres `fragments`. If an ID is missing or flagged inactive, display a non-blocking UI alert: `SKU_1001 is currently inactive in catalog feed. Pinning will only take effect if the SKU is active at query time.`
3. **Query Pipeline Execution (`query/stages/attributes.py`)**: When the rules stage injects pinned doc IDs, the downstream `attributes` stage must hydrate doc metadata from Postgres. Any pinned doc ID that cannot be hydrated or is marked `status != 'active'` is discarded from the result list.
4. **Telemetry**: Emit an internal counter `pinned_product_missing_total{tenant, sku}` so merchandisers can see dead pins on the Query Health dashboard.

##### Reversibility Cost
Zero. Enforcing catalogue integrity at the hydration stage (`query/stages/attributes.py`) is mandatory to prevent ghost products from reaching storefront clients.

---

#### 4. The Segment List (`profile`): Dynamic Ledger with Strict Precedence

##### The Problem
The storefront passes an arbitrary string in the `profile` parameter (e.g., `vip_gold`, `b2b_wholesale`). Merchandisers configuring rules in Wagtail need a bounded dropdown list, not an error-prone raw text field.

##### The Contract & Architecture
Do **not** block on an external commerce platform sync API. Implement a **Two-Tier Segment Registry** inside `registry/segments.py`:
1. **Static / Explicit Tier**: Admin/Merchandiser defines recognized segments via API or Workbench UI.
2. **Discovered Tier (Self-Populating Ledger)**: Ingestion captures distinct values seen in incoming search telemetry (via `query_log` / `query_impressions`) into `segment_ledger` under a `discovered` state. Merchandisers can promote discovered segments to `curated` with human-readable labels.

```
                  ┌────────────────────────────────────────┐
                  │        Storefront Query Request        │
                  │        (?q=shoes&profile=tier_1)       │
                  └──────────────────┬─────────────────────┘
                                     │
                        Inspect Profile Parameter
                                     │
                  ┌──────────────────▼─────────────────────┐
                  │       registry/segments.py Ledger      │
                  ├────────────────────────────────────────┤
                  │ [X] tier_1 (Curated, UI Label: Gold)   │
                  │ [!] b2b_net30 (Discovered from traffic)│
                  └────────────────────────────────────────┘
```

##### Database Schema (`fragments/migrations/000X_segment_ledger.sql`)
```sql
CREATE TABLE segment_ledger (
    tenant_id VARCHAR(64) NOT NULL,
    segment_key VARCHAR(64) NOT NULL,
    display_name VARCHAR(128) NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'discovered', -- 'discovered' | 'curated' | 'archived'
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, segment_key)
);
CREATE INDEX idx_segment_ledger_tenant_status ON segment_ledger(tenant_id, status);
```

##### Workbench UI Dropdown Contract
* Active Options: All `curated` segments + all `discovered` segments seen in the past 30 days.
* Fallback: Merchandiser can type a custom segment key directly, which instantly registers it as `curated`.

##### Reversibility Cost
Low. The table is lightweight, append-mostly, and isolated within the `registry` domain.

---

### Part 2: Configuration Safety & Rollback Architecture (R29–R32)

#### (a) Priority Triage: Why Rollback is a P0 Blocker for Customer 1

##### Counter-Argument (Why one might defer to P2)
"Customer 1 will have small catalogs and few rules. If they make a mistake, they can manually edit the rule back in the Workbench UI. We should focus on cross-lingual search and baseline latency."

##### The Principal Call: **P0 Must-Have**
**Rollback is not a luxury feature; it is an adoption prerequisite.** 
Enterprise merchandisers migrating from Endeca live in fear of breaking production search during high-traffic trading windows (e.g., Black Friday, flash sales). If a merchandiser creates a faulty rule (e.g., an accidental boost rule with a syntax flaw or a boost-to-top pin that drops top-selling products), they need an instant, deterministic **one-click "Panic Switch"**. 

If the rollback requires manually untangling five Wagtail edits while conversion crashes, Anvi will lose the customer during the pilot phase.

---

#### (b) Minimum Viable R29 + R30: Why `audit_log` is the Wrong Shape

```
WRONG SHAPE: Event Stream Reconstruction (Replaying audit log diffs)
┌──────────────┐   ┌──────────────┐   ┌──────────────┐
│ Audit Row 1  ├──>│ Audit Row 2  ├──>│ Audit Row 3  ├──> State Reconstruction
│ (Field diff) │   │ (Field diff) │   │ (Field diff) │    (Fragile, O(N) replay)
└──────────────┘   └──────────────┘   └──────────────┘

CORRECT SHAPE: Pointer-Based Immutable Snapshots (R29/R30)
┌─────────────────────────────────────────────────────────────┐
│                       TENANT POINTER                        │
│             active_manifest_id: "mnf_v002"                  │
└──────────────────────────────┬──────────────────────────────┘
                               │ (Atomic pointer update)
                ┌──────────────┴──────────────┐
                ▼                             ▼
┌──────────────────────────────┐ ┌──────────────────────────────┐
│  MANIFEST: mnf_v001 (STABLE) │ │  MANIFEST: mnf_v002 (ACTIVE) │
├──────────────────────────────┤ ├──────────────────────────────┤
│ rules_snapshot_id: "rs_001"  │ │ rules_snapshot_id: "rs_002"  │
│ exp_snapshot_id:   "es_001"  │ │ exp_snapshot_id:   "es_002"  │
│ syn_snapshot_id:   "ss_001"  │ │ syn_snapshot_id:   "ss_001"  │
└──────────────────────────────┘ └──────────────────────────────┘
```

##### Why `audit_log` Cannot Serve as the Rollback Substrate
The existing `audit_log` records transactional diffs (`action=UPDATE, table=rules, changes={...}`). Reconstructing previous state by replaying inverted audit diffs is fragile:
* DDL changes or column updates break delta replay algorithms.
* Foreign keys, cascading constraints, and multi-entity relational integrity cannot be reliably inverted without building an entire Event Sourcing engine.
* Rollback latency is $O(N)$ operations over diff history.

##### The Minimum Viable Design: Pointer-Based Manifest Snapshots
We create two tables in Postgres: `config_manifests` and `config_pointers`.

1. **Snapshots**: Every publish event serializes the tenant’s complete merchandising state (Rules, Synonyms, Experience Landing Pages) into an immutable JSON blob stored in `config_manifests`.
2. **Pointer**: `config_pointers` stores a single row per tenant indicating `active_manifest_id`.
3. **Rollback Operation**: `POST /admin/config/rollback` updates `config_pointers.active_manifest_id` to the designated historical `manifest_id` in a single ACID transaction ($O(1)$ query).

##### Schema (`fragments/migrations/000Y_config_revisions.sql`)
```sql
CREATE TABLE config_manifests (
    tenant_id VARCHAR(64) NOT NULL,
    manifest_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by VARCHAR(128) NOT NULL,
    description TEXT NOT NULL,
    payload_hash VARCHAR(64) NOT NULL,
    payload JSONB NOT NULL,
    PRIMARY KEY (tenant_id, manifest_id)
);

CREATE TABLE config_pointers (
    tenant_id VARCHAR(64) NOT NULL PRIMARY KEY,
    active_manifest_id VARCHAR(64) NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_by VARCHAR(128) NOT NULL,
    FOREIGN KEY (tenant_id, active_manifest_id) REFERENCES config_manifests(tenant_id, manifest_id)
);
```

---

#### (c) R32 Merchandising Bundle Portability Across Environments

##### The Problem
Exporting merchandising configurations from Staging to Production will fail if rules hardcode internal database identifiers:
* Internal Primary Keys (`rule_id = 42`, `page_id = 108`).
* Solr internal doc IDs or database PKs (`doc_id = 998811`).
* Category IDs or segment keys that differ between environments.

##### Portability Architecture
A portable configuration bundle must use **Canonical External Identifiers**:

```
+-----------------------------------------------------------------------------+
|                     PORTABLE CONFIGURATION BUNDLE (JSON)                    |
+-----------------------------------------------------------------------------+
| - bundle_version: "1.0"                                                     |
| - source_tenant: "tenant_dev"                                               |
| - exported_at: "2026-08-22T12:00:00Z"                                      |
| - entities:                                                                 |
|     synonyms: [...]                                                         |
|     rules:                                                                  |
|       - rule_key: "boost-summer-running"                                    |
|         trigger: {"query": "running shoes"}                                 |
|         actions:                                                            |
|           - type: "pin_to_top"                                              |
|             canonical_sku: "NIKE-AIR-ZOOM-01" <--- NOT internal Postgres ID |
|     experiences:                                                            |
|       - experience_key: "cat-running-hero"                                  |
|         nav_state: "category:running/shoes"  <--- Canonical Nav Path        |
+-----------------------------------------------------------------------------+
```

##### Import Validation Phase Engine (`feed/importer.py`)
When importing a bundle into a target environment, the engine performs a dry-run validation pass before writing anything:

```
                  ┌────────────────────────────────────────┐
                  │    Import Merchandising Bundle JSON    │
                  └──────────────────┬─────────────────────┘
                                     │
                        Phase 1: Structure & Schema Check
                                     │
                  ┌──────────────────▼─────────────────────┐
                  │ Phase 2: Entity Reference Resolution   │
                  ├────────────────────────────────────────┤
                  │ 1. Validate canonical_skus exist in PG │
                  │ 2. Validate category paths exist in NAV│
                  │ 3. Validate profiles exist in REGISTRY │
                  └──────────────────┬─────────────────────┘
                                     │
                     ┌───────────────┴───────────────┐
                     ▼                               ▼
             [Errors Found]                   [All Resolved]
             Return Dry-Run Report            Write new config_manifest
             (Missing SKUs, invalid nav)      Update pointer atomically
```

If dangling references exist, the import returns HTTP 422 with a structured report:
```json
{
  "status": "VALIDATION_FAILED",
  "missing_entities": {
    "skus": ["NIKE-AIR-ZOOM-01", "ADIDAS-UB-22"],
    "categories": ["category:unknown/trail"]
  },
  "resolution_options": [
    "FORCE_STRIP_MISSING_PINS",
    "ABORT"
  ]
}
```

---

#### (d) Pre-Activation Diff & Preview (`?preview_revision=`)

##### How Preview Evaluates
The resolution pipeline (`workbench/resolution.py`) already takes `(page_type, nav_state, profile)`. We extend the context argument to accept an optional `manifest_id`:

1. Merchandiser visits `/workbench/preview?nav_state=cat:fans&preview_revision=mnf_v003_draft`.
2. The runtime engine resolves the pipeline state against `config_manifests[manifest_id]` instead of the active pointer from `config_pointers`.
3. Read-only preview queries execute live Solr retrievals using the candidate rules snapshot without persisting any changes.

##### Structural Diff Contract (`workbench/diff.py`)
Before activating a candidate revision, the Merchandiser UI fetches the structural diff between `active_manifest_id` and `target_manifest_id`:

```json
{
  "source_manifest": "mnf_v001",
  "target_manifest": "mnf_v002",
  "diff_summary": {
    "rules_added": 1,
    "rules_modified": 2,
    "rules_deleted": 0,
    "experiences_modified": 1
  },
  "changes": [
    {
      "entity_type": "rule",
      "entity_key": "boost-fans",
      "change_type": "MODIFIED",
      "diff": {
        "actions": {
          "old": [{"type": "boost", "factor": 1.5, "field": "brand:Hunter"}],
          "new": [{"type": "boost", "factor": 3.0, "field": "brand:Hunter"}]
        }
      }
    }
  ]
}
```

---

### Part 3: Step-by-Step Implementation Plan

```
================================================================================
GANTT / EXECUTION TIMELINE
================================================================================
Phase 1: Authoring & Diagnostic Surface
  Day 1: [Task 1] Tagged union widget schemas (Inline vs CMS)
  Day 2: [Task 2] S1 Diagnostic resolution engine & API envelope
  Day 3: [Task 3] Hydration guard for deindexed product pins
  Day 4: [Task 4] Discovered & curated segment ledger

Phase 2: Immutable Revisions & Pointer Rollback
  Day 5: [Task 5] Manifest snapshot & atomic pointer storage
  Day 6: [Task 6] One-call rollback API endpoint & CLI
  Day 7: [Task 7] Preview by revision parameter integration

Phase 3: Portability & Diff Tooling
  Day 8: [Task 8] Bundle export serializer with canonical SKUs
  Day 9: [Task 9] Bundle import dry-run validation engine
  Day 10: [Task 10] Structural revision diff calculation engine
================================================================================
```

---

#### Phase 1: Authoring Core & Diagnostic Surface

##### Task 1: Implement Tagged Union Content Schemas for Widgets
* **File**: `experience/models.py`
* **Changes**: Define `InlineBannerPayload`, `ExternalCMSBannerPayload`, and update `BannerWidget` / `RichTextWidget` with discriminated unions.
* **Test**: `tests/experience/test_widget_schemas.py`
* **Test Name**: `test_banner_widget_discriminates_inline_and_external_cms_payloads`

```python
# tests/experience/test_widget_schemas.py
import pytest
from pydantic import ValidationError
from experience.models import BannerWidget, InlineBannerPayload, ExternalCMSBannerPayload

def test_banner_widget_discriminates_inline_and_external_cms_payloads():
    # Valid Inline
    inline_raw = {
        "slot": "hero_top",
        "content": {
            "kind": "inline",
            "title": "Summer Fan Sale",
            "image_url": "https://cdn.example.com/fan.jpg",
            "alt_text": "Ceiling Fan",
            "target_url": "/cat/fans"
        }
    }
    w1 = BannerWidget.model_validate(inline_raw)
    assert isinstance(w1.content, InlineBannerPayload)
    assert w1.content.title == "Summer Fan Sale"

    # Valid External Reference
    ext_raw = {
        "slot": "hero_top",
        "content": {
            "kind": "external_ref",
            "cms_source": "contentful",
            "external_content_id": "entry_9981a",
            "fallback": None
        }
    }
    w2 = BannerWidget.model_validate(ext_raw)
    assert isinstance(w2.content, ExternalCMSBannerPayload)
    assert w2.content.cms_source == "contentful"

    # Invalid Discriminator
    with pytest.raises(ValidationError):
        BannerWidget.model_validate({
            "slot": "hero_top",
            "content": {"kind": "invalid_kind"}
        })
```

---

##### Task 2: Diagnostic Resolution Envelope in S1 Experience Pipeline
* **File**: `experience/engine.py`, `api/routes/experience.py`
* **Changes**: Update experience resolution to return `DiagnosticResolution` and accurately classify `NO_MATCH`, `MATCHED_ACTIVE`, `MATCHED_INACTIVE`, and `MATCHED_DRAFT`.
* **Test**: `tests/experience/test_resolution_diagnostics.py`
* **Test Name**: `test_resolution_distinguishes_nonexistent_from_date_inactive_page`

```python
# tests/experience/test_resolution_diagnostics.py
from datetime import datetime, timezone, timedelta
import pytest
from experience.engine import resolve_experience
from experience.models import ExperiencePage, ResolutionStatus

@pytest.mark.asyncio
async def test_resolution_distinguishes_nonexistent_from_date_inactive_page(db_session, tenant_id):
    now = datetime.now(timezone.utc)
    
    # 1. Seed inactive future page
    future_page = ExperiencePage(
        tenant_id=tenant_id,
        experience_key="future_fans",
        page_type="category",
        nav_state="cat:appliances/fans",
        status="active",
        effective_from=now + timedelta(days=2),
        effective_to=now + timedelta(days=5),
        widgets=[]
    )
    await db_session.save_page(future_page)

    # Query for future page state
    res_inactive = await resolve_experience(
        db_session, tenant_id=tenant_id, page_type="category", nav_state="cat:appliances/fans", current_time=now
    )
    assert res_inactive.diagnostic.resolution_status == ResolutionStatus.MATCHED_INACTIVE
    assert res_inactive.diagnostic.rejection_reason == "DATE_OUT_OF_RANGE"
    assert len(res_inactive.page.widgets) == 0

    # Query for non-existent page state
    res_nonexistent = await resolve_experience(
        db_session, tenant_id=tenant_id, page_type="category", nav_state="cat:unknown/none", current_time=now
    )
    assert res_nonexistent.diagnostic.resolution_status == ResolutionStatus.NO_MATCH
    assert res_nonexistent.diagnostic.rejection_reason is None
```

---

##### Task 3: Hydration Guard for Deindexed Product Pins
* **File**: `query/stages/attributes.py`
* **Changes**: Ensure pinned documents missing from Postgres catalog hydration are silently pruned from rendering and tracked via telemetry metrics.
* **Test**: `tests/query/test_pin_hydration_guard.py`
* **Test Name**: `test_attributes_stage_filters_out_deindexed_pinned_sku`

```python
# tests/query/test_pin_hydration_guard.py
import pytest
from query.pipeline import PipelineContext
from query.stages.attributes import AttributesHydrationStage
from model.document import SearchHit

@pytest.mark.asyncio
async def test_attributes_stage_filters_out_deindexed_pinned_sku(db_session, tenant_id):
    stage = AttributesHydrationStage(db_session)
    
    # Context has SKU_ACTIVE and SKU_DISCONTINUED (pinned by merchandiser)
    ctx = PipelineContext(tenant_id=tenant_id, query_str="fan")
    ctx.hits = [
        SearchHit(doc_id="SKU_DISCONTINUED", score=999.0, is_pinned=True),
        SearchHit(doc_id="SKU_ACTIVE", score=10.0, is_pinned=False)
    ]
    
    # DB contains SKU_ACTIVE only
    await db_session.execute(
        "INSERT INTO fragments (tenant_id, doc_id, payload, is_active) VALUES (:t, :d, :p, :a)",
        {"t": tenant_id, "d": "SKU_ACTIVE", "p": '{"title": "Active Fan"}', "a": True}
    )
    await db_session.commit()

    await stage.execute(ctx)

    # Pinned discontinued doc must be dropped
    assert len(ctx.hits) == 1
    assert ctx.hits[0].doc_id == "SKU_ACTIVE"
    assert ctx.dropped_pins == ["SKU_DISCONTINUED"]
```

---

##### Task 4: Segment Registry Discovery & Curation Ledger
* **File**: `registry/segments.py`
* **Changes**: Implement ledger tracking for shopper segments with auto-discovery and manual promotion.
* **Test**: `tests/registry/test_segment_ledger.py`
* **Test Name**: `test_segment_discovery_and_curation_lifecycle`

```python
# tests/registry/test_segment_ledger.py
import pytest
from registry.segments import SegmentRegistry

@pytest.mark.asyncio
async def test_segment_discovery_and_curation_lifecycle(db_session, tenant_id):
    registry = SegmentRegistry(db_session)

    # 1. Storefront emits query with unknown segment
    await registry.record_observed_segment(tenant_id=tenant_id, segment_key="tier_platinum")

    discovered = await registry.list_segments(tenant_id=tenant_id, status="discovered")
    assert any(s.segment_key == "tier_platinum" for s in discovered)

    # 2. Merchandiser promotes to curated
    await registry.curate_segment(
        tenant_id=tenant_id, segment_key="tier_platinum", display_name="Platinum VIP Customers"
    )

    curated = await registry.list_segments(tenant_id=tenant_id, status="curated")
    assert len(curated) == 1
    assert curated[0].display_name == "Platinum VIP Customers"
```

---

#### Phase 2: Configuration Snapshots & One-Call Rollback

##### Task 5: Manifest Snapshot Creation & Storage
* **File**: `rules/manifest.py`, `fragments/migrations/000Y_config_revisions.sql`
* **Changes**: Serialize complete merchandising state into immutable JSON in `config_manifests`.
* **Test**: `tests/rules/test_manifest_storage.py`
* **Test Name**: `test_create_manifest_produces_immutable_hash_snapshot`

```python
# tests/rules/test_manifest_storage.py
import pytest
from rules.manifest import ManifestManager

@pytest.mark.asyncio
async def test_create_manifest_produces_immutable_hash_snapshot(db_session, tenant_id):
    manager = ManifestManager(db_session)

    manifest_id = await manager.snapshot_tenant_configuration(
        tenant_id=tenant_id,
        created_by="user@example.com",
        description="Updated summer boost rules"
    )

    manifest = await manager.get_manifest(tenant_id=tenant_id, manifest_id=manifest_id)
    assert manifest is not None
    assert manifest.created_by == "user@example.com"
    assert "rules" in manifest.payload
    assert "synonyms" in manifest.payload
    assert "experiences" in manifest.payload
    assert len(manifest.payload_hash) == 64  # SHA-256
```

---

##### Task 6: One-Call Rollback Endpoint
* **File**: `api/routes/config.py`, `rules/manifest.py`
* **Changes**: Implement atomic rollback pointer swap endpoint (`POST /admin/config/rollback`).
* **Test**: `tests/api/test_rollback_api.py`
* **Test Name**: `test_atomic_rollback_to_prior_manifest`

```python
# tests/api/test_rollback_api.py
import pytest
from httpx import AsyncClient

@pytest.mark.asyncio
async def test_atomic_rollback_to_prior_manifest(async_client: AsyncClient, admin_api_key: str, db_session, tenant_id):
    headers = {"Authorization": f"Bearer {admin_api_key}"}

    # 1. Create Manifest 1 (Baseline)
    r1 = await async_client.post("/admin/config/manifests", headers=headers, json={"description": "v1"})
    m1_id = r1.json()["manifest_id"]

    # 2. Create Manifest 2 (Faulty)
    r2 = await async_client.post("/admin/config/manifests", headers=headers, json={"description": "v2"})
    m2_id = r2.json()["manifest_id"]

    # Pointing to m2
    await async_client.post("/admin/config/pointer", headers=headers, json={"manifest_id": m2_id})

    # 3. Trigger One-Call Rollback to m1
    rb_res = await async_client.post("/admin/config/rollback", headers=headers, json={"target_manifest_id": m1_id})
    assert rb_res.status_code == 200
    assert rb_res.json()["active_manifest_id"] == m1_id

    # Verify pointer in DB
    active_ptr = await async_client.get("/admin/config/pointer", headers=headers)
    assert active_ptr.json()["active_manifest_id"] == m1_id
```

---

##### Task 7: Query Pipeline Revision Override (`?preview_revision=`)
* **File**: `query/pipeline.py`, `rules/engine.py`
* **Changes**: Allow `preview_revision` parameter to override active manifest loading during pipeline execution when authenticated.
* **Test**: `tests/query/test_revision_preview.py`
* **Test Name**: `test_pipeline_preview_revision_overrides_active_rules`

```python
# tests/query/test_revision_preview.py
import pytest
from query.pipeline import QueryPipeline

@pytest.mark.asyncio
async def test_pipeline_preview_revision_overrides_active_rules(db_session, tenant_id):
    pipeline = QueryPipeline(db_session)

    # Execute with preview revision override
    res = await pipeline.execute(
        tenant_id=tenant_id,
        query_str="fan",
        preview_revision="mnf_draft_preview_123"
    )

    assert res.applied_manifest_id == "mnf_draft_preview_123"
```

---

#### Phase 3: Portability Bundles & Pre-Activation Diffing

##### Task 8: Portable Bundle Serializer
* **File**: `feed/bundle_exporter.py`
* **Changes**: Serialize tenant rules, experiences, and synonyms replacing internal PKs with canonical external SKUs and nav paths.
* **Test**: `tests/feed/test_bundle_exporter.py`
* **Test Name**: `test_bundle_export_maps_to_canonical_skus`

```python
# tests/feed/test_bundle_exporter.py
import pytest
from feed.bundle_exporter import export_tenant_bundle

@pytest.mark.asyncio
async def test_bundle_export_maps_to_canonical_skus(db_session, tenant_id):
    bundle = await export_tenant_bundle(db_session, tenant_id=tenant_id)

    assert "bundle_version" in bundle
    assert "rules" in bundle
    for rule in bundle["rules"]:
        assert "internal_id" not in rule
        if "pinned_products" in rule:
            for pin in rule["pinned_products"]:
                assert "canonical_sku" in pin
                assert "db_row_id" not in pin
```

---

##### Task 9: Portable Bundle Import with Dry-Run Reference Validation
* **File**: `feed/bundle_importer.py`
* **Changes**: Implement dry-run import verification checking catalog SKUs, categories, and segments before manifest creation.
* **Test**: `tests/feed/test_bundle_importer.py`
* **Test Name**: `test_bundle_import_dry_run_catches_dangling_skus`

```python
# tests/feed/test_bundle_importer.py
import pytest
from feed.bundle_importer import import_tenant_bundle

@pytest.mark.asyncio
async def test_bundle_import_dry_run_catches_dangling_skus(db_session, tenant_id):
    bad_bundle = {
        "bundle_version": "1.0",
        "rules": [
            {
                "rule_key": "boost-missing",
                "pinned_skus": ["SKU_DOES_NOT_EXIST_999"]
            }
        ],
        "experiences": [],
        "synonyms": []
    }

    # Dry run mode
    report = await import_tenant_bundle(
        db_session, tenant_id=tenant_id, bundle=bad_bundle, dry_run=True
    )

    assert report.is_valid is False
    assert "SKU_DOES_NOT_EXIST_999" in report.missing_skus
```

---

##### Task 10: Structural Manifest Diff Engine
* **File**: `workbench/diff.py`
* **Changes**: Compute deep object differences between any two `config_manifests`.
* **Test**: `tests/workbench/test_manifest_diff.py`
* **Test Name**: `test_structural_diff_between_manifest_revisions`

```python
# tests/workbench/test_manifest_diff.py
import pytest
from workbench.diff import calculate_manifest_diff

def test_structural_diff_between_manifest_revisions():
    m1 = {
        "rules": [{"rule_key": "r1", "boost": 1.0}],
        "synonyms": [{"mapping": "fan => ventilator"}]
    }
    m2 = {
        "rules": [{"rule_key": "r1", "boost": 2.5}],
        "synonyms": []
    }

    diff = calculate_manifest_diff(m1, m2)

    assert diff.rules_modified[0]["rule_key"] == "r1"
    assert diff.rules_modified[0]["diff"]["boost"]["old"] == 1.0
    assert diff.rules_modified[0]["diff"]["boost"]["new"] == 2.5
    assert len(diff.synonyms_deleted) == 1
```
