# Capability framework — Gemini consult

**Model:** `gemini-3.7-flash` · **finishReason:** `STOP` · **23,304 chars** · 2026-08-18

---

### PRODUCT ARCHITECTURE

#### 1. Missing Capabilities as Separable Units
Your capability list is missing four foundational units that enterprise buyers (and Endeca refugees) expect:

1. **`analytics_export` (Data & Compliance)**: Decoupled from `signals`. In enterprise commerce, the ingestion of telemetry is distinct from the scheduled batch egress to snowflake/BigQuery/S3. If an enterprise cannot export raw search events with tokenized impressions for offline attribution, they will not deploy.
2. **`catalog_versioning` (Ingestion & Blue/Green Core Swap)**: In Endeca, this was `EAC` (Endeca Application Controller) baseline updates vs. delta updates. Index alias swapping, index generation tracking, and instant rollback of a corrupt feed must be an addressable capability.
3. **`redirects` (Merchandising Core)**: Explicit URL redirects (e.g., query "help", "returns", or "contact" redirects straight to a CMS page rather than running Solr retrieval). Bundling this inside `rules` or `cms` is an antipattern; redirects are evaluated *before* the search pipeline runs to bypass retrieval entirely and save compute.
4. **`facets_curation` (Guided Navigation Overrides)**: Endeca's core differentiator was dynamic facet ordering, facet suppression, and merchandising dimensions (e.g., promote "Brand" above "Price" only when category is "Apparel"). Your `nav/` module handles dynamic facet counting, but merchandising dynamic navigation ordering is distinct from static schema registry or product-level boost rules.

---

#### 2. Pipeline Order Rigidity vs. Coveo-Style Statement Order
**The Skeleton Model is correct.** Do not build arbitrary statement graphs or user-authored QPL engines.

* **Where rigidity hurts you:** The only valid commercial case where rigid ordering fails is **multi-pass query rewrites**—specifically, when a rule or synonym injects a structured category filter that should alter how spellcheck or page triggers operate downstream (e.g., rule converts query "nike" into brand constraint `brand:Nike` and blanks out the text term, making downstream spellcheck redundant or corrupt).
* **The Minimum Relaxation:** Implement **Slot Execution Conditions (Predicates)** rather than arbitrary ordering. Core owns the fixed skeleton, but each stage slot declares an explicit `run_if(context) -> bool` predicate.
  ```
  parse -> [redirects] -> [synonyms] -> [page] -> [rules] -> retrieve 
        -> [rerank] -> navigate -> attributes -> [spell] -> constraints 
        -> [personalize] -> present
  ```
  If `rules` produces a high-confidence exact category binding, it sets `context.skip_spell = True`. The `spell` slot evaluates `run_if: not context.skip_spell`. Core enforces topology; stages mutate execution context flags.

---

#### 3. Routing Granularity: Per-Tenant vs. Per-Pipeline
**Stay Per-Tenant for Phase 1, but key the internal execution by `PipelineKey(tenant_id, profile)`.**

* **The Trap:** Coveo requires fine-grained pipeline condition routing because they are a multi-tenant SaaS serving disparate departments (Support, Commerce, Intranet) within one organization. You are building an **on-prem/single-tenant-first Endeca replacement**.
* **Survival Path:** Define your pipeline resolution interface as:
  ```python
  def resolve_pipeline(tenant_id: str, profile: str = "default") -> ResolvedPipeline
  ```
  In Phase 1, `profile` defaults to `"default"` (backed by the single tenant config).
* **The Migration to Per-Pipeline:** In Phase 2, `profile` can be selected by an incoming header or search parameter (`search_profile: "b2b_wholesale"`). The underlying data model will simply use a composite key `(tenant_id, profile)` on your capability/config tables. Structuring the internal signatures this way costs nothing today and eliminates any migration hurdle later.

---

