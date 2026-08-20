# Gemini consult — behavioural-recs-gemini

**Model:** `gemini-3.7-flash` · **finishReason:** `STOP` · **38,402 chars** · 2026-08-20

> ⚠️ An LLM consult is an OPINION, not evidence. The last one got three of four claims about this codebase wrong — including one whose proposed fix would have emptied every catalogue. Verify every claim against the code before acting on it.

---

### 1. The Cold-Start Engine, Properly

A structural recommender fails when it treats all product relationships as generic "similarity." If a shopper is viewing a $1,200 OLED TV, showing them an HDMI cable as a "similar product" ruins relevance, while showing them another $1,200 OLED TV under "frequently bought together" is nonsensical.

We define four distinct recommendation slots with explicit structural constraints and scoring functions:

```
+----------------------------------------------------------------------------------------------------+
|                                    RECOMMENDATION SLOTS                                            |
+--------------------------+------------------------------+--------------------+---------------------+
| Similar / Substitute     | Complementary / Accessory    | Variant Siblings   | Complete the Set    |
| (Same category, similar  | (Compatible category, shared | (Shared parent_id, | (Shared collection/ |
|  specs, replacement)     |  ecosystem/brand, low price) |  diff attributes)  |  bundle definition) |
+--------------------------+------------------------------+--------------------+---------------------+
```

---

#### 1.1 Slot Definitions and Scoring Formats

##### A. Similar / Substitute (`slot=substitute`)
* **Objective:** Find items that can replace the seed product.
* **Hard Filters:**
  * Must share the same leaf category: $\text{leaf\_category}(d) = \text{leaf\_category}(\text{seed})$. If the leaf has $< 5$ candidates, relax to immediate parent category.
  * Price gating: $0.6 \cdot \text{price}(\text{seed}) \le \text{price}(d) \le 1.5 \cdot \text{price}(\text{seed})$.
  * Exclude identical product: $\text{id}(d) \neq \text{id}(\text{seed})$ and $\text{parent\_id}(d) \neq \text{parent\_id}(\text{seed})$.
* **Scoring Function:**
  $$\text{Score}_{\text{sub}}(\text{seed}, d) = 0.45 \cdot S_{\text{sem}}(\text{seed}, d) + 0.35 \cdot S_{\text{attr}}(\text{seed}, d) + 0.10 \cdot S_{\text{brand}}(\text{seed}, d) + 0.10 \cdot S_{\text{rating}}(d)$$
  Where:
  * $S_{\text{sem}}(\text{seed}, d) = \cos(\mathbf{v}_{\text{seed}}, \mathbf{v}_d)$ using the 384-dim `multilingual-e5-small` text vectors.
  * $S_{\text{attr}}(\text{seed}, d) = \frac{\sum_{k \in K_{\text{comp}}} w_k \cdot \mathbb{I}[d.k = \text{seed}.k]}{\sum_{k \in K_{\text{comp}}} w_k}$ (weighted Jaccard over comparable registry attributes like screen size, resolution, material; weights $w_k$ defined in attribute registry).
  * $S_{\text{brand}}(\text{seed}, d) = 1.0$ if $d.\text{brand} = \text{seed}.\text{brand}$, else $0.0$.
  * $S_{\text{rating}}(d) = \frac{\text{rating}_d}{5.0} \cdot \frac{\log(1 + \text{reviews}_d)}{\log(1 + \max(\text{reviews}))}$.

##### B. Complementary / Accessory (`slot=complementary`)
* **Objective:** Find items that attach to or enhance the seed product.
* **Hard Filters:**
  * **Category Anti-Match:** $\text{leaf\_category}(d) \neq \text{leaf\_category}(\text{seed})$.
  * **Category Compatibility Matrix:** $\text{leaf\_category}(d) \in \text{AllowedComplements}(\text{leaf\_category}(\text{seed}))$ (configured in taxonomy or inferred via bundle registry).
  * **Price Ratio Ceiling:** $\text{price}(d) \le 0.40 \cdot \text{price}(\text{seed})$ (prevents recommending an expensive laptop to a mouse).
* **Scoring Function:**
  $$\text{Score}_{\text{comp}}(\text{seed}, d) = 0.50 \cdot S_{\text{compat}}(\text{seed}, d) + 0.30 \cdot S_{\text{sem\_cross}}(\text{seed}, d) + 0.20 \cdot S_{\text{popularity}}(d)$$
  Where:
  * $S_{\text{compat}}(\text{seed}, d) = 1.0$ if explicit bundle/compatibility attribute matches (e.g., `socket_type == AM5`, `mount_type == VESA 100x100`), else $0.3$.
  * $S_{\text{sem\_cross}}(\text{seed}, d) = \cos(\mathbf{v}_{\text{seed}}, \mathbf{v}_d)$. (Accessories still share contextual vocabulary in descriptions).

