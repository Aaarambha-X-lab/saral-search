# Gemini consult — behavioural-analytics-gemini

**Model:** `gemini-3.7-flash` · **finishReason:** `STOP` · **32,552 chars** · 2026-08-20

> ⚠️ An LLM consult is an OPINION, not evidence. The last one got three of four claims about this codebase wrong — including one whose proposed fix would have emptied every catalogue. Verify every claim against the code before acting on it.

---

### Known vs. Inferred Declaration

*   **KNOWN (from codebase & verified facts):**
    *   The 19-module strict layering, zero-mock policy against live PG17/Solr10, and single-tenant/local deployment constraint (VPS3, 4 cores, 15 GB RAM, single uvicorn worker).
    *   Current `events` table lacks `query_id`, `session_id`, `price`, and rendered doc arrays.
    *   Fallback mechanism masks zero-result queries by loosening constraints (returning 207 results for nonsense queries).
    *   `e5-small` inference throughput on mixed text is 29.4 docs/s; cross-encoder rerank adds 154ms latency budget.
*   **INFERRED (from commercial enterprise commerce search deployments):**
    *   Storefront integrations consistently fail on client-side state passing (e.g., cart mutations dropping search referral tokens, SPA route transitions caching stale query IDs, checkout completion firing from server-side order webhooks hours after the session closed).
    *   Merchandisers will reject attribution metrics if they do not reconcile with line-item ERP GMV within an explainable variance envelope.

---

### 1. The Attribution Model

```
       [ Search Query ] ──(query_id)──► [ Search Impression ]
              │                                │
              ▼                                ▼
       [ SERP Click ] ────────────────► [ Target Product ]
              │                                │
              ├────────────────────────────────┼─────────────────┐
              ▼                                ▼                 ▼
    [ Direct Attributed ]           [ Assisted Attributed ]   [ Unattributed ]
   (Clicked SKU = Sold SKU)        (Different SKU in session) (Browse / Direct)
```

#### Definitions & Scenarios

1.  **Direct Search Attribution (Last-Search-Click):**
    *   *Rule:* A purchased SKU is directly attributed to a `query_id` if and only if the shopper clicked that exact SKU from the rendered result set of that `query_id` within the active attribution window.
2.  **Assisted Search Attribution (Session-Assisted):**
    *   *Rule:* A purchased SKU is assisted by search if the shopper executed a search within the session, clicked *any* result, but ultimately bought a different SKU (e.g., searched for "drill", clicked a drill, navigated to accessories, bought drill bits). The revenue is credited to the query as "Assisted GMV", never "Direct GMV".
3.  **Scenario A: Search $\to$ Leave $\to$ Return via Email Link $\to$ Purchase:**
    *   *Rule:* If the return occurs *within* the configured cross-session attribution lookback (default: 24 hours) and the purchased SKU matches a clicked SKU from the prior search, credit as **Cross-Session Direct Search Revenue**. If outside the window, credit as **Unattributed (Direct/Campaign)**.
4.  **Scenario B: Search $\to$ Category Browse $\to$ Purchase:**
    *   *Rule:* If the shopper searched, clicked *no* search results, navigated immediately to a category facet/browse tree, and purchased, attribution to the search query is **ZERO**. Search was an abandoned step; the browse taxonomy converted the user.
5.  **Scenario C: Impression Without Click $\to$ Purchase (View-Through):**
    *   *Rule:* **DO NOT CREDIT DIRECTLY.** View-through attribution in commerce search is toxic: a query for "socks" displays 40 items; the shopper buys a sock they found via a bookmark later that day. Claiming that revenue destroys merchandiser trust. It is tracked solely as an exploratory diagnostic metric (`view_through_conversions`), strictly separated from Top-Line Attributed GMV.

#### Hardcoded vs. Configurable Parameters

*   **HARDCODED (Invariant Core):**
    *   *Line-Item Level Matching:* Attribution is computed per SKU/line-item, never on entire basket totals.
    *   *De-duplication:* A single line item purchase cannot be directly attributed to multiple queries. If a shopper searched "red dress" (clicked doc A) and then "cocktail dress" (clicked doc A) and bought doc A once, the **Last Click** wins 100% of the direct attribution.