#### 4. Gate Resolution and The Fourth Gate
The proposed three gates (`deployment` $\cap$ `tenant` $\cap$ `runtime`) are clean, but you are missing the **Operational Safety Gate**.

* **The Fourth Gate: `budget_or_health` (Circuit Breaker / Load Shedding Gate).**
  On a 4-core VPS running cross-encoders on CPU, an influx of requests will cause catastrophic queuing. If system load exceeds threshold (e.g., CPU > 85% or p95 retrieval latency > 400ms over the last 60s), expensive capabilities (`rerank`, `semantic`) must **autonomously trip to unavailable**.

```
Effective Capabilities = Deployment (Env) 
                       ∩ Tenant (DB) 
                       ∩ Runtime (Static Probes) 
                       ∩ Health (Dynamic Circuit Breaker)
```

* **Conflict Resolution & Logging:**
  * Evaluation is deterministic, evaluated top-down:
    1. `Deployment`: Disabled at deployment $\rightarrow$ Code inactive.
    2. `Tenant`: Disabled for tenant $\rightarrow$ Entitlement boundary.
    3. `Runtime`: Model file missing $\rightarrow$ System misconfiguration.
    4. `Health`: Circuit broken $\rightarrow$ Transient degradation.
  * Conflicts are logged as structured warning events at resolution time (cached for 60 seconds to avoid logging storms):
    ```json
    {
      "event": "capability_suppressed",
      "capability": "rerank",
      "tenant": "tenant_a",
      "requested": true,
      "gate_failed": "health",
      "detail": "cpu_utilization_exceeds_threshold (89% > 85%)"
    }
    ```

---

#### 5. Change Management for a Solo Founder
Do not build complex A/B testing infrastructure yet. Implement **Append-Only Config Snapshots with Pointer Activation**.

```
Postgres:
  tenant_config_revisions (revision_id, tenant_id, config_json, created_at, created_by)
  tenant_config_active    (tenant_id, active_revision_id, rollback_revision_id, updated_at)
```

1. Every config mutation (enabling/disabling capabilities, editing rules/synonyms) writes a new immutable `revision_id`.
2. Activation updates `active_revision_id` and shifts the previous active pointer to `rollback_revision_id`.
3. Provide an instant, one-line rollback command/API:
   `POST /admin/rollback` $\rightarrow$ atomically swaps `active_revision_id` with `rollback_revision_id`.
4. **No staging environment needed:** Merchandisers test changes by appending `?preview_revision=<revision_id>` to the search endpoint. The pipeline resolves that specific revision without changing production traffic.

---

#### 6. Missing Product Surfaces
To survive enterprise procurement and operational lifecycles, you need three explicit surfaces:

1. **Config Export/Import (`Bundle` CLI/API):**
   * Real enterprises require moving configuration from `Dev` $\rightarrow$ `UAT` $\rightarrow$ `Prod`.
   * You need `GET /admin/bundle` (dumps all active rules, synonyms, pages, and capability declarations to a deterministic, sorted, canonical JSON file) and `POST /admin/bundle` (validates schema, writes a new inactive revision, and applies it atomically).
2. **First-Run Verification CLI (`csearch doctor`):**
   * A single CLI command that executes before the service accepts traffic. It probes DB migrations, checks Solr connectivity and schema match, verifies ONNX runtime execution on the CPU, and computes the MD5 checksums of required embedding models.
3. **Product Expiry / Availability Reaper:**
   * You noted: `effective_from / effective_to are POPULATED ON PRODUCTS AND ENFORCED BY NOTHING`.
   * This is a hard retail failure. In commerce search, showing an expired deal or out-of-season SKU breaks compliance and merchandising guarantees. Core must inject default filter constraints:
     `fq=effective_from:[* TO NOW] AND effective_to:[NOW TO *]` into every retrieval execution unless explicitly overridden by an admin preview mode.

---