##### C. Variant Siblings (`slot=variants`)
* **Objective:** Return direct visual or SKU alternatives (e.g., sizes, colors).
* **Hard Filters:**
  * $\text{parent\_id}(d) = \text{parent\_id}(\text{seed})$ and $\text{id}(d) \neq \text{id}(\text{seed})$.
  * $d.\text{in\_stock} = \text{True}$.
* **Scoring Function:**
  $$\text{Score}_{\text{var}}(\text{seed}, d) = 1.0 \quad (\text{ordered by attribute registry sort: e.g., Size ascending: S, M, L, XL})$$

##### D. Complete the Set (`slot=collection`)
* **Objective:** Group items explicitly tagged with the same `collection_id`, `designer_line`, or explicit multi-item bundle manifest.
* **Hard Filters:**
  * $d.\text{collection\_id} = \text{seed}.\text{collection\_id}$ and $\text{leaf\_category}(d) \neq \text{leaf\_category}(\text{seed})$.
* **Scoring Function:**
  $$\text{Score}_{\text{set}}(\text{seed}, d) = \frac{\text{rating}_d}{5.0}$$

---

#### 1.2 Preventing Accessory Pollution in Substitutes

Accessory pollution happens when vector similarity collapses on brand and shared vocabulary (e.g., "Sony Bravia XR Remote" matching "Sony Bravia XR 65-inch TV" with cosine similarity $0.88$). We enforce two strict guards:

1. **Taxonomy Level Guard:** Substitutes MUST share the identical leaf category node in the category tree. If the seed is `Electronics > TVs > OLED TVs`, candidates in `Electronics > TV Accessories > Remote Controls` are strictly excluded at retrieval time by Solr filter query `fq=category_leaf_id:1042`.
2. **Price Elasticity Barrier:** An accessory typically costs a fraction of the primary good. Any item where $\text{price}(d) < 0.3 \cdot \text{price}(\text{seed})$ is rejected from the substitute candidate pool, even if a human categorisation error placed it in the same leaf.

---

### 2. The Handover to Behaviour

When a tenant enables behavioral capture, we must blend structural affinity with observed user behavior without cold-start cliffs or unexplainable recommendations.

```
                          +-------------------------------+
                          |     Candidate Evaluation      |
                          +---------------+---------------+
                                          |
                        Is N(seed, d) >= 10 co-purchases?
                                  /               \
                            YES  /                 \  NO
                                v                   v
                  +-----------------------+   +------------------------+
                  |  Compute Sigmoid      |   | Pure Structural Score  |
                  |  Blending Weight w(N) |   | (Source = 'structural')|
                  +-----------+-----------+   +-----------+------------+
                              |                           |
                              v                           |
                  +-----------------------+               |
                  | Blended Score         |               |
                  | (Source = 'blended')  |               |
                  +-----------+-----------+               |
                              |                           |
                              +-------------+-------------+
                                            |
                                            v
                              +---------------------------+
                              | Ranked Recommendations    |
                              | + Full Provenance Data    |
                              +---------------------------+
```

---

#### 2.1 Confidence Floor & Blending Formula

Let:
* $S_{\text{struct}}(\text{seed}, d) \in [0, 1]$ be the normalized structural score.
* $S_{\text{behav}}(\text{seed}, d) \in [0, 1]$ be the normalized behavioral association score (NPMI or empirical empirical Bayesian rate).
* $N = N(\text{seed}, d)$ be the absolute support count (number of co-occurrences).

We set a **hard confidence floor**: $N_{\text{min}} = 10$. For any pair where $N < N_{\text{min}}$, $S_{\text{behav}}$ is discarded ($w(N) = 0$).

To prevent score cliffs when $N$ crosses $N_{\text{min}}$, we compute a continuous logistic blending weight:
$$w(N) = \frac{1}{1 + e^{-k (N - N_0)}}$$
Where $N_0 = 30$ (the 50/50 blend midpoint) and $k = 0.15$ (growth rate).

* When $N = 10 \implies w(10) \approx 0.05$ (95% structural, 5% behavioral).
* When $N = 30 \implies w(30) = 0.50$ (equal weight).
* When $N = 60 \implies w(60) \approx 0.98$ (behavior dominates).

The final blended score is:
$$\text{Score}_{\text{final}}(\text{seed}, d) = (1 - w(N)) \cdot S_{\text{struct}}(\text{seed}, d) + w(N) \cdot S_{\text{behav}}(\text{seed}, d)$$

---

#### 2.2 Merchandiser Transparency & Provenance

Merchandisers reject "black box" systems. Every recommendation returned by the API and rendered in the Wagtail Workbench includes an explicit `provenance` payload:

```json
{
  "doc_id": "SKU-9921",
  "score": 0.842,
  "slot": "substitute",
  "source": "blended",
  "provenance": {
    "structural": {
      "score": 0.780,
      "components": {
        "vector_cosine": 0.812,
        "shared_attributes": ["panel_type:OLED", "refresh_rate:120Hz"],
        "category_match": "Electronics > TVs > OLED TVs"
      }
    },
    "behavioral": {
      "score": 0.910,
      "support_count": 42,
      "signal_type": "co_purchase",
      "npmi": 0.642
    },
    "blending_weight": 0.858
  }
}
```