*   **CONFIGURABLE (Per-Tenant via `tenant_configs` table):**
    *   `attribution_window_minutes`: Default `1440` (24 hours). Range: `30` to `10080` (7 days).
    *   `touch_mode`: `last_search_touch` (Default) vs `linear_multi_search` (splits direct revenue equally across all queries in the session that received a click on the purchased SKU).
    *   `enable_cross_session`: Default `true` (requires matching `subject_uuid` within `attribution_window_minutes`).

---

### 2. The Join & Failure Modes

#### Identifier Chain

$$\text{Storefront Query} \xrightarrow{\text{generates}} \mathbf{query\_id} \xrightarrow{\text{SERP Render}} \mathbf{impression\_token} \xrightarrow{\text{Click}} \mathbf{click\_token} \xrightarrow{\text{Cart Add}} \mathbf{cart\_line\_item} \xrightarrow{\text{Checkout}} \mathbf{order\_line\_item}$$

1.  **Query Generation:** The `/search` endpoint returns a signed, cryptographically random `query_id` (UUIDv7, time-ordered) in the response header and payload.
2.  **Impression Binding:** The storefront emits an `impression` event containing `query_id`, the ordered array of rendered `doc_id`s, and `session_id`.
3.  **Click Binding:** The storefront emits a `click` event containing `query_id`, `doc_id`, `position`, `session_id`, and `subject_uuid` (derived via client token or session).
4.  **Order Line Ingestion:** The order arrives via `POST /events` (type: `order`) or an asynchronous backend sync. It contains: `order_id`, `session_id`, `subject_uuid` (if known), timestamp, and line items: `[ { "doc_id": "SKU123", "price": 49.99, "quantity": 1 } ]`.
5.  **Reconciliation Join:** The nightly batch (or real-time window query) executes:
    *   Find the most recent `click` event where `click.doc_id == line_item.doc_id` AND `click.subject_uuid == order.subject_uuid` (or fallback to `click.session_id == order.session_id`) occurring within `order.created_at - interval '24 hours'`.
    *   Extract the `query_id` from that click.

```
+-----------------------------------------------------------------------------------+
|               ORDER ARRIVAL (T + 4 hours via ERP Webhook)                         |
| order_id: "ORD-991", subject_uuid: "u-442", line_items: [{sku: "A1", qty: 1}]     |
+-----------------------------------------------------------------------------------+
                                        │
                                        ▼
                  Match on subject_uuid + sku in [T-24h, T]
                                        │
                                        ▼
+-----------------------------------------------------------------------------------+
|               CLICK EVENT (T - 3.5 hours)                                         |
| query_id: "qid-7718", doc_id: "A1", session_id: "sess-01"                        |
+-----------------------------------------------------------------------------------+
                                        │
                                        ▼
+-----------------------------------------------------------------------------------+
|               SEARCH IMPRESSION (T - 3.5 hours)                                   |
| query_id: "qid-7718", query: "waterproof boots", doc_ids: ["A1", "B2", ...]       |
+-----------------------------------------------------------------------------------+
```

#### The Delayed / Severed Session Problem

*   **Problem:** The purchase happens hours later via backend order webhooks where `session_id` is stripped or null, and cookie sessions are expired.
*   **Resolution:** The join prioritizes `subject_uuid` over `session_id`. As long as the customer was logged in (or carried a consistent storefront device token hashed into `subject_key_ledger`), the cross-session join resolves. If the user was anonymous during search, authenticated at checkout, and the storefront failed to link the anonymous session token to the account, the join degrades to **Unattributed**.

#### Fatal Integration Failure Mode: "The Static Query Wrapper"

*   **The Bug:** The storefront integrator attaches a static or page-scoped `query_id` to the global state (e.g., Vuex / Redux). When the user subsequently browses category pages or executes autocomplete without updating the root search state, every subsequent click or cart-add inherits the initial `query_id`.
*   **The Plausible-but-False Symptom:** Conversion rates look astronomical (e.g., 28% of all revenue attributed to the first search query of a visit).
*   **Anvi's Defense & Invariant Assertion:** The ingestion pipeline validates that `click.doc_id` exists inside `search_impressions.doc_ids` for that specific `query_id`. If a click arrives with a `query_id` whose impression payload does not contain that `doc_id`, the write succeeds but flags an `anomaly_impression_mismatch = true` bit and drops the attribution weight to 0.

---

### 3. What the Merchandiser Screen Shows