#### 7. Evaluation of `GET /architecture`
* **Verdict:** As a vanity dashboard, it is useless. As a **Machine-Readable Machine State Attestation**, it is an indispensable sales and audit tool.
* **What it must contain to pass SOC 2 / Enterprise Procurement:**
  * **Static Layer Verification:** A cryptographically signed manifest of the current code hash, schema migration version, and active capability graph.
  * **Active Pipeline Topology:** An ordered array of the active pipeline slots, the concrete class handling each slot, and the exact timeout/circuit-breaker configuration for each.
  * **Data Isolation Assertion:** Proof of tenant boundary implementation (e.g., `"isolation_mode": "logical_per_tenant_filter"`, `"audit_atomic": true`).
  * **Model Provenance:** For `semantic` and `rerank`: exact model name, parameter size, quant format (e.g., `e5-small-qint8_onnx`), local SHA-256 hash, and execution provider (`CPUExecutionProvider`).

```json
{
  "engine": "Anvi/csearch",
  "version": "0.14.0",
  "commit": "8f3b12a",
  "pipeline_topology": [
    {"slot": "parse", "provider": "csearch.query.parse.DefaultParser"},
    {"slot": "synonyms", "provider": "csearch.rules.SynonymExpander", "status": "active"},
    {"slot": "retrieve", "provider": "csearch.index.solr.SolrAdapter", "mode": "hybrid_rrf"},
    {"slot": "rerank", "provider": "csearch.enrich.rerank.CrossEncoder", "status": "active", "model_sha256": "e3b0c442..."}
  ],
  "gates": {
    "deployment": ["cms", "rules", "semantic", "rerank"],
    "tenant": ["cms", "rules", "semantic", "rerank"],
    "runtime": {"models_loaded": true, "pepper_set": false}
  }
}
```

---

### SECURITY & ADVERSARIAL REVIEW

#### 8. New Attack Surface Created by Capability Gating
1. **Dynamic Execution Deserialization / Injection:** If capability resolution dynamically loads classes by string name from the database (`tenant_capability`), an attacker with DB write access achieves Remote Code Execution (RCE). *Mitigation:* Capabilities must be an immutable, hardcoded Python `Enum`/Registry. The database may only store a boolean flag pointing to a pre-compiled enum key.
2. **Denial of Service via Heavy Slot Activation:** A compromised low-privilege tenant key could enable `semantic` + `rerank` on all queries, generating a CPU-bound denial of service that starves other tenants on a shared single-node VPS.
3. **Cache-Poisoning Across Capabilities:** If the response cache or query parsing cache is keyed by `(tenant_id, query_str)` without including `hash(effective_capabilities)`, a request executed with minimal capabilities can poison the cache for a subsequent request that has `personalize` or `rules` enabled.

---

#### 9. Error Codes, Information Leakage, and Endpoint Exposure
* **The HTTP Status Code Policy:**
  * **Disabled at Deployment or Tenant level $\rightarrow$ `404 Not Found`.** Never `501 Not Implemented`. Returning `501` informs an attacker that the software contains the endpoint/feature, confirming the underlying codebase and tech stack. Returning `404` completely hides the capability's existence on that deployment/tenant.
  * **Runtime Probe Failure (e.g., missing model on enabled feature) $\rightarrow$ `503 Service Unavailable`** with an internal log, not a stack trace.
* **Information Exposure on `GET /capabilities` and `GET /architecture`:**
  * **Unauthenticated caller:** `401 Unauthorized` (zero data exposed).
  * **Authenticated `search` scope:** Receives ONLY an array of active feature names: `{"capabilities": ["cms", "rules"]}`.
  * **Authenticated `admin` scope:** Receives the full gate resolution object, diagnostics, and unavailable reasons.

---