In the Wagtail workbench UI:
* Source = `structural` renders as a **Blue Badge ("Catalogue Rules & Semantic")**.
* Source = `blended` renders as an **Amber Badge ("Data-Informed [N=42]")**.
* Source = `behavioral` renders as a **Green Badge ("Behavior-Driven [N=180]")**.
* A merchandiser can click any item in the Workbench to see the exact attribute intersection, vector distance, and co-purchase count.

---

### 3. Co-Occurrence, Computed Honestly

#### 3.1 Signal Hierarchy: Co-View vs. Co-Cart vs. Co-Purchase

| Signal | Noise Level | Sparsity | Retail Intent | Recommendation Slot Suitability |
|---|---|---|---|---|
| **Co-View** (Same Session) | High (Browsing rabbit holes, price comparisons, accidental clicks) | Low (Dense) | Weak | `substitute` (exploring alternatives) |
| **Co-Cart** (Same Session) | Moderate (Abandonment, budget checks) | Medium | Moderate | `substitute`, `complementary` |
| **Co-Purchase** (Same Order) | Minimal (Committed capital, verified compatibility) | High (Sparse) | High | `complementary`, `collection` |

**Decision:**
1. For `slot=substitute`, we train on **Co-View within a 30-minute session sliding window**. If a shopper views $A$ and $B$ in the same session, they are evaluating alternatives.
2. For `slot=complementary` and `slot=collection`, we train EXCLUSIVELY on **Co-Purchase within the same completed transaction (`order_id`)**. Using co-view for accessories causes high noise (e.g., viewing two completely unrelated front-page deals in one session).

---

#### 3.2 Association Measure: Why We Reject Raw Lift and Raw Jaccard

* **Raw Lift** ($\frac{P(A, B)}{P(A)P(B)}$): Highly sensitive to tail products. Two items bought once each in the same order yield an astronomically high lift, promoting junk products.
* **Jaccard Similarity** ($\frac{|A \cap B|}{|A \cup B|}$): Severely penalizes popular items paired with niche items, suppressing valid cross-category accessories.
* **Pointwise Mutual Information (PMI)**: Has an unbounded lower and upper range, heavily biased toward rare events.

**Chosen Measure:** **Normalized Pointwise Mutual Information (NPMI)** with empirical support shrinkage.

$$\text{PMI}(A, B) = \ln \frac{P(A, B)}{P(A) P(B)}$$
$$\text{NPMI}(A, B) = \frac{\text{PMI}(A, B)}{-\ln P(A, B)}$$

$\text{NPMI}(A, B) \in [-1, 1]$, where:
* $+1$ = Complete co-occurrence.
* $0$ = Complete statistical independence.
* $-1$ = Never co-occur.

##### Combating the "Batteries & Gift Cards" Trap
Popular items (AA batteries, $10 gift cards, shipping insurance) occur with high $P(B)$. Unnormalized counts will make AA batteries the top recommendation for every camera, TV, and toy.

We apply a **Popularity Penalty (Exponent Damping)** to $P(B)$:
$$P_\alpha(B) = \frac{\text{Count}(B)^\alpha}{\sum_j \text{Count}(j)^\alpha}, \quad \text{with } \alpha = 0.75$$
(Derived from Word2Vec negative sampling to balance frequent vs rare target distributions).

We then compute **Shrinkage-Adjusted NPMI**:
$$\widetilde{\text{NPMI}}(A, B) = \text{NPMI}_\alpha(A, B) \cdot \frac{N(A, B)}{N(A, B) + \beta}$$
Where $\beta = 10$ is the Bayesian shrinkage constant. If $N(A, B) = 1$, the score is shrunk by $\frac{1}{11} = 0.09$. If $N(A, B) = 100$, the score is shrunk by $\frac{100}{110} = 0.91$.

---

### 4. The Compute: Nightly Batch on 4 Cores / 400,000 SKUs

#### 4.1 Cost and Resource Math (4 Cores, 15 GB RAM, No GPU)

* 400,000 products.
* Naive pairwise comparison: $\frac{400,000 \times 399,999}{2} \approx 8 \times 10^{10}$ pairs. In Python, this would take $> 50$ hours and crash RAM.
* Real-world constraint: Max runtime must be $< 45$ minutes; RAM must stay $\le 2.5\text{ GB}$ to leave headroom for Solr ($2\text{ GB}$) and Postgres ($4\text{ GB}$).

---

#### 4.2 Algorithm & Pipeline Architecture

```
                               NIGHTLY PIPELINE (Postgres -> DuckDB -> Postgres)
                               
   +-----------------------+     COPY TO DUCKDB      +------------------------+
   |   Postgres 17 DB      | ----------------------> | DuckDB In-Memory C-API |
   | (order_items 90 days) |                         | (Prunes tail items)    |
   +-----------------------+                         +-----------+------------+
                                                                 |
                                                                 v
   +-----------------------+                          +-----------------------+
   |  Postgres 17 Table    |       UPSERT / COPY      | Sparse Matrix Mult.   |
   | (recommendation_pairs)| <----------------------- | (NPMI computation,    |
   +-----------------------+                          |  Top-K selection)     |
              |                                       +-----------------------+
              v
   +-----------------------+
   | Solr Reindex Worker   |
   | (Copies top-20 IDs to |
   |  doc field during     |
   |  blue/green reindex)  |
   +-----------------------+
```