The Workbench Revenue View is designed around actionability, placed alongside Query Health.

```
=============================================================================================
REVENUE OVERVIEW: Last 30 Days (Tenant: Retailer_US)
=============================================================================================
Search Penetration: 34.2% of Total GMV ($1,245,000 / $3,640,000) | RPS: $1.82 (Rev / Search)
Direct Attributed:  $890,000 (71.5%)                              | Search AOV: $84.20 (vs $61.10 Non-Search)
Assisted Attributed:$355,000 (28.5%)                              | Anomaly Ingestion Rate: 0.04%
=============================================================================================

QUERY REVENUE LEADERBOARD & DEFECT MATRIX
---------------------------------------------------------------------------------------------------------
Query                Searches   Fallback%   Direct GMV   Conv %    RPS      Action Flag
---------------------------------------------------------------------------------------------------------
"cordless drill"     14,200     0.0%        $42,100      4.2%      $2.96    HEALTHY
"makita 18v"          3,400     0.0%        $18,900      6.8%      $5.55    HIGH PERFORMER
"drill bits"          8,100     0.0%        $1,200       0.4%      $0.14    UNDERPERFORMING CONVERSION
"dewalt vacuum"       1,850    94.2%          $210       0.1%      $0.11    REVENUE LEAK (FALLBACK HIGH)
"air fryer"             420     0.0%            $0       0.0%      $0.00    ZERO CONVERSION DEMAND
"winter jacket"          14     0.0%          $450      14.2%        --     LOW SAMPLE SIZE (<30)
---------------------------------------------------------------------------------------------------------
```

#### Metrics in Priority Order

1.  **Search Penetration Rate:** $\frac{\text{Search Attributed GMV}}{\text{Total Platform Ingested GMV}}$ (Answers: *How central is search to total business cash flow?*).
2.  **Revenue Per Search (RPS):** $\frac{\text{Total Attributed GMV}}{\text{Total Query Impressions}}$ (Answers: *What is the baseline monetary value of a search input?*).
3.  **Revenue Leak Matrix (Fallback Rate vs. Revenue):** Cross-references Query Health fallback rate against search frequency. Highlights queries with high traffic, high fallback rates, and near-zero conversion (Answers: *Where are catalogue mismatches actively costing money?*).
4.  **Query-Level Conversion Rate (with Bayesian Shrinkage):** Clicks $\to$ Orders per query (Answers: *Which specific product discovery journeys are broken?*).

#### What it Must NOT Show at Low Volume

*   **Raw Conversion % on tail queries ($N < 30$ searches):** A query with 1 search and 1 purchase must not show "100% Conversion Rate" or an RPS of "$150.00". The UI displays `— (insufficient volume)` until $N \ge 30$, suppressing skewed sort orders.
*   **Multi-touch Fractional Percentage Attribution:** Retail merchandisers do not understand Markov attribution chains. Presenting "0.142 Attribution Value" for an order creates confusion and destroys trust. Stick to **Direct GMV** and **Assisted GMV** as distinct integer-currency columns.

---

### 4. Reconciliation

When the finance team compares Anvi’s numbers against NetSuite/SAP, they will differ. The platform handles this proactively by publishing an explicit reconciliation ledger.

```
+---------------------------------------------------------------------------------------+
| ERP Ingested Platform Total (Source of Truth):                     $3,640,000         |
| ─────────────────────────────────────────────────────────────────────────────         |
|  - Shipping, Handling & Surcharges (Excluded):                     - $180,000         |
|  - Sales Tax / VAT (Excluded):                                     - $290,000         |
|  - Cart-Level Global Coupons (Excluded from SKU price):            -  $70,000         |
|  - Post-Order Cancellations & RMAs:                                -  $45,000         |
| = Adjusted Ingested Line-Item GMV:                                 $3,055,000         |
| ─────────────────────────────────────────────────────────────────────────────         |
|  * Non-Search GMV (Direct Category, Homepage, Marketing):          $1,810,000 (59.2%) |
|  * Anvi Direct Search Attributed GMV:                                $890,000 (29.1%) |
|  * Anvi Assisted Search Attributed GMV:                              $355,000 (11.6%) |
+---------------------------------------------------------------------------------------+
```

#### Why They Disagree