#### 10. `tenant_capability` Privilege Model and Escalation
* **Who may write:** NO API ENDPOINT may write `tenant_capability` in standard runtime.
* **Default choice:** It is modified **only via local CLI** (`csearch-admin tenant enable-capability <id> <cap>`) or an isolated system admin control plane utilizing a dedicated database connection string.
* **Runtime Escalation Prevention:**
  * If you expose this via the API for multi-tenant management:
    * It requires a dedicated, non-delegable scope: `system:superadmin`. Standard tenant `admin` tokens are explicitly rejected (`403 Forbidden`).
    * Changes to `tenant_capability` must write to the synchronous `audit_log` with before/after state, caller identity, IP, and timestamp within the same Postgres transaction.
    * The application database user used by FastAPI web workers must have `REVOKE UPDATE, INSERT, DELETE ON tenant_capability` permissions if you opt for purely static provisioning.

---

#### 11. The Privacy Hazard: Preventing Implicit Enablement of Behavioral Capture
**Policy: Declarative Separation of Intent and Entitlement.**

Do not build auto-cascading activation. If `recommend` requires `signals`, enabling `recommend` while `signals` is off must **FAIL THE VALIDATION**, rather than auto-enabling `signals`.

```python
# In the capability validator
def validate_capability_activation(requested: set[str], active: set[str]) -> None:
    for cap in requested:
        missing_deps = [dep for dep in CAPABILITY_REGISTRY[cap].requires if dep not in (active | requested)]
        if missing_deps:
            raise CapabilityDependencyError(
                f"Cannot enable '{cap}'. Missing explicit prerequisites: {missing_deps}."
            )
        
        # Explicit Privacy Assertion Check
        if CAPABILITY_REGISTRY[cap].is_privacy_sensitive:
            if not is_privacy_policy_acknowledged(cap):
                raise PrivacyConsentRequiredError(
                    f"Enabling '{cap}' activates behavioral tracking. "
                    f"Must explicitly set acknowledge_dpia=True and provide pepper."
                )
```
Behavioral capture (`signals`) requires:
1. `CSEARCH_PEPPER` explicitly injected via environment variable (cannot default).
2. Explicit tenant-level consent flag written to DB: `behavioral_tracking_consent: true`.
3. If either is missing, `signals` resolution evaluates to `unavailable: runtime_unmet`, and any capability depending on it remains dormant.

---

#### 12. Security Gaps Ranked by Enterprise Deal-Blocker Reality

| Rank | Gap | Reality / Impact on Enterprise Procurement | Action |
| :--- | :--- | :--- | :--- |
| **1** | **Effective Date Enforcement** | **ABSOLUTE DEAL BLOCKER.** Selling an expired product or returning stale prices is a commercial and legal liability for enterprise retailers. | Inject date-range filters directly into Core query generation immediately. |
| **2** | **Solr Auth Off by Default** | **DEAL BLOCKER (Pen-test / Audit).** An unauthenticated Solr port on localhost allows SSRF-to-RCE or local privilege escalation. | Enforce Solr BasicAuth / PKI token on boot. Refuse to start if Solr credentials are missing. |
| **3** | **Unprotected GitHub Posture** | **DEAL BLOCKER (SOC 2 Vendor Review).** Zero push protection, secret scanning off, and Dependabot off will immediately fail a Type 1 SOC 2 review by enterprise security teams. | Enable GitHub secret scanning, push protection, and Dependabot today. (5-minute fix). |
| **4** | **Unauthenticated Rate Limiting** | **BLOCKER (Production Stability).** Single-worker VPS3 will fall over under a 5-second script kiddie `hping3` or unauthenticated query storm. | Move rate limiting to reverse proxy (Caddy/Nginx) via local token bucket. |
| **5** | **NO SSO / OIDC for Workbench** | **HIGH (Procurement Friction).** Enterprise merchandising teams manage access via Okta/Azure AD. Provisioning local Django credentials fails enterprise IAM policy. | Add generic OIDC/SAML authentication backend to Django workbench. |
| **6** | **JVM / Solr CVE Scanning** | **HIGH (Security Questionnaire).** Solr has a history of critical CVEs (e.g., Log4Shell). If you don't scan base container/OS packages, you cannot attest to vulnerability management. | Add Trivy/Grype scanning to CI pipeline. |
| **7** | **In-Process Audit Trail Guarantees** | **MEDIUM.** App-level audit is acceptable for early enterprise pilots if append-only tests pass, provided DB user has no arbitrary drop rights. | Enforce append-only via Postgres trigger + revoke `UPDATE`/`DELETE` on `audit_log`. |
| **8** | **Approval Workflows (Maker/Checker)**| **LOW (Feature Request).** Enterprise buyers like this, but lack of it rarely stalls an initial migration pilot from Endeca. | Phase 3 roadmap item. |