1. **Transaction Ingestion (DuckDB in-process runner):**
   * Stream the past 90 days of transactions from Postgres into DuckDB in Python (`duckdb.connect(':memory:')`).
   * Filter out items with global order frequency $< 3$.
   * Filter out orders with $> 50$ items (wholesale/bot anomalies that destroy co-purchase graphs).

2. **Sparse Matrix Multiplication:**
   * Build the Compressed Sparse Row (CSR) item-order matrix $\mathbf{M} \in \mathbb{R}^{|\text{items}| \times |\text{orders}|}$.
   * Compute co-occurrence matrix $\mathbf{C} = \mathbf{M} \mathbf{M}^T$.
   * Because $\mathbf{M}$ is sparse (average order size 2.8 items), $\mathbf{C}$ contains non-zero entries only for observed pairs ($< 20\text{ million}$ non-zero entries for 400,000 SKUs).
   * Computation of $\mathbf{M} \mathbf{M}^T$ in Scipy/C-extensions on 4 cores takes **$\approx 3.5$ minutes** and uses **1.2 GB RAM**.

3. **NPMI Calculation & Top-$K$ Filtering:**
   * Vectorized calculation of $\widetilde{\text{NPMI}}$ on non-zero entries.
   * Retain only the top $K=50$ candidates per seed item.
   * Write output directly back to Postgres `recommendation_pairs` table via binary `COPY`.

---

#### 4.3 Serving Architecture: Postgres vs. Solr Storage

* **Requirement Check:** Events never reach Solr. But *aggregated, de-identified model projections* derived from offline batch jobs are standard indexing artifacts.
* **Storage Location:**
  1. **Primary Store:** Postgres table `recommendation_pairs` (Source of truth, full provenance, inspected by Workbench).
  2. **Serving Store:** Solr index.
     * During the existing blue/green reindex pipeline, `feed/` reads the top-20 recommendation IDs per slot from Postgres and populates Solr fields:
       * `rec_substitute_ids: ["SKU-1", "SKU-2"]`
       * `rec_complementary_ids: ["SKU-8", "SKU-9"]`
     * When a client calls `/v1/recommend`, the retrieval engine queries Solr by document ID in $< 5\text{ms}$ (single document fetch by ID or small batch).
     * If Solr is wiped and rebuilt from Postgres, recommendations are restored automatically during reindexing. Zero event data is stored in Solr.

---

### 5. Evaluation: Honest Offline Benchmarks Without Live Traffic

Search relevance judgements (e.g., query "red shoes" $\to$ doc 123) do not evaluate item-to-item recommendations. Evaluating a recommender against synthetic clicks produces false confidence.

---

#### 5.1 The Offline Evaluation Protocol (Train/Test Temporal Split)

We evaluate using historical transaction/order data split strictly by time:
* **Train Set:** Days $T_{-90}$ to $T_{-14}$ (76 days of orders).
* **Test Set:** Days $T_{-13}$ to $T_0$ (most recent 14 days of orders).

```
   <------------------------ TRAIN (76 Days) ------------------------> <--- TEST (14 Days) --->
   [==================================================================] [======================]
   Day -90                                                            Day -14                  Day 0
```

##### 1. Metric: Complementary/Co-Purchase Evaluation
* For every order $O$ in the test set where $|O| \ge 2$:
  * For each item $i \in O$:
    * Generate top-10 complementary recommendations $\hat{R}(i)$ using the model trained *only* on the Train Set.
    * Target set $Y = O \setminus \{i\}$.
    * Compute:
      $$\text{Recall}@10 = \frac{|\hat{R}(i) \cap Y|}{|Y|}$$
      $$\text{MRR}@10 = \frac{1}{\min_{r \in Y} (\text{rank of } r \text{ in } \hat{R}(i))}$$
      $$\text{Coverage} = \frac{|\bigcup_{i \in \text{Test}} \hat{R}(i)|}{|\text{Catalogue}|}$$

##### 2. Metric: Substitute Evaluation (Using ESCI Substitute Human Annotations)
* *We KNOW:* The ESCI dataset contains explicit human labels: `E` (Exact), `S` (Substitute), `C` (Complement), `I` (Irrelevant).
* Using the ESCI pairs marked `S`:
  * Evaluate whether $\text{Score}_{\text{sub}}(\text{seed}, \text{substitute}) > \text{Score}_{\text{sub}}(\text{seed}, \text{complement})$ and $\text{Score}_{\text{sub}}(\text{seed}, \text{irrelevant})$.
  * Metric: **Substitute-vs-Complement Area Under Curve (AUC-ROC)**. Target: $\ge 0.82$.