1.  **Tax and Shipping:** Search queries discover *items*, not shipping options or jurisdiction taxes. Anvi attributes **Line Item Base Price $\times$ Quantity Sold**.
2.  **Cart-Level Discounts:** A "$20 off entire order over $100" promo code applied at checkout is often unallocated at the line-item level in ERP feeds.
3.  **Cancellations and Returns (RMAs):** Anvi records *conversion intent* at time of purchase. Returns happen 14 days later in an ERP warehouse workflow.
4.  **Multi-Currency Volatility:** Solr indexes local unit pricing; global ERPs consolidate using daily fluctuating treasury rates.

#### What Anvi Reports to Prevent Credibility Loss

1.  **Metric Naming:** The workbench labels metrics as **"Attributed Line-Item GMV"**, never "Total Revenue" or "Settled Sales".
2.  **The Ingestion Reconciliation Panel:** A diagnostic screen showing:
    *   `Total Line-Item GMV Ingested` (Sum of all orders sent to Anvi).
    *   `Attributed Line-Item GMV` (Sum of orders joined to search).
    *   `Unmatched Storefront Orders` (Count & GMV of orders with no search interaction).
    *   `Discarded Malformed Orders` (Missing SKU, invalid currency).

---

### 5. Schema and DDL

Targeting **PostgreSQL 17**. Uses monthly range partitioning on all high-volume tables, UUIDv7 compatibility, strict check constraints, and foreign key relations isolated to the tenant.

```sql
-- 1. Subject Key Ledger: Crypto-shredding via HMAC lookup indirection
CREATE TABLE IF NOT EXISTS subject_key_ledger (
    tenant_id VARCHAR(64) NOT NULL,
    lookup_hmac BYTEA NOT NULL, -- HMAC-SHA256(pepper, tenant_id || raw_identifier)
    subject_uuid UUID NOT NULL DEFAULT gen_random_uuid(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (tenant_id, lookup_hmac),
    CONSTRAINT uq_subject_uuid UNIQUE (tenant_id, subject_uuid)
);

CREATE INDEX IF NOT EXISTS idx_subject_key_ledger_uuid 
    ON subject_key_ledger (tenant_id, subject_uuid);

-- 2. Search Impressions: Master log for attribution & LTR write-time capture
CREATE TABLE IF NOT EXISTS search_impressions (
    query_id UUID NOT NULL,
    tenant_id VARCHAR(64) NOT NULL,
    site_id VARCHAR(64) NOT NULL DEFAULT 'default',
    subject_uuid UUID NOT NULL,
    session_id VARCHAR(128) NOT NULL,
    raw_query TEXT NOT NULL,
    redacted_query TEXT NOT NULL,
    rendered_doc_ids TEXT[] NOT NULL,
    rule_ids INTEGER[] NOT NULL DEFAULT '{}',
    feature_matrix JSONB, -- Map of doc_id -> {bm25, vec_score, rerank_score, pin_boost}
    fallback_occurred BOOLEAN NOT NULL DEFAULT FALSE,
    result_count INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (created_at, tenant_id, query_id)
) PARTITION BY RANGE (created_at);

CREATE INDEX IF NOT EXISTS idx_impressions_lookup 
    ON search_impressions (tenant_id, query_id);

CREATE INDEX IF NOT EXISTS idx_impressions_session 
    ON search_impressions (tenant_id, session_id, created_at);

CREATE INDEX IF NOT EXISTS idx_impressions_subject 
    ON search_impressions (tenant_id, subject_uuid, created_at);

-- 3. Event Records: Downstream interactions (clicks, cart-adds, orders)
CREATE TABLE IF NOT EXISTS event_records (
    event_id UUID NOT NULL,
    tenant_id VARCHAR(64) NOT NULL,
    site_id VARCHAR(64) NOT NULL DEFAULT 'default',
    event_type VARCHAR(32) NOT NULL, -- 'click', 'cart_add', 'order'
    subject_uuid UUID NOT NULL,
    session_id VARCHAR(128) NOT NULL,
    query_id UUID, -- Optional: May be null on direct category clicks or delayed orders
    doc_id TEXT, -- Nullable for basket-level events
    position INTEGER, -- 0-based index on SERP (for clicks)
    order_id TEXT, -- Populated for event_type = 'order'
    line_items JSONB, -- Array of [{doc_id: text, price: numeric, qty: int, currency: text}]
    anomaly_mismatch BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (created_at, tenant_id, event_id),
    CONSTRAINT ck_event_type CHECK (event_type IN ('click', 'cart_add', 'order'))
) PARTITION BY RANGE (created_at);

CREATE INDEX IF NOT EXISTS idx_events_attribution_join 
    ON event_records (tenant_id, subject_uuid, created_at) 
    WHERE event_type IN ('click', 'order');

CREATE INDEX IF NOT EXISTS idx_events_query_id 
    ON event_records (tenant_id, query_id) 
    WHERE query_id IS NOT NULL;

-- 4. Rollup: Daily Query Performance (365 days retention)
CREATE TABLE IF NOT EXISTS daily_query_metrics (
    date DATE NOT NULL,
    tenant_id VARCHAR(64) NOT NULL,
    site_id VARCHAR(64) NOT NULL DEFAULT 'default',
    normalized_query TEXT NOT NULL,
    search_count INTEGER NOT NULL DEFAULT 0,
    fallback_count INTEGER NOT NULL DEFAULT 0,
    click_count INTEGER NOT NULL DEFAULT 0,
    cart_add_count INTEGER NOT NULL DEFAULT 0,
    direct_order_count INTEGER NOT NULL DEFAULT 0,
    direct_item_quantity INTEGER NOT NULL DEFAULT 0,
    direct_gmv NUMERIC(14, 4) NOT NULL DEFAULT 0.0000,
    assisted_gmv NUMERIC(14, 4) NOT NULL DEFAULT 0.0000,
    currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    PRIMARY KEY (date, tenant_id, site_id, normalized_query, currency)
);

CREATE INDEX IF NOT EXISTS idx_daily_query_metrics_tenant_perf 
    ON daily_query_metrics (tenant_id, date, direct_gmv DESC);

-- Example partition provisioning (Initial rolling 3 months)
CREATE TABLE IF NOT EXISTS search_impressions_2026_09 PARTITION OF search_impressions
    FOR VALUES FROM ('2026-09-01 00:00:00+00') TO ('2026-10-01 00:00:00+00');
CREATE TABLE IF NOT EXISTS search_impressions_2026_10 PARTITION OF search_impressions
    FOR VALUES FROM ('2026-10-01 00:00:00+00') TO ('2026-11-01 00:00:00+00');

CREATE TABLE IF NOT EXISTS event_records_2026_09 PARTITION OF event_records
    FOR VALUES FROM ('2026-09-01 00:00:00+00') TO ('2026-10-01 00:00:00+00');
CREATE TABLE IF NOT EXISTS event_records_2026_10 PARTITION OF event_records
    FOR VALUES FROM ('2026-10-01 00:00:00+00') TO ('2026-11-01 00:00:00+00');
```