---

#### 13. Security Work Made Cheaper by the Framework
1. **Per-Capability RBAC Enforcement:** With formal capabilities, your API auth middleware can bind API Key / User scopes directly to capability endpoints automatically, eliminating hand-rolled route guards.
2. **Deterministic Data Sanitization:** Capabilities define what data they consume. `signals` can declare sanitization hooks that run uniformly across all ingress points before hitting the database.
3. **Automated Threat Surface Generation:** You can generate an automated, accurate Threat Matrix and Data Flow Diagram (DFD) for SOC 2 Type II audits directly from the introspected capability graph.

---

### TESTING AND EVIDENCE

#### 14. Functional Evidence Capture Design
The audit artifact must be an **Executable Attestation Manifest** generated at CI build time and boot time.

```
/artifacts/
  test_evidence_report.json
  test_evidence_report.sig
```

* **How it is generated:**
  Run your test suite with an explicit pytest plugin hook (`pytest-json-report` or a custom Anvi evidence collector). Every functional test case is annotated with a `@spec_assertion(capability, requirement_id)` decorator.
* **The Artifact Content:**
  ```json
  {
    "timestamp": "2026-03-30T10:00:00Z",
    "git_sha": "a1b2c3d4e5f6",
    "assertions": [
      {
        "id": "CAP-RERANK-001",
        "capability": "rerank",
        "assertion": "When rerank is disabled, pipeline latency drops and vector ranking is untouched",
        "status": "PASSED",
        "evidence": {
          "latency_delta_ms": 154,
          "result_order_unaltered": true,
          "solr_query_executed": "{!edismax ...}"
        }
      }
    ]
  }
  ```
* **Immutability & Zero Drift:**
  During CI, the test runner executes against the real Postgres and Solr instances, outputs the JSON report, signs it with a deployment key, and bakes it into the build artifact. `GET /architecture` serves this signed static JSON. If the codebase is updated without running the test suite, the build fails.

---

#### 15. Real Functional Test Cases That Naive Suites Miss

1. **The Phantom Rerank Test (Output Invariance Test):**
   * *Failure Mode:* Rerank stage is nominally "executed" (returns 200 OK), but the internal model fails or is bypassed, returning the exact default Solr retrieval order.
   * *Test:* Seed a fixture where the lexical retrieval order is explicitly $[Doc_A, Doc_B, Doc_C]$ with scores $[1.0, 0.9, 0.8]$, but $Doc_C$ has an overwhelmingly superior semantic cross-encoder score. Assert that with `rerank: true`, the output order is **proven** to be $[Doc_C, Doc_A, Doc_B]$. Assert that with `rerank: false`, the order is strictly $[Doc_A, Doc_B, Doc_C]$.
2. **The Partial Ingestion Desynchronization Test:**
   * *Failure Mode:* A product is updated in Postgres (`fragments`), but the Solr projection update fails midway due to a Solr timeout or serialization error. The system reports 200 OK.
   * *Test:* Execute `feed` update with a mock Solr network drop injected at step 8 of 12. Assert that:
     1. Postgres rolls back the batch monotonic watermark.
     2. Orphan replay queues the failed document.
     3. Search endpoint returns the *old* document version and sets `x-anvi-index-state: stale-guarded`.