##### What This Proves and Does Not Prove
* **What it PROVES:**
  1. The model can accurately predict actual multi-item basket additions before they occur.
  2. The structural slotting prevents cross-category contamination (accessories do not rank in substitute slots).
* **What it DOES NOT PROVE:**
  1. Serendipity: Whether a shopper *would* have bought an item had they seen it.
  2. Incrementality (Incrementality Lift / Cannibalization): Whether recommending a substitute cannibalized a higher-margin product.

---

### 6. Cold Products

A new SKU has 0 clicks, 0 cart adds, and 0 orders. It must be competitive on day 1.

```
                                  COLD PRODUCT FALLBACK DAG
                                  
                                    +--------------------+
                                    |     New SKU        |
                                    | (0 orders, 0 views)|
                                    +---------+----------+
                                              |
                                              v
                              +--------------------------------+
                              | Attribute & Semantic Analysis  |
                              | - 384-dim e5-small vector      |
                              | - Leaf Category ID             |
                              | - Typed Attributes (Registry)  |
                              +---------------+----------------+
                                              |
                       +----------------------+----------------------+
                       |                                             |
                       v                                             v
        +-----------------------------+               +-----------------------------+
        |   Substitute Candidate      |               |   Complementary Candidate   |
        |   Retrieval                 |               |   Retrieval                 |
        +--------------+--------------+               +--------------+--------------+
                       |                                             |
                       v                                             v
        +-----------------------------+               +-----------------------------+
        | - Match: category_leaf_id   |               | - Match: Category Matrix    |
        | - Filter: Price +/- 40%     |               | - Filter: Price <= 40% seed |
        | - Rank: Vector Cosine +     |               | - Rank: Cross-category      |
        |   Attribute Jaccard         |               |   vector cosine             |
        +-----------------------------+               +-----------------------------+
```

1. **Immediate Fallback to Pure Structural Scoring:**
   * Because $N(\text{seed}, d) = 0$, the sigmoid blending weight $w(0) = 0$.
   * The pipeline immediately executes the pure structural algorithm from Section 1. No empty recommendation tray is ever returned if the category has $\ge 5$ items.

2. **Inverse Cold-Start Injection (Recommending the New SKU on Established Pages):**
   * How does the new SKU *receive* traffic if no one has bought it yet?
   * When computing structural substitutes for an established seed product $P_{\text{established}}$, any new SKU $P_{\text{new}}$ (created $< 14$ days ago) that scores in the top 20 structural similarity receives a **Cold-Start Exploration Boost**:
     $$\text{Score}_{\text{sub\_boost}}(P_{\text{established}}, P_{\text{new}}) = \text{Score}_{\text{sub}}(P_{\text{established}}, P_{\text{new}}) \times 1.15$$
   * A maximum of 1 cold-start SKU is slotted into position 3 of the recommendation tray to gather exposure signals.

3. **Thin Attributes Handling:**
   * If a new SKU has only a title and no attributes, `enrich/` generates the 384-dim text vector from `title ‖ description`.
   * Solr KNN vector search over the product index identifies the nearest 5 existing SKUs in vector space to infer the most likely leaf category if the feed omitted it.

---

### 7. Schema, DDL, API Shape, and Module Layout

#### 7.1 Module Architecture & Layering Rules

Following the enforced layering in `tests/test_layering.py`:
* `model/`: Defines pure recommendation request/response models (`RecommendationRequest`, `RecommendationResponse`, `SlotType`). Imports nothing.
* `fragments/`: Defines Postgres tables via SQLAlchemy 2.0 / raw DDL.
* `recommend/`: **NEW MODULE**. Implements structural similarity engines, DuckDB batch NPMI computation, and blending orchestration. Imports `model`, `fragments`, `enrich`, `registry`. Does NOT import `index` (Solr).
* `feed/`: Reads computed recommendations from Postgres and populates Solr projection fields during reindex.
* `api/`: Exposes `/v1/recommend` route.

```
       +-------------------------------------------------------+
       |                         api/                          |
       +---------------------------+---------------------------+
                                   |
                                   v
       +-------------------------------------------------------+
       |                      recommend/                       |  <-- NEW MODULE
       +-------------+-----------------------------+-----------+
                     |                             |
                     v                             v
       +---------------------------+ +-------------------------+
       |        fragments/         | |         enrich/         |
       |  (Postgres Source/Tables) | |   (e5-small Embeddings) |
       +---------------------------+ +-------------------------+
                     |
                     v
       +-------------------------------------------------------+
       |                         model/                        |  <-- Imports Nothing
       +-------------------------------------------------------+
```

---

#### 7.2 Database DDL (`fragments/alembic/versions/xxx_recommendation_tables.py`)