#### The Nightly Rollup Aggregation Query

This query runs at `01:00 UTC` for day `D = CURRENT_DATE - 1`. It processes attribution strictly within the database using standard set operations, fully executing within 4 cores.

```sql
INSERT INTO daily_query_metrics (
    date,
    tenant_id,
    site_id,
    normalized_query,
    search_count,
    fallback_count,
    click_count,
    cart_add_count,
    direct_order_count,
    direct_item_quantity,
    direct_gmv,
    assisted_gmv,
    currency
)
WITH target_range AS (
    SELECT 
        (CURRENT_DATE - INTERVAL '1 day')::DATE AS rollup_date,
        (CURRENT_DATE - INTERVAL '1 day')::TIMESTAMPTZ AS start_ts,
        (CURRENT_DATE)::TIMESTAMPTZ AS end_ts,
        (CURRENT_DATE - INTERVAL '2 days')::TIMESTAMPTZ AS lookback_start_ts
),
daily_impressions AS (
    SELECT 
        si.tenant_id,
        si.site_id,
        si.query_id,
        LOWER(TRIM(si.redacted_query)) AS normalized_query,
        si.fallback_occurred,
        si.created_at
    FROM search_impressions si, target_range tr
    WHERE si.created_at >= tr.start_ts AND si.created_at < tr.end_ts
),
daily_clicks AS (
    SELECT 
        er.tenant_id,
        er.query_id,
        er.doc_id,
        er.subject_uuid,
        er.session_id,
        er.created_at
    FROM event_records er, target_range tr
    WHERE er.event_type = 'click'
      AND er.created_at >= tr.lookback_start_ts AND er.created_at < tr.end_ts
),
order_line_items AS (
    SELECT 
        er.tenant_id,
        er.site_id,
        er.subject_uuid,
        er.session_id,
        er.created_at AS order_at,
        item->>'doc_id' AS doc_id,
        (item->>'price')::NUMERIC AS unit_price,
        (item->>'qty')::INTEGER AS quantity,
        COALESCE(item->>'currency', 'USD') AS currency
    FROM event_records er,
         JSONB_ARRAY_ELEMENTS(er.line_items) AS item,
         target_range tr
    WHERE er.event_type = 'order'
      AND er.created_at >= tr.start_ts AND er.created_at < tr.end_ts
),
attributed_lines AS (
    -- Match order line items to the most recent click on that doc_id within 24h
    SELECT 
        oli.tenant_id,
        oli.site_id,
        oli.doc_id,
        oli.unit_price,
        oli.quantity,
        oli.currency,
        clk.query_id,
        ROW_NUMBER() OVER (
            PARTITION BY oli.tenant_id, oli.subject_uuid, oli.doc_id, oli.order_at 
            ORDER BY clk.created_at DESC
        ) AS rank_match
    FROM order_line_items oli
    JOIN daily_clicks clk 
      ON  oli.tenant_id = clk.tenant_id
      AND (oli.subject_uuid = clk.subject_uuid OR oli.session_id = clk.session_id)
      AND clk.doc_id = oli.doc_id
      AND clk.created_at <= oli.order_at
      AND clk.created_at >= (oli.order_at - INTERVAL '24 hours')
)
SELECT 
    tr.rollup_date AS date,
    imp.tenant_id,
    imp.site_id,
    imp.normalized_query,
    COUNT(DISTINCT imp.query_id) AS search_count,
    COUNT(DISTINCT imp.query_id) FILTER (WHERE imp.fallback_occurred) AS fallback_count,
    COUNT(DISTINCT clk.created_at) AS click_count,
    0 AS cart_add_count, -- aggregated separately
    COUNT(DISTINCT attr.query_id) AS direct_order_count,
    COALESCE(SUM(attr.quantity), 0) AS direct_item_quantity,
    COALESCE(SUM(attr.unit_price * attr.quantity), 0.0000) AS direct_gmv,
    0.0000 AS assisted_gmv,
    COALESCE(attr.currency, 'USD') AS currency
FROM daily_impressions imp
CROSS JOIN target_range tr
LEFT JOIN daily_clicks clk 
  ON imp.query_id = clk.query_id
LEFT JOIN attributed_lines attr 
  ON imp.query_id = attr.query_id AND attr.rank_match = 1
GROUP BY 
    tr.rollup_date,
    imp.tenant_id,
    imp.site_id,
    imp.normalized_query,
    COALESCE(attr.currency, 'USD')
ON CONFLICT (date, tenant_id, site_id, normalized_query, currency)
DO UPDATE SET
    search_count = EXCLUDED.search_count,
    fallback_count = EXCLUDED.fallback_count,
    click_count = EXCLUDED.click_count,
    direct_order_count = EXCLUDED.direct_order_count,
    direct_item_quantity = EXCLUDED.direct_item_quantity,
    direct_gmv = EXCLUDED.direct_gmv;
```