3. **Cross-Tenant Rule Leakage via Shared Cache/Solr Query Structure:**
   * *Failure Mode:* Tenant A creates a rule `"laptop" -> boost "Apple"`. Tenant B searches for `"laptop"`. If Solr filter queries or internal stage caches share query state, Tenant B gets Tenant A's boost.
   * *Test:* Run concurrent queries across Tenant A and Tenant B using the exact same query string but different tenant credentials. Verify that Tenant B's Solr query AST contains zero boost parameters generated by Tenant A's rules.
4. **The "Nonsense Query" Zero-Results Masking Test:**
   * *Failure Mode:* Strict pass returns 0 docs; fallback kicks in and returns 200 unrelated items with `fell_back: true`, masking missing catalogue items.
   * *Test:* Submit a query containing non-existent terms (`"xqzzzzw123"`). Assert that the pipeline returns `total_results: 0` when fallback is disabled, and when fallback is enabled, the returned documents do *not* claim high relevance scores (`max_score == 0.0` and `fell_back == true`).
5. **Effective Date Boundary Test:**
   * *Test:* Insert a document with `effective_to = NOW - 1 second`. Query immediately. Assert document count is strictly `0`. Insert a document with `effective_from = NOW + 10 seconds`. Query immediately $\rightarrow$ `0`. Fast forward mock clock by 11 seconds $\rightarrow$ document appears.

---

### SEQUENCING & HONEST ASSESSMENT

#### 16. Critique of Proposed Sequencing

* **Your Proposed Sequence:**
  1. Framework + Query refactor
  2. Deploy 400k corpus to production
  3. Ingestion lanes refactor

* **Why this sequence is flawed:**
  Deploying the 400k corpus onto a 4-core, non-GPU VPS with the *unrefactored* ingestion lane will expose memory leaks, Solr index locking, and ONNX CPU thread exhaustion while you are trying to stabilize the query pipeline.
* **The Correct Sequence:**
  1. **Effective Date Filtering & Basic Auth on Solr (Security/Sanity fixes):** 1 day.
  2. **Framework + Query Pipeline Slot Architecture:** Enforce the boundaries and gate evaluations.
  3. **Ingestion Lane Hardening (Fast Lane Batching + Resource Bounds):** Ensure ONNX batch embeddings do not blow up VPS3's 4 CPU cores during 400k indexing.
  4. **Deploy 400k Corpus on Prod:** Validate under real data volume.

---

#### 17. The Hard Commercial Truth
You have **34 queries all time, zero behavioural events, and no design partner.**

Building an elaborate, hyper-abstract dynamic plugin architecture right now is an **engineering displacement activity**—it avoids the terrifying, non-deterministic work of customer discovery and founder-led sales.

* **What you are avoiding:**
  Getting an actual Endeca-running retailer to give you a sanitized export of their 50,000-SKU catalog and their current Endeca XML/JSON configuration dump, and showing them a side-by-side search relevance and latency comparison against their live production site.
* **What you actually need to close Customer #1:**
  1. **The Endeca Migration Tooling (`migrate/`):** Must parse real, messy, historical Endeca rule exports without crashing.
  2. **The "Relevance & Revenue Proof" Harness:** The ability to run their top 1,000 historical search keywords through Anvi and prove that Anvi delivers higher recall, zero catastrophic zero-result drops, and accurate cross-lingual matches.
  3. **Rock-solid Core Stability:** The query pipeline order you already have is *fine*. Hardcode it if you must, but wrap it in the slot interface so it doesn't rot.

**The Directive:** Spend **no more than 5 days** implementing the capability framework defined here. Do not build a plugin engine that could support 50 hypothetical capabilities. Build the minimal skeleton with the 4 gates, wire your existing 8 modules into it, lock down Solr/Effective dates, load the 400k corpus, and spend 100% of your remaining energy putting this evaluation harness in front of retailers running Endeca on life support.