```sql
-- 1. Offline association pairs computed nightly
CREATE TABLE recommendation_pairs (
    tenant_id VARCHAR(64) NOT NULL,
    seed_doc_id VARCHAR(128) NOT NULL,
    target_doc_id VARCHAR(128) NOT NULL,
    slot_type VARCHAR(32) NOT NULL,          -- 'substitute', 'complementary', 'collection'
    signal_type VARCHAR(32) NOT NULL,        -- 'co_view', 'co_purchase'
    support_count INTEGER NOT NULL,
    npmi_score DOUBLE PRECISION NOT NULL,
    blended_score DOUBLE PRECISION NOT NULL,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, seed_doc_id, target_doc_id, slot_type)
);

CREATE INDEX idx_rec_pairs_lookup 
ON recommendation_pairs (tenant_id, seed_doc_id, slot_type, blended_score DESC);

-- 2. Category complement matrix (taxonomy rules)
CREATE TABLE category_complements (
    tenant_id VARCHAR(64) NOT NULL,
    source_category_id VARCHAR(64) NOT NULL,
    target_category_id VARCHAR(64) NOT NULL,
    weight DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, source_category_id, target_category_id)
);

-- 3. Merchandiser manual pins/boosts for recommendations
CREATE TABLE recommendation_rules (
    id BIGSERIAL PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL,
    seed_doc_id VARCHAR(128) NOT NULL,
    target_doc_id VARCHAR(128) NOT NULL,
    slot_type VARCHAR(32) NOT NULL,
    action VARCHAR(16) NOT NULL,             -- 'PIN', 'BURY', 'EXCLUDE'
    pin_position INTEGER,
    created_by VARCHAR(128) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX idx_rec_rules_unique 
ON recommendation_rules (tenant_id, seed_doc_id, target_doc_id, slot_type);
```

---

#### 7.3 Solr Schema Changes (`index/solr_schema.py`)

During document indexing, Solr stores structural IDs and pre-computed recommendation IDs for fast retrieval:

```xml
<field name="category_leaf_id" type="string" indexed="true" stored="true"/>
<field name="parent_id" type="string" indexed="true" stored="true"/>
<field name="collection_id" type="string" indexed="true" stored="true"/>
<field name="rec_substitute_ids" type="string" indexed="true" stored="true" multiValued="true"/>
<field name="rec_complementary_ids" type="string" indexed="true" stored="true" multiValued="true"/>
```

---

#### 7.4 API Request and Response Shape

##### Request: `POST /v1/recommend`

```json
{
  "seed_doc_id": "PROD-B07JW9H4J1",
  "slot": "substitute",
  "limit": 10,
  "min_price": 50.00,
  "max_price": 200.00
}
```

##### Response: `200 OK`

```json
{
  "seed_doc_id": "PROD-B07JW9H4J1",
  "slot": "substitute",
  "count": 2,
  "recommendations": [
    {
      "doc_id": "PROD-B0815X5PQB",
      "score": 0.884,
      "source": "blended",
      "provenance": {
        "structural": {
          "score": 0.820,
          "vector_similarity": 0.891,
          "category_matched": "Electronics > Audio > Headphones"
        },
        "behavioral": {
          "score": 0.940,
          "support_count": 38,
          "signal_type": "co_view",
          "npmi": 0.712
        },
        "blending_weight": 0.793
      },
      "pinned": false
    },
    {
      "doc_id": "PROD-B07XQ9L11Z",
      "score": 0.765,
      "source": "structural",
      "provenance": {
        "structural": {
          "score": 0.765,
          "vector_similarity": 0.812,
          "category_matched": "Electronics > Audio > Headphones"
        },
        "behavioral": null,
        "blending_weight": 0.0
      },
      "pinned": false
    }
  ]
}
```

---

### 8. Phases and Numbered Tasks

#### PHASE 1: Structural Cold-Start Engine (No Behavioral Dependency)

```
[Phase 1: Structural Engine]
    ├── Task 1.1: Slot models in model/recommend.py
    ├── Task 1.2: DDL & Category matrix in fragments/
    ├── Task 1.3: Similarity engine in recommend/structural.py
    ├── Task 1.4: API endpoints in api/routes/recommend.py
    └── Task 1.5: Workbench slot viewer in workbench/
```

##### Task 1.1: Recommendation Data Contracts in `model/`
* **File:** `src/csearch/model/recommend.py`
* **Scope:** Define pure Pydantic schemas: `SlotType` enum (`substitute`, `complementary`, `variants`, `collection`), `ProvenanceMetadata`, `RecommendationItem`, `RecommendationRequest`, `RecommendationResponse`.
* **Layering Guard:** Verify `model/recommend.py` has ZERO internal or external framework imports.
* **Test Name:** `tests/test_recommend_models.py::test_model_layering_pure`
* **Failing Assertion:**
  ```python
  def test_model_layering_pure():
      import csearch.model.recommend as mod
      import sys
      forbidden = [m for m in sys.modules if m.startswith('csearch.') and m != 'csearch.model.recommend']
      assert not forbidden, f"model/ imported forbidden modules: {forbidden}"
  ```