---

### 6. The Ingestion API

```
STOREFRONT CLIENT
       │
       │ POST /api/v1/events (Batch payload: up to 100 events)
       ▼
┌────────────────────────────────────────────────────────┐
│ FastAPI Route: csearch.api.routes.events               │
│ 1. API Key Principal Auth (Extract tenant_id)          │
│ 2. Capability Gate: 'signals' must be active           │
│ 3. PII Redaction Pipeline (Synchronous regex sanitize) │
│ 4. HMAC Ledger Translation (Identifier -> subject_uuid)│
└────────────────────────────────────────────────────────┘
       │
       ▼
┌────────────────────────────────────────────────────────┐
│ Database Write Layer: csearch.fragments.events         │
│ - Uses asyncpg executemany()                           │
│ - ON CONFLICT (created_at, tenant_id, event_id) DO NOTH│
└────────────────────────────────────────────────────────┘
```

#### Durability Policies

*   **`search_impressions` (Query Write-Path):** Executed inline with search response construction inside a non-blocking `asyncio.create_task()` calling `csearch.fragments.impressions.record()`. Must complete before connection drop. ACID durability in Postgres.
*   **`order` Events:** Synchronous write. Returns `201 Created` only after WAL flush. If PG is down, the storefront receives `503 Service Unavailable`, prompting an immediate store-and-retry.
*   **`click` / `cart_add` Events:** Micro-batched. If the single worker experiences severe CPU contention, writes are handled via bounded pool (`max_queue_size=2000`). If saturated, drops return `429 Too Many Requests`.