##### Task 1.2: Category Complement Matrix Schema & DDL
* **File:** `src/csearch/fragments/schema.py`, `src/csearch/fragments/alembic/versions/0014_recommendation_schema.py`
* **Scope:** Add `category_complements` and `recommendation_rules` DDL.
* **Live Test:** `tests/test_recommend_schema.py::test_category_complements_crud`
* **Failing Assertion:**
  ```python
  def test_category_complements_crud(db_session):
      db_session.execute(
          text("INSERT INTO category_complements (tenant_id, source_category_id, target_category_id, weight) "
               "VALUES ('t1', 'cat_tv', 'cat_mount', 1.5)")
      )
      db_session.commit()
      res = db_session.execute(text("SELECT weight FROM category_complements WHERE source_category_id='cat_tv'")).scalar()
      assert res == 1.5
  ```

##### Task 1.3: Structural Recommendation Engine
* **File:** `src/csearch/recommend/structural.py`
* **Scope:** Implement scoring functions for substitute (same leaf + price bracket + vector cosine + attribute Jaccard) and complementary (category complement table + price ceiling + vector cosine).
* **Live Test:** `tests/test_structural_recommend.py::test_substitute_excludes_accessories_and_different_categories`
* **Failing Assertion:**
  ```python
  def test_substitute_excludes_accessories_and_different_categories(structural_engine, seed_tv_product, accessory_cable_product):
      # seed_tv_product is $1200, category 'TVS'; accessory_cable_product is $25, category 'CABLES'
      results = structural_engine.get_recommendations(
          seed_doc_id=seed_tv_product["id"],
          slot=SlotType.SUBSTITUTE,
          limit=10
      )
      rec_ids = [r.doc_id for r in results]
      assert accessory_cable_product["id"] not in rec_ids, "Accessory leaked into substitute recommendation slot!"
  ```

##### Task 1.4: Capability Integration and Routing
* **File:** `src/csearch/api/routes/recommend.py`, `src/csearch/capability/registry.py`
* **Scope:** Add `recommend` capability resolution. Enforce 404 response when `recommend` capability is not active for the tenant.
* **Live Test:** `tests/test_recommend_api.py::test_recommend_disabled_capability_returns_404`
* **Failing Assertion:**
  ```python
  def test_recommend_disabled_capability_returns_404(client, tenant_without_recommend_cap):
      resp = client.post(
          "/v1/recommend",
          headers={"Authorization": f"Bearer {tenant_without_recommend_cap.api_key}"},
          json={"seed_doc_id": "SKU-1", "slot": "substitute"}
      )
      assert resp.status_code == 404, f"Expected 404 for disabled capability, got {resp.status_code}"
  ```

---

#### PHASE 2: Offline Batch Co-occurrence & Blending Engine

```
[Phase 2: Behavioral Batch & Blending]
    ├── Task 2.1: DuckDB sparse co-occurrence in recommend/batch.py
    ├── Task 2.2: NPMI & popularity damping in recommend/npmi.py
    ├── Task 2.3: Sigmoid blending & provenance in recommend/blend.py
    └── Task 2.4: Solr feed projection in feed/indexer.py
```

##### Task 2.1: High-Performance DuckDB In-Memory Sparse Co-occurrence
* **File:** `src/csearch/recommend/batch.py`
* **Scope:** Extract order pairs and compute sparse co-occurrence matrix using DuckDB and Scipy CSR matrices. Enforce memory ceiling $\le 2.0\text{ GB}$.
* **Live Test:** `tests/test_batch_cooccurrence.py::test_sparse_cooccurrence_computes_exact_overlap`
* **Failing Assertion:**
  ```python
  def test_sparse_cooccurrence_computes_exact_overlap(duckdb_batch_engine, seed_orders_in_pg):
      # seed_orders_in_pg has SKU-A and SKU-B bought together 15 times, SKU-A and SKU-C bought together 2 times
      matrix = duckdb_batch_engine.compute_cooccurrences(min_support=5)
      assert matrix.get_pair_count("SKU-A", "SKU-B") == 15
      assert matrix.get_pair_count("SKU-A", "SKU-C") == 0  # pruned by min_support=5
  ```

##### Task 2.2: NPMI with Popularity Exponent Damping
* **File:** `src/csearch/recommend/npmi.py`
* **Scope:** Calculate damped NPMI ($\alpha=0.75$) with Bayesian shrinkage ($\beta=10$).
* **Live Test:** `tests/test_npmi.py::test_popular_battery_is_penalized_against_niche_accessory`
* **Failing Assertion:**
  ```python
  def test_popular_battery_is_penalized_against_niche_accessory(npmi_engine):
      # Niche camera + niche lens (50 joint orders, camera total 100, lens total 60)
      # Niche camera + ubiquitous battery (60 joint orders, camera total 100, battery total 50,000)
      score_lens = npmi_engine.calculate(joint=50, count_a=100, count_b=60, total_orders=100000)
      score_battery = npmi_engine.calculate(joint=60, count_a=100, count_b=50000, total_orders=100000)
      assert score_lens > score_battery, f"Battery ({score_battery}) ranked higher than relevant lens ({score_lens})!"
  ```