#### API Payload Definition

`POST /api/v1/events`

```json
{
  "events": [
    {
      "event_id": "019163e0-6b73-7000-84a1-b8efd824d55b",
      "event_type": "click",
      "consent": "granted",
      "raw_identifier": "shopper_account_8812",
      "session_id": "sess_99a8b7c6",
      "query_id": "019163df-f123-7a91-9c32-4411aa223344",
      "doc_id": "PROD-VAR-991",
      "position": 2,
      "timestamp": "2026-09-02T14:32:10.112Z"
    },
    {
      "event_id": "019163e0-6b73-7000-84a1-b8efd824d55c",
      "event_type": "order",
      "consent": "granted",
      "raw_identifier": "shopper_account_8812",
      "session_id": "sess_99a8b7c6",
      "order_id": "ORD-2026-88190",
      "line_items": [
        {
          "doc_id": "PROD-VAR-991",
          "price": 89.99,
          "qty": 1,
          "currency": "USD"
        }
      ],
      "timestamp": "2026-09-02T14:35:00.000Z"
    }
  ]
}
```

#### API Error Matrix

*   `400 Bad Request`: `consent` is missing or not `"granted"`. (Consent is an input with no default; `"unknown"` raises 400).
*   `404 Not Found`: `signals` capability disabled for the requesting tenant.
*   `422 Unprocessable Entity`: Validation failure on `line_items` (e.g., negative price).
*   `202 Accepted`: Payload accepted, deduplicated, and persisted.

---

### 7. PII Redaction Pipeline

Query strings can contain accidentally pasted credit cards, email addresses, phone numbers, and street addresses. Redaction must happen in memory **before** the query string is written to `search_impressions` or `event_records`.

```
Raw Query: "help finding order for user@example.com with card 4111-1111-1111-1111"
                                 │
                                 ▼
                     [ Regex Matcher Engine ]
                                 │
                                 ▼
Redacted:  "help finding order for [EMAIL] with card [CREDIT_CARD]"
```

#### Pipeline Location & Redaction Specification

*   **Module:** `csearch.enrich.redact`
*   **Execution Point:** In `csearch.query.pipeline` right after token parsing (Stage 1), producing a `redacted_query` attribute on the internal query context that is passed to the persistence layer.

```python
# Exact regex definitions executed sequentially in csearch.enrich.redact
import re

PATTERNS = [
    # Credit Card (Luhn checkable candidate strings: 13 to 19 digits with spaces/dashes)
    (re.compile(r'\b(?:\d[ -]*?){13,19}\b'), "[CREDIT_CARD]"),
    # Standard RFC 5322 Email
    (re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b'), "[EMAIL]"),
    # US / E.164-like Phone Numbers
    (re.compile(r'(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b'), "[PHONE]"),
    # US Social Security Numbers
    (re.compile(r'\b\d{3}-\d{2}-\d{4}\b'), "[SSN]"),
]

def redact_query_text(text: str) -> str:
    if not text:
        return ""
    result = text
    for pattern, replacement in PATTERNS:
        result = pattern.sub(replacement, result)
    return result
```

#### Testing Without PII in Fixtures

To comply with zero-PII policies, tests construct valid inputs dynamically using standard test numbers and RFC-reserved namespaces:

*   Emails: `test-user-{uuid}@example.com`, `admin@{uuid}.invalid` (RFC 2606 reserved domains).
*   Phone numbers: US standard dummy exchanges `555-0100` through `555-0199` (specifically reserved for fictional use).
*   Credit Cards: Standard Luhn test-card sequences (`4111111111111111` - Visa test pattern).
*   SSNs: `000-XX-XXXX` series (numbers with `000` prefix are strictly non-issued by the SSA).

---

### 8. Phases and Numbered Tasks

#### Phase 1A: Cryptographic Storage & Schema Foundation
*   **Task 1: Implement `subject_key_ledger` and HMAC resolution logic.**
    *   *Path:* `src/csearch/fragments/ledger.py`
    *   *Test:* `tests/fragments/test_subject_ledger.py::test_subject_ledger_generates_and_recovers_uuid`
    *   *Assertion:* Resolving raw identifier `user@example.com` twice returns the same `UUID`. Rotating pepper produces a new UUID without throwing, while old lookups fail cleanly.
*   **Task 2: Migration for Partitioned Events & Impressions.**
    *   *Path:* `src/csearch/fragments/migrations/0004_revenue_event_tables.py`
    *   *Test:* `tests/fragments/test_migrations.py::test_partitioned_tables_exist_and_accept_inserts`
    *   *Assertion:* `INSERT` into `search_impressions` routes to the current month partition. An invalid `event_type` raises `CheckViolationError`.

#### Phase 1B: Ingestion & PII Engine
*   **Task 3: PII Redaction Module.**
    *   *Path:* `src/csearch/enrich/redact.py`
    *   *Test:* `tests/enrich/test_redact.py::test_pii_redaction_patterns`
    *   *Assertion:* Strings with RFC-reserved test emails, 555-phone numbers, and test card numbers are fully redacted to `[EMAIL]`, `[PHONE]`, `[CREDIT_CARD]`.
*   **Task 4: Query Pipeline Write-Time Capture.**
    *   *Path:* `src/csearch/query/pipeline.py` & `src/csearch/fragments/impressions.py`
    *   *Test:* `tests/query/test_pipeline_impression_capture.py::test_query_execution_writes_durable_impression`
    *   *Assertion:* Executing `run_query("dewalt drill")` writes 1 row to `search_impressions` containing exact `rendered_doc_ids`, `feature_matrix`, `redacted_query`, and generated `query_id`.
*   **Task 5: Ingestion API Endpoint.**
    *   *Path:* `src/csearch/api/routes/events.py`
    *   *Test:* `tests/api/test_events_api.py::test_post_events_batch_idempotency`
    *   *Assertion:* Posting the same event batch payload twice returns `202 Accepted` both times, but the database row count increases by exactly $N$, not $2N$.

#### Phase 1C: Attribution & Reconciliation Batch Engine
*   **Task 6: Direct & Assisted Join Batch Implementation.**
    *   *Path:* `src/csearch/fragments/attribution.py`
    *   *Test:* `tests/fragments/test_attribution_engine.py::test_direct_attribution_last_click_wins`
    *   *Assertion:* 
        ```python
        # Given: Search Q1 -> Click Doc A. Search Q2 -> Click Doc A. Order Doc A.
        # When: Attribution batch executes.
        # Then: Q2 Direct GMV == Item Price, Q1 Direct GMV == 0.
        assert q2_metrics["direct_gmv"] == Decimal("49.99")
        assert q1_metrics["direct_gmv"] == Decimal("0.00")
        ```
*   **Task 7: Anomaly Mismatch Guard.**
    *   *Path:* `src/csearch/fragments/attribution.py`
    *   *Test:* `tests/fragments/test_attribution_engine.py::test_click_outside_impression_flagged`
    *   *Assertion:* A click event referencing a `query_id` whose `search_impressions.rendered_doc_ids` did *not* contain that `doc_id` sets `anomaly_mismatch = true` on the record and receives `0` attribution weight.

#### Phase 1D: Workbench UI & Daily Aggregation
*   **Task 8: Daily Rollup Cron Task.**
    *   *Path:* `src/csearch/fragments/rollup.py`
    *   *Test:* `tests/fragments/test_rollup.py::test_daily_rollup_calculation`
    *   *Assertion:* Running rollup across a fixture of 1,000 searches and 50 orders populates `daily_query_metrics` with correct `search_count`, `fallback_count`, and `direct_gmv`.
*   **Task 9: Workbench Revenue API & View.**
    *   *Path:* `src/csearch/workbench/views/revenue.py`
    *   *Test:* `tests/workbench/test_revenue_view.py::test_revenue_view_suppresses_low_volume_conversions`
    *   *Assertion:* A query with 2 searches and 1 order displays `conversion_rate = None` (`"—"`) in the serialized API response, whereas a query with 35 searches displays an evaluated percentage.