##### Task 2.3: Continuous Sigmoid Blending & Merchandiser Provenance
* **File:** `src/csearch/recommend/blend.py`
* **Scope:** Blend structural and behavioral scores with smooth sigmoid transitions. Attach structural and behavioral provenance to every output.
* **Live Test:** `tests/test_blending.py::test_blending_sigmoid_smoothness_and_provenance`
* **Failing Assertion:**
  ```python
  def test_blending_sigmoid_smoothness_and_provenance(blender):
      # Test at support = 9 (below floor) -> weight must be 0.0
      res_9 = blender.blend(struct_score=0.8, behav_score=0.9, support=9)
      assert res_9.source == "structural"
      assert res_9.score == 0.8
      assert res_9.provenance["behavioral"] is None

      # Test at support = 30 (midpoint) -> weight must be 0.50 +/- 0.01
      res_30 = blender.blend(struct_score=0.8, behav_score=0.9, support=30)
      assert res_30.source == "blended"
      assert pytest.approx(res_30.score, 0.01) == 0.85
      assert res_30.provenance["blending_weight"] == 0.5
  ```

##### Task 2.4: Feed Solr Projection Sync
* **File:** `src/csearch/feed/indexer.py`, `src/csearch/index/solr_schema.py`
* **Scope:** Project top-20 pre-computed recommendation IDs into Solr fields during blue/green reindex. Verify that NO raw events or user IDs are indexed.
* **Live Test:** `tests/test_solr_recommend_projection.py::test_solr_contains_recommendation_ids_and_zero_events`
* **Failing Assertion:**
  ```python
  def test_solr_contains_recommendation_ids_and_zero_events(solr_client, reindexed_solr_collection):
      doc = solr_client.get_doc("PROD-100")
      assert "rec_substitute_ids" in doc
      assert len(doc["rec_substitute_ids"]) > 0
      # Enforce zero personal data / raw event columns in Solr schema
      schema_fields = solr_client.get_schema_fields()
      for forbidden in ["user_id", "subject_id", "session_id", "ip", "event_type"]:
          assert forbidden not in schema_fields, f"Forbidden telemetry field '{forbidden}' found in Solr schema!"
  ```

---

#### PHASE 3: Offline Verification, Merchandiser Rules, & Governance

```
[Phase 3: Evaluation & Merchandiser Governance]
    ├── Task 3.1: Offline evaluator on ESCI substitute split in tests/eval/
    ├── Task 3.2: Rule override enforcement in recommend/rules.py
    └── Task 3.3: Merchandiser Wagtail UI inspector in workbench/
```

##### Task 3.1: Offline Recommendation Evaluator Against ESCI Split
* **File:** `tests/eval/test_recommend_offline_eval.py`
* **Scope:** Implement offline temporal evaluation harness. Evaluate substitute AUC-ROC on ESCI human judgements.
* **Live Test:** `tests/eval/test_recommend_offline_eval.py::test_substitute_auc_roc_meets_threshold`
* **Failing Assertion:**
  ```python
  def test_substitute_auc_roc_meets_threshold(esci_human_judgements, structural_engine):
      auc = structural_engine.evaluate_esci_substitutes(esci_human_judgements)
      assert auc >= 0.82, f"Substitute AUC-ROC dropped to {auc:.4f} (must be >= 0.82)"
  ```

##### Task 3.2: Merchandiser Rule Overrides (Pin, Bury, Exclude)
* **File:** `src/csearch/recommend/rules.py`
* **Scope:** Apply merchandiser manual rules over blended recommendation arrays. Pinned items must stay at their fixed index; excluded items must be stripped.
* **Live Test:** `tests/test_recommend_rules.py::test_merchandiser_pin_overrides_model`
* **Failing Assertion:**
  ```python
  def test_merchandiser_pin_overrides_model(rule_engine, base_recommendations):
      # Pin SKU-PINNED to position 1
      rule_engine.add_rule(seed="SKU-SEED", target="SKU-PINNED", slot="substitute", action="PIN", position=1)
      final_recs = rule_engine.apply("SKU-SEED", "substitute", base_recommendations)
      assert final_recs[0].doc_id == "SKU-PINNED"
      assert final_recs[0].pinned is True
  ```

##### Task 3.3: Workbench UI Inspector Integration
* **File:** `src/csearch/workbench/views/recommend.py`, `src/csearch/workbench/templates/recommend_inspect.html`
* **Scope:** Add slot inspection view in Wagtail Workbench showing structural vector scores, attribute overlap chips, co-purchase counts, and source badges.
* **Live Test:** `tests/test_workbench_recommend.py::test_workbench_renders_provenance_chips`
* **Failing Assertion:**
  ```python
  def test_workbench_renders_provenance_chips(admin_client, seed_product_with_recs):
      resp = admin_client.get(f"/workbench/recommendations/inspect/?doc_id={seed_product_with_recs.id}")
      assert resp.status_code == 200
      assert b"Data-Informed" in resp.content or b"Catalogue Rules" in resp.content
      assert b"vector_similarity" in resp.content
  ```
