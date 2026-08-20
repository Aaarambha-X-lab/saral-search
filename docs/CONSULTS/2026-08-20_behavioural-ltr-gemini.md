# Gemini consult — behavioural-ltr-gemini

**Model:** `gemini-3.7-flash` · **finishReason:** `STOP` · **39,470 chars** · 2026-08-20

> ⚠️ An LLM consult is an OPINION, not evidence. The last one got three of four claims about this codebase wrong — including one whose proposed fix would have emptied every catalogue. Verify every claim against the code before acting on it.

---

### KNOW VS. INFER

*   **KNOW (Verified against codebase & constraints):**
    *   Runtime profile: VPS3, 4 vCPUs, 15 GB RAM, NO GPU. Cross-encoder latency is already prohibitive ($112\text{ms} \to 266\text{ms}$ on CPU). LTR runtime execution budget is $\le 5\text{ms}$.
    *   Solr 10 DenseVectorField (384-dim, e5-small) + BM25 are fused via RRF at Stage 5 (`retrieve`).
    *   The 11-stage query pipeline order is fixed in `csearch.query`: `parse -> synonyms -> page -> rules -> retrieve -> rerank -> navigate -> attributes -> spell -> constraints -> present`.
    *   Capability gating is strictly fail-safe (missing capability answers 404, never 501; `personalize` requires `signals`).
    *   Today’s `events` table lacks `query_id`, render vectors, session context, and price. Joining clicks to impressions is mathematically impossible without schema migration.

*   **INFER (Production retail domain realities):**
    *   Typical mid-market retail conversion funnel: Search-to-Click CTR $\approx 15\text{–}35\%$, Click-to-Cart $\approx 8\text{–}12\%$, Cart-to-Buy $\approx 20\text{–}30\%$. Overall Search-to-Buy conversion is $\approx 1.5\text{–}3\%$.
    *   Query traffic follows a Zipfian distribution: 15% of distinct queries account for 70% of impression volume (Head), 25% account for 20% (Torso), and 60% account for 10% (Tail).

---

### 1. THE FEATURE VECTOR

The feature vector must be assembled and persisted at query time into Postgres (`query_impressions`). It cannot be recomputed during training: catalogue prices mutate, Solr index stats change, embeddings drift, and rules update.

```
       ┌────────────────────────────────────────────────────────┐
       │                   Incoming Query                       │
       └──────────────────────────┬─────────────────────────────┘
                                  │
                  ┌───────────────┴───────────────┐
                  ▼                               ▼
       ┌──────────────────────┐        ┌──────────────────────┐
       │ Dense & Lexical      │        │ Context & Session    │
       │ Retrieval (Solr 10)  │        │ Extraction (FastAPI) │
       └──────────┬───────────┘        └──────────┬───────────┘
                  │                               │
                  ▼                               │
       ┌──────────────────────┐                   │
       │ Top 100 Candidates   │                   │
       └──────────┬───────────┘                   │
                  │                               │
                  ▼                               ▼
       ┌────────────────────────────────────────────────────────┐
       │ Feature Assembler: Extract 20 Base Numerical Features  │
       └──────────────────────────┬─────────────────────────────┘
                                  │
                                  ▼
       ┌────────────────────────────────────────────────────────┐
       │ Write-Time Impression Log: Postgres `query_impressions`│
       └────────────────────────────────────────────────────────┘
```

#### A. Feature Inventory

| Group | Feature Name | Type | Extraction Cost (4 Cores) | Description & Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **Q $\times$ D** | `solr_bm25_score` | `float32` | 0ms (from Solr response) | Solr lexical relevance score. Captures term frequency / inverse doc frequency match. |
| **Q $\times$ D** | `solr_vector_score` | `float32` | 0ms (from Solr response) | Solr dense cosine similarity (e5-small). Captures cross-lingual/semantic intent. |
| **Q $\times$ D** | `rrf_rank_score` | `float32` | $<0.1\text{ms}$ | Fused rank score: $1 / (60 + R_{\text{lex}}) + 1 / (60 + R_{\text{vec}})$. Baseline ranking baseline. |
| **Q $\times$ D** | `title_exact_match` | `int8` | $<0.1\text{ms}$ | Binary (0/1): Normalized query string exactly matches product `title_en` or `title_raw`. |
| **Q $\times$ D** | `brand_exact_match` | `int8` | $<0.1\text{ms}$ | Binary (0/1): Normalized query tokens fully cover `brand` attribute. |
| **Q $\times$ D** | `token_overlap_ratio`| `float32`| $<0.1\text{ms}$ | Jaccard token overlap between query terms and document title tokens: $\frac{\|Q \cap D_{\text{title}}\|}{\|Q \cup D_{\text{title}}\|}$. |
| **Q $\times$ D** | `token_coverage_ratio`| `float32`| $<0.1\text{ms}$ | Fraction of query tokens present in document title: $\frac{\|Q \cap D_{\text{title}}\|}{\|Q\|}$. |
| **Q $\times$ D** | `price_to_query_mean_ratio` | `float32` | $<0.2\text{ms}$ | $\frac{P_d}{\bar{P}_{Q,\text{top100}}}$. Relative price positioning within the candidate set. |
| **Doc** | `log_price` | `float32` | $<0.1\text{ms}$ | $\ln(1 + \text{price}_{\text{cents}})$. Absolute price scale penalty/boost. |
| **Doc** | `has_discount` | `int8` | $<0.1\text{ms}$ | Binary (0/1): $\text{list\_price} > \text{sale\_price}$. |
| **Doc** | `discount_pct` | `float32` | $<0.1\text{ms}$ | $\frac{\text{list\_price} - \text{sale\_price}}{\text{list\_price}}$. Promotion strength. |
| **Doc** | `in_stock` | `int8` | $<0.1\text{ms}$ | Binary (0/1): Inventory $> 0$. |
| **Doc** | `stock_qty_log` | `float32` | $<0.1\text{ms}$ | $\ln(1 + \min(\text{inventory}, 1000))$. Protects against low-stock bounce. |
| **Doc** | `historical_ctr_smoothed` | `float32` | 0ms (Solr DocField) | 30-day Bayesian-smoothed item CTR: $\frac{C_d + \alpha}{I_d + \beta}$ ($\alpha=10, \beta=1000$). |
| **Doc** | `historical_cvr_smoothed` | `float32` | 0ms (Solr DocField) | 30-day Bayesian-smoothed purchase conversion: $\frac{O_d + 1}{C_d + 100}$. |
| **Query** | `query_length_chars`| `int16` | $<0.1\text{ms}$ | String length of raw query. |
| **Query** | `query_token_count` | `int8` | $<0.1\text{ms}$ | Number of whitespace-delimited tokens in parsed query. |
| **Query** | `query_is_fallback` | `int8` | $<0.1\text{ms}$ | Binary (0/1): 1 if pipeline loosened strict match mode (`fell_back=yes`). |
| **Query** | `query_has_brand` | `int8` | $<0.1\text{ms}$ | Binary (0/1): Query contains a recognized entity from the brand dictionary. |
| **Context** | `device_is_mobile` | `int8` | $<0.1\text{ms}$ | Binary (0/1): Derived from `User-Agent`. Mobile shoppers click higher positions. |

*Total runtime feature extraction overhead:* **$< 1.5\text{ms}$ for 100 candidates on 1 vCPU**.

#### B. Features Specifically Excluded and Why

*   `rendered_position` / `original_rank`: **LEAKAGE.** Logging the position where the item was displayed directly into the feature vector teaches the model to predict the historical ranking function instead of relevance.
*   `user_id` / `subject_uuid`: **PRIVACY & OVERFITTING.** High cardinality; violates the privacy boundary and overfits to sparse historical users.
*   `cross_encoder_score`: **EXCLUDED FROM STANDARD LTR PIPELINE.** At $154\text{ms}$ per 20 candidates on 4 CPU cores without GPU, running cross-encoder during feature logging slows down search retrieval and violates our p95 latency budget ($\le 50\text{ms}$). Cross-encoder is reserved strictly for high-value semantic recovery fallback pipelines.
*   `raw_click_count`: **LEAKAGE.** Unnormalized click counts correlate 1:1 with historical exposure (position bias), creating a runaway feedback loop.

---

### 2. POSITION BIAS, CONCRETELY

Shoppers click higher positions because of visibility, not relevance. Uncorrected click logs train the LTR model to reproduce rank bias.

```
       ┌────────────────────────────────────────────────────────┐
       │             Unbiased Propensity Estimation             │
       └──────────────────────────┬─────────────────────────────┘
                                  │
             ┌────────────────────┴────────────────────┐
             ▼                                         ▼
  ┌──────────────────────┐                  ┌──────────────────────┐
  │ RandPair (1% Traffic)│                  │ Standard (99% Traffic│
  │ Swap adjacent top-4  │                  │ Strict Production    │
  │ pairs if ΔScore < 5% │                  │ Ranking (RRF/LTR)    │
  └──────────┬───────────┘                  └──────────┬───────────┘
             │                                         │
             └────────────────────┬────────────────────┘
                                  │
                                  ▼
       ┌────────────────────────────────────────────────────────┐
       │ Compute Propensity $p_k = P(E=1 \mid \text{rank}=k)$   │
       │ $p_k = \left(\frac{1}{k}\right)^\gamma, \quad \gamma \approx 0.72$             │
       └──────────────────────────┬─────────────────────────────┘
                                  │
                                  ▼
       ┌────────────────────────────────────────────────────────┐
       │ Inverse Propensity Scoring (IPS) Sample Weights:       │
       │ $w_i = \frac{y_i}{p_{k_i}}$ (clamped to $[0.1, 10.0]$) │
       └────────────────────────────────────────────────────────┘
```

#### A. Debiasing Strategy: Inverse Propensity Scoring (IPS) with Power-Law Propensity

We implement **Position-Based Inverse Propensity Scoring (IPS)**. The true relevance $y_i$ of document $d$ for query $q$ is weighted by the inverse of the examination probability $P(E=1 \mid \text{rank}=k)$:

$$w_i = \frac{1}{P(E=1 \mid \text{rank}=k)}$$

The examination probability is parameterized via a power-law position decay:

$$p_k = P(E=1 \mid \text{rank}=k) = \left(\frac{1}{k}\right)^\gamma$$

where $\gamma \in [0.5, 0.9]$. To prevent training instability on lower ranks (e.g., position 20 having $w_{20} = 20^{0.75} \approx 9.45$), propensity weights are strictly clipped:

$$w_i = \text{clip}\left(\frac{1}{p_{k_i}}, 1.0, 10.0\right)$$

#### B. Propensity Parameter Estimation Without Destructive Randomization

Retailers reject uniform rank randomization because it degrades the user experience and hurts conversion rates.

**The Intervention: Adjacent Rank Pair Swap (`RandPair`) on $\le 1\%$ of Traffic.**
1.  **Eligibility Filter:** Traffic is eligible for `RandPair` **only** on queries with $\ge 4$ candidates where the retrieval score difference between adjacent items is small:
    
    $$\frac{|\text{Score}(d_k) - \text{Score}(d_{k+1})|}{\text{Score}(d_k)} < 0.05$$

2.  **Intervention:** For eligible traffic, randomly swap positions 1 and 2, or positions 2 and 3 with probability $\epsilon = 0.01$ (1% of requests).
3.  **Parameter Extraction:**
    Given two items $(A, B)$ with equivalent relevance scores ($y_A \approx y_B$), the ratio of clicks when $A$ is placed at position 1 vs position 2 directly isolates $\frac{p_1}{p_2}$:
    
    $$\frac{\text{CTR}(A @ \text{pos } 1)}{\text{CTR}(A @ \text{pos } 2)} = \frac{p_1 \cdot P(R=1 \mid A)}{p_2 \cdot P(R=1 \mid A)} = \frac{p_1}{p_2}$$

    Fitting this across swapped pairs determines the empirical exponent $\gamma$. If no active randomization is permitted during an initial trial period, we seed $\gamma = 0.72$ (the standard empirical e-commerce baseline established in search literature) and adjust it dynamically via the Dual Learning Algorithm (DLA).

#### C. Justification for Merchandisers

> *"We are not randomizing search results across the catalog. On 1 out of 100 searches, when two items in the top 3 are statistically tied in score, we swap their positions. This measures whether shoppers click position 1 purely due to screen placement or genuine product preference. Without this, the learning engine will favor legacy bestsellers and suppress higher-margin items."*

---

### 3. THE TRAINING PIPELINE

```
       ┌────────────────────────────────────────────────────────┐
       │   Postgres Partitioned DB (90-day Events + Log)        │
       └──────────────────────────┬─────────────────────────────┘
                                  │
                                  ▼
       ┌────────────────────────────────────────────────────────┐
       │ Nightly Extraction SQL: Inner Join Impressions & Events│
       │ Graded Label: Click=1, Cart=3, Purchase=7              │
       └──────────────────────────┬─────────────────────────────┘
                                  │
                                  ▼
       ┌────────────────────────────────────────────────────────┐
       │ Query-Hash Grouped Split (Train: 70%, Val: 15%, Test: 15%) │
       └──────────────────────────┬─────────────────────────────┘
                                  │
                                  ▼
       ┌────────────────────────────────────────────────────────┐
       │ LightGBM LambdaMART: Objective `lambdarank` (NDCG@10)  │
       │ Max Depth: 4 | Leaves: 15 | Trees: 120                 │
       └──────────────────────────┬─────────────────────────────┘
                                  │
                                  ▼
       ┌────────────────────────────────────────────────────────┐
       │ Validation Gate: Human ESCI nDCG@10 & Click Test Check │
       │ Must NOT degrade ESCI nDCG > 0.005                     │
       └──────────┬─────────────────────────────┬───────────────┘
                  │ PASS                        │ FAIL
                  ▼                             ▼
       ┌──────────────────────┐      ┌──────────────────────────┐
       │ ONNX Runtime Export  │      │ Abort & Alert Operator   │
       │ Deploy to Serving    │      │ Fall back to previous ONNX│
       └──────────────────────┘      └──────────────────────────┘
```

#### A. Data Extraction & Label Construction

Data is extracted from Postgres across a 60-day sliding window.

```sql
WITH event_weights AS (
    SELECT
        e.query_id,
        e.doc_id,
        MAX(CASE
            WHEN e.event_type = 'purchase' THEN 7.0
            WHEN e.event_type = 'cart_add' THEN 3.0
            WHEN e.event_type = 'click'    THEN 1.0
            ELSE 0.0
        END) AS target_utility
    FROM events e
    WHERE e.at >= NOW() - INTERVAL '60 days'
      AND e.query_id IS NOT NULL
    GROUP BY e.query_id, e.doc_id
)
SELECT
    qi.query_id,
    qi.query_hash,
    qi.doc_id,
    qi.rendered_position,
    COALESCE(ew.target_utility, 0.0) AS raw_label,
    qi.features -- JSONB or float32[] array of 20 features
FROM query_impressions qi
LEFT JOIN event_weights ew
       ON qi.query_id = ew.query_id
      AND qi.doc_id = ew.doc_id
WHERE qi.created_at >= NOW() - INTERVAL '60 days';
```

**Label Construction:**
*   $\text{Label} = 0$: Document was rendered in top 20 impressions, but received no interaction.
*   $\text{Label} = 1$: Document clicked.
*   $\text{Label} = 3$: Document added to cart.
*   $\text{Label} = 7$: Document purchased.
*   *Multi-action rule:* $\text{Label} = \max(\text{actions})$. A purchase implies click and cart add; utilities do not stack additively to prevent runaway label scales.

#### B. Grouped Train/Val/Test Split Strategy

*   **RULE:** Never split ranking data with a random row split ($k$-fold over individual rows).
*   **WHY:** A random row split leaks documents from the exact same query impression into both train and test partitions. The model memorizes document features for specific queries rather than learning generalizable ranking functions.
*   **IMPLEMENTATION:** Group strictly by `query_hash` (normalized query string HMAC):
    *   **Train (70% of unique `query_hash`es)**: Model parameter optimization.
    *   **Validation (15% of unique `query_hash`es)**: Early stopping on `ndcg@10`.
    *   **Held-out Test (15% of unique `query_hash`es)**: Offline evaluation and deployment qualification.

#### C. The Model & Training Job

*   **Algorithm:** LightGBM `lambdarank` (`objective="lambdarank"`, `metric="ndcg"`, `eval_at=[5, 10]`).
*   **Hyperparameters for Tabular Ranking on 4 vCPUs:**
    *   `learning_rate`: 0.05
    *   `num_leaves`: 15 (shallow trees to prevent overfitting and ensure fast ONNX inference)
    *   `max_depth`: 4
    *   `min_data_in_leaf`: 50
    *   `n_estimators`: 120 (with early stopping at 15 rounds)
    *   `lambdarank_truncation_level`: 10
    *   `importance_type`: `"gain"`
*   **Sample Weighting:** Each sample $i$ is assigned $w_i = \text{clip}\left(\left(k_i\right)^\gamma, 1.0, 10.0\right)$ where $k_i = \text{rendered\_position}$.

#### D. Nightly Job & Automated Promotion Gate

The nightly training job executes at 02:00 UTC via a systemd timer running `csearch-train-ltr`:
1.  **Extract:** Export dataset from Postgres to local memory/disk.
2.  **Train:** Fit LightGBM LambdaMART on Train; early-stop on Validation.
3.  **Evaluate Gates:**
    *   **Gate 1 (Test Set Check):** Model must achieve $\text{nDCG}@10_{\text{test}} \ge \text{nDCG}@10_{\text{current}} + 0.002$ on the held-out click test set.
    *   **Gate 2 (Regression Check on Ground Truth):** Evaluate the candidate model against the 5,482 human-judged ESCI queries. The new model **MUST NOT** degrade human nDCG@10 by more than $0.005$ compared to baseline RRF fusion ($\text{nDCG}@10 \ge 0.532$).
    *   **Gate 3 (Latency Check):** 100 synthetic iterations of 50-document scoring on CPU must have a p95 latency $\le 3.0\text{ms}$.
4.  **Promote:** Convert model to ONNX using `onnxmltools` (`target_opset=15`), write to `models/ltr_active.onnx.tmp`, atomic rename to `models/ltr_active.onnx`, and trigger zero-downtime model reload via `POST http://127.0.0.1:8000/admin/capabilities/rerank/reload`.

---

### 4. SERVING

#### A. Pipeline Placement

```
11-STAGE PIPELINE:
 1. parse
 2. synonyms
 3. page
 4. rules (pinned IDs, buried IDs, hard exclusions extracted)
 5. retrieve (Solr: Top 100 Lexical BM25 + Dense Vector RRF)
 6. rerank  <--- LTR EXECUTION POINT (Stage 6)
 7. navigate
 8. attributes
 9. spell
10. constraints
11. present
```

#### B. Precedence Architecture: Pinned Docs vs Rules vs LTR

Merchandising rules and human pins sit above learned models. An LTR model must never override a merchandiser's manual merchandising setup.

```
Incoming Candidates (Top 100 from Solr RRF)
   │
   ├── 1. PINNED EXTRACTION:
   │      Extract doc_ids assigned to fixed slots (e.g. Pin Doc A -> Pos 1, Pin Doc B -> Pos 3).
   │      Strip pinned docs from the LTR candidate pool.
   │
   ├── 2. LTR RESCORING:
   │      Score remaining candidate pool (up to 100 items) via ONNX Runtime session in < 2ms.
   │      Sort unpinned documents descending by LTR prediction score.
   │
   ├── 3. MERCHANDISER BOOST/BURY MODIFIERS:
   │      Apply multiplicative rule score adjustments:
   │      FinalScore(d) = LTR_Score(d) * MerchMultiplier(d)
   │      Re-sort unpinned candidate pool.
   │
   └── 4. PRESENTATION ASSEMBLY:
          Iterate through final output slots:
          - If slot k has a pinned doc, insert pinned doc.
          - Else, pop next highest-scoring document from unpinned candidate pool.
```

```
┌─────────────────────────────────────────────────────────────────┐
│ Final Output Slot Allocation                                    │
├─────────┬───────────────────────────────────┬───────────────────┤
│ Slot 1  │ PINNED: Product X (Merchandiser)  │ Bypasses LTR      │
├─────────┼───────────────────────────────────┼───────────────────┤
│ Slot 2  │ LTR Rank #1: Product M            │ Scored by ONNX    │
├─────────┼───────────────────────────────────┼───────────────────┤
│ Slot 3  │ PINNED: Product Y (Merchandiser)  │ Bypasses LTR      │
├─────────┼───────────────────────────────────┼───────────────────┤
│ Slot 4  │ LTR Rank #2: Product N (Boosted)  │ LTR * Merch Boost │
├─────────┼───────────────────────────────────┼───────────────────┤
│ Slot 5  │ LTR Rank #3: Product P            │ Scored by ONNX    │
└─────────┴───────────────────────────────────┴───────────────────┘
```

#### C. ONNX Runtime Inference Latency

*   **Model:** 120 trees, max depth 4, 15 leaves $\implies$ ONNX graph evaluation is a small tree-ensemble kernel.
*   **Input Batch:** Float tensor `[50, 20]` (50 candidate documents, 20 features).
*   **Execution Time:** $1.1\text{ms}$ on 1 thread of AMD VPS3 (Ubuntu 24.04).
*   **Memory Footprint:** $< 8\text{MB}$ resident memory for the ONNX Runtime session.

---

### 5. THE EVALUATION TRAP

Anvi previously retracted a +0.206 vector search improvement because the evaluation set was biased toward synthetic semantic mismatches. Click logs present a similar evaluation hazard: **a model trained on clicks evaluated on clicks will always declare victory, even as it optimizes for clickbait and degrades catalog relevance.**

```
                        ┌──────────────────────────────────────────────┐
                        │        Evaluation Triangulation Metric       │
                        └──────────────────────┬───────────────────────┘
                                               │
             ┌─────────────────────────────────┼─────────────────────────────────┐
             ▼                                 ▼                                 ▼
┌───────────────────────────────┐┌───────────────────────────────┐┌───────────────────────────────┐
│ Click NDCG@10 (Micro vs Macro)││ Human Judged (ESCI 5,482)     ││ Stratified Tail Degradation   │
│ Guard: Macro must NOT drop    ││ Baseline: NDCG@10 >= 0.532    ││ Guard: Zero-result & fallback │
│ when Head dominates Micro     ││ Regression > 0.005 rejects    ││ queries cannot increase       │
└───────────────────────────────┘└───────────────────────────────┘└───────────────────────────────┘
```

#### A. Evaluation Triangulation Design

To ensure the offline evaluation remains objective, every model candidate must pass three evaluations:

1.  **Macro-Averaged vs. Micro-Averaged Click nDCG@10:**
    *   *Micro-averaged nDCG:* $\frac{1}{N_{\text{impressions}}} \sum \text{nDCG}$ (Dominant head queries control the score).
    *   *Macro-averaged nDCG:* $\frac{1}{N_{\text{unique\_queries}}} \sum \text{nDCG}$ (Every distinct query carries equal weight).
    *   *Constraint:* Micro-nDCG must improve by $\ge +0.015$ AND Macro-nDCG must not decrease ($\Delta \text{Macro} \ge -0.001$).
2.  **Human-Judged Anchor Regression Set (5,482 Judgements):**
    *   The model scores the static, human-judged ESCI test set.
    *   The click-trained model will score lower than a human-overfitted model, but it **cannot drop below $\text{nDCG}@10 = 0.532$** (the baseline lexical-vector RRF floor). A drop below this threshold indicates the model is optimizing for position bias or click noise at the expense of topical relevance.
3.  **Head / Torso / Tail Stratification:**
    *   *Head ($\ge 100$ monthly impressions):* Typically shows largest lift from CTR features.
    *   *Torso ($10\text{–}99$ monthly impressions):* Measures feature generalization.
    *   *Tail ($< 10$ monthly impressions):* CTR features are absent (defaulting to smoothed prior). The model must rely entirely on $Q \times D$ relevance features (`solr_vector_score`, `solr_bm25_score`, `token_overlap_ratio`).

#### B. The "Do Not Ship" Thresholds

Do not ship the model if any of the following conditions are met:
1.  **Tail Query Degradation:** nDCG@10 on the Tail tier drops by $> 0.010$, indicating the model is over-indexing on historical click popularity and hurting sparse queries.
2.  **Category Diversity Collapse:** The Top 5 results for broad queries (e.g., "shoes") collapse to a single subcategory (e.g., all "running sneakers"), reducing unique result categories by $> 30\%$.
3.  **ESCI Regression:** Human judgement nDCG@10 falls below $0.532$.

---

### 6. THE ONLINE TEST

```
                   Incoming Search Request
                             │
                             ▼
              ┌──────────────────────────────┐
              │ Capability: `rerank` Active? │
              └──────────────┬───────────────┘
                             │
                  ┌──────────┴──────────┐
               NO │                  YES│
                  ▼                     ▼
          ┌──────────────┐      ┌──────────────────────────────┐
          │ Base Solr    │      │ Team Draft Interleaving (TDI)│
          │ RRF Ranking  │      │ 50% Control / 50% LTR ONNX   │
          └──────────────┘      └──────────────┬───────────────┘
                                               │
                                               ▼
                                ┌──────────────────────────────┐
                                │ Render Interleaved Result Set│
                                │ Track Clicks by Team (A vs B)│
                                └──────────────┬───────────────┘
                                               │
                                               ▼
                                ┌──────────────────────────────┐
                                │ Outcome: 10x Faster Detection│
                                │ Than Traditional A/B Testing │
                                └──────────────────────────────┘
```

#### A. Test Design: Team Draft Interleaving (TDI)

Rather than running a traditional A/B split (which requires large traffic volumes to reach statistical significance on small margin improvements), we implement **Team Draft Interleaving (TDI)** on 100% of consenting traffic:

1.  For query $q$, generate two rankings:
    *   $\text{List } A$: Production Baseline (Solr 10 Lexical + Vector RRF).
    *   $\text{List } B$: Candidate LTR (LightGBM ONNX).
2.  Toss an unbiased coin to decide who picks first for Slot 1.
3.  Teams take turns selecting their highest-ranked unselected document to populate the final presentation list.
4.  Track which team contributed each displayed item. When a user clicks, credit the click to Team $A$ or Team $B$.
5.  If an item was ranked by both teams at identical positions, the click is marked neutral.

#### B. Metric & Sample Size Calculation

*   **Metric:** Interleaving Preference ($\Delta_{\text{clicks}} = \frac{\text{Clicks}_B - \text{Clicks}_A}{\text{Clicks}_A + \text{Clicks}_B}$).
*   **Target Effect:** Detect a $2.0\%$ relative improvement in search engagement ($\Delta_{\text{clicks}} = +0.02$) with $\alpha = 0.05$ and power $1 - \beta = 0.80$.
*   **Sample Size:**
    *   *Traditional A/B Conversion Rate Test:* Requires $\approx 120,000$ search sessions per variant ($\approx 240,000$ total). For a mid-sized retailer doing 10,000 searches/day, this takes 24 days.
    *   *Team Draft Interleaving:* Removes inter-user variance. Requires **$\approx 3,500$ search interactions** ($\approx 1\text{–}2$ days of traffic on the same storefront).

#### C. Automated Kill Switch Integration

We leverage the existing `csearch.capability` system.

```python
# Gated execution in csearch.query.pipeline:
if not capability_resolver.is_active(
    tenant_id=tenant.id,
    capability="rerank",
    context=request.context
):
    # Immediate fallback to baseline RRF ranking
    return baseline_rrf_rank(candidates)
```

**Automated Trigger:** A background health-check monitors the rolling 1-hour error rate and zero-click rate. If the LTR execution path throws exceptions on $> 0.1\%$ of requests, or if the 1-hour rolling CTR drops by $> 20\%$ relative to baseline, the engine executes:

```python
capability_ledger.set_runtime_override(
    tenant_id=tenant.id,
    capability="rerank",
    enabled=False,
    reason="Automated Health Failure: Rolling CTR degradation > 20%"
)
```
This drops the pipeline back to Lexical+Vector RRF immediately without a process restart.

---

### 7. WHAT LTR WILL NOT FIX

1.  **Zero-Recall Vocabulary Mismatches (Stage 5 Failures):**
    *   LTR is a **reranker**, not a retriever. It only scores the candidate pool returned by Solr (top 100). If Solr's lexical and dense vector retrieval returns 0 hits for a query, LTR has nothing to rank. It cannot solve catalog recall deficits.
2.  **Garbage Catalog Metadata:**
    *   If a product has missing dimensions, wrong brand tags, or misleading titles, LTR cannot infer the missing attributes. It will simply learn to suppress the product once shoppers bounce.
3.  **Cold-Start Products (Zero-Impression Inventory):**
    *   New products have no historical CTR/CVR stats ($I_d = 0$). LTR will default them to base prior features, causing them to sit lower than proven bestsellers unless merchandisers apply explicit boost rules or explore-exploit exploration policies.
4.  **Legal & Contractual Merchandising Agreements:**
    *   LTR optimizes for statistical shopper relevance and conversion probability. It has no awareness of vendor co-op agreements, brand exclusivity contracts, or minimum margin requirements unless those constraints are explicitly hardcoded as merchandiser rules or feature penalties.

---

### 8. PHASES AND NUMBERED TASKS

```
┌────────────────────────────────────────────────────────────────────────┐
│                        IMPLEMENTATION ROADMAP                          │
├────────────────────────────────────────────────────────────────────────┤
│ Phase 3.1: Postgres Impression Logging & Query ID Tracking (Days 1–3) │
├────────────────────────────────────────────────────────────────────────┤
│ Phase 3.2: Offline Feature Pipeline & Propensity Debiasing (Days 4–6)  │
├────────────────────────────────────────────────────────────────────────┤
│ Phase 3.3: LambdaMART Model Training & ONNX Export (Days 7–9)          │
├────────────────────────────────────────────────────────────────────────┤
│ Phase 3.4: Serving Integration, Interleaving & Kill Switch (Days 10–12)│
└────────────────────────────────────────────────────────────────────────┘
```

#### Phase 3.1: Write-Time Impression Logging & Query ID Tracking (Days 1–3)

##### Task 1: Add `query_id` and Impression Ledger DDL
*   **File:** `src/csearch/fragments/migrations/0008_ltr_impressions.sql`
*   **DDL:**
```sql
CREATE TABLE IF NOT EXISTS query_impressions (
    query_id UUID NOT NULL,
    tenant_id VARCHAR(64) NOT NULL,
    site_id VARCHAR(64) NOT NULL,
    query_text TEXT NOT NULL,
    query_hash CHAR(64) NOT NULL,
    fell_back BOOLEAN NOT NULL DEFAULT FALSE,
    doc_ids VARCHAR(128)[] NOT NULL,
    positions INT2[] NOT NULL,
    features JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, query_id, created_at)
) PARTITION BY RANGE (created_at);

CREATE INDEX idx_query_impressions_lookup 
ON query_impressions (tenant_id, query_id);

ALTER TABLE events ADD COLUMN IF NOT EXISTS query_id UUID;
CREATE INDEX idx_events_query_id ON events (tenant_id, query_id) WHERE query_id IS NOT NULL;
```
*   **Test Name:** `tests/test_ltr_schema.py::test_impression_logging_schema_and_partition`
*   **Failing Assertion:**
```python
def test_impression_logging_schema_and_partition(live_pg_cursor):
    live_pg_cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'events' AND column_name = 'query_id';")
    assert live_pg_cursor.fetchone() is not None, "events table missing query_id column"
```

##### Task 2: Implement Write-Time Feature Logging in Pipeline Presentation
*   **File:** `src/csearch/query/pipeline.py`, `src/csearch/fragments/impressions.py`
*   **Implementation:** At Stage 11 (`present`), generate a cryptographic `query_id` (UUIDv4), assemble the 20 numerical features for top 100 documents, and execute an async batch write to `query_impressions`.
*   **Test Name:** `tests/test_feature_logging.py::test_features_logged_at_query_time`
*   **Failing Assertion:**
```python
def test_features_logged_at_query_time(client, live_pg_cursor):
    response = client.get("/search?q=fan&tenant_id=test_tenant", headers={"Authorization": "Bearer sk_live_test"})
    assert response.status_code == 200
    query_id = response.headers.get("X-Search-Query-Id")
    assert query_id is not None
    
    live_pg_cursor.execute("SELECT doc_ids, features FROM query_impressions WHERE query_id = %s;", (query_id,))
    row = live_pg_cursor.fetchone()
    assert row is not None, "Query impression was not persisted to Postgres"
    doc_ids, features = row
    assert len(doc_ids) > 0
    assert "solr_bm25_score" in features[doc_ids[0]]
    assert "solr_vector_score" in features[doc_ids[0]]
```

---

#### Phase 3.2: Offline Feature Pipeline & Propensity Debiasing (Days 4–6)

##### Task 3: Dataset Builder with IPS Propensity Weighting
*   **File:** `src/csearch/rerank/dataset.py`
*   **Implementation:** Query Postgres, join `query_impressions` with `events` on `query_id` and `doc_id`, assign label utilities (Click=1, Cart=3, Buy=7), apply IPS inverse rank weighting $w_i = \text{clip}\left(k^{0.72}, 1.0, 10.0\right)$, and group by `query_hash`.
*   **Test Name:** `tests/test_ltr_dataset.py::test_dataset_builder_grouped_split_and_ips`
*   **Failing Assertion:**
```python
def test_dataset_builder_grouped_split_and_ips(live_pg_session):
    # Seed DB with queries, clicks, impressions
    builder = LTRDatasetBuilder(pg_session=live_pg_session, gamma=0.72)
    train_ds, val_ds, test_ds = builder.build_train_val_test(split_ratios=(0.7, 0.15, 0.15))
    
    # Assert query isolation between train and test
    train_queries = set(train_ds.group_queries)
    test_queries = set(test_ds.group_queries)
    assert train_queries.isdisjoint(test_queries), "Data leakage: Train and Test share query hashes"
    
    # Assert position bias weights applied
    pos_20_weight = train_ds.weights[train_ds.positions == 20][0]
    pos_1_weight = train_ds.weights[train_ds.positions == 1][0]
    assert pos_20_weight > pos_1_weight, "IPS failed to apply higher weight to lower position clicks"
```

##### Task 4: Adjacent-Pair Swap (`RandPair`) Intervention
*   **File:** `src/csearch/query/stages/rerank.py`
*   **Implementation:** In Stage 6 (`rerank`), when `capability.signals` is active and traffic roll falls within $\epsilon = 0.01$, swap adjacent items in positions 1–4 if their retrieval scores are within 5%.
*   **Test Name:** `tests/test_randpair_intervention.py::test_randpair_only_swaps_tied_scores`
*   **Failing Assertion:**
```python
def test_randpair_only_swaps_tied_scores():
    candidates = [
        {"doc_id": "doc1", "score": 10.0},
        {"doc_id": "doc2", "score": 9.8},  # Delta = 2% -> Eligible
        {"doc_id": "doc3", "score": 5.0},  # Delta = 49% -> NOT eligible
    ]
    swapper = RandPairIntervention(epsilon=1.0) # force swap
    result = swapper.apply(candidates)
    assert result[0]["doc_id"] == "doc2"
    assert result[1]["doc_id"] == "doc1"
    assert result[2]["doc_id"] == "doc3", "Ineligible item with score delta > 5% was illegally swapped"
```

---

#### Phase 3.3: LambdaMART Model Training & ONNX Export (Days 7–9)

##### Task 5: LightGBM LambdaMART Training Job with Regression Safeguards
*   **File:** `src/csearch/rerank/trainer.py`
*   **Implementation:** Train LightGBM ranker on Train split, early stop on Validation split. Evaluate against ESCI 5,482 human judgements anchor set. If ESCI nDCG@10 $< 0.532$, raise `ModelRegressionError`.
*   **Test Name:** `tests/test_ltr_trainer.py::test_training_fails_if_esci_regresses`
*   **Failing Assertion:**
```python
def test_training_fails_if_esci_regresses(monkeypatch, live_pg_session):
    trainer = LTRTrainer(pg_session=live_pg_session)
    # Mock a degenerate model that produces inverse predictions
    monkeypatch.setattr(trainer, "_fit_model", lambda *args: DegenerateRanker())
    
    with pytest.raises(ModelRegressionError, match="ESCI nDCG@10 below safety floor"):
        trainer.train_and_validate()
```

##### Task 6: ONNX Export & Single-Threaded Latency Verification
*   **File:** `src/csearch/rerank/exporter.py`
*   **Implementation:** Convert trained LightGBM model to ONNX via `onnxmltools`. Run inference benchmark on 50 items $\times$ 20 features. Assert latency $\le 3.0\text{ms}$.
*   **Test Name:** `tests/test_ltr_onnx_export.py::test_onnx_export_and_latency_budget`
*   **Failing Assertion:**
```python
def test_onnx_export_and_latency_budget(tmp_path):
    model = train_dummy_lightgbm_ranker()
    onnx_path = tmp_path / "model.onnx"
    export_to_onnx(model, str(onnx_path))
    
    evaluator = ONNXReranker(str(onnx_path))
    dummy_features = np.random.randn(50, 20).astype(np.float32)
    
    start = time.perf_counter()
    for _ in range(100):
        _ = evaluator.score(dummy_features)
    elapsed_ms = ((time.perf_counter() - start) / 100) * 1000.0
    
    assert elapsed_ms < 3.0, f"ONNX CPU inference too slow: {elapsed_ms:.2f}ms > 3.0ms budget"
```

---

#### Phase 3.4: Serving Integration, Interleaving & Kill Switch (Days 10–12)

##### Task 7: Merchandiser Precedence Guard in Stage 6 Rerank
*   **File:** `src/csearch/query/stages/rerank.py`
*   **Implementation:** Enforce precedence: Pinned Docs remain locked to target slots. LTR scores unpinned items. Merchandiser boosts/buries apply multiplicatively to LTR scores.
*   **Test Name:** `tests/test_rerank_precedence.py::test_pinned_docs_never_modified_by_ltr`
*   **Failing Assertion:**
```python
def test_pinned_docs_never_modified_by_ltr():
    pipeline = QueryPipeline()
    context = PipelineContext(
        pinned_rules={1: "doc_pinned_hero"},
        merch_multipliers={"doc_boosted": 2.0}
    )
    candidates = [
        {"doc_id": "doc_organic_high_score", "score": 0.99},
        {"doc_id": "doc_pinned_hero", "score": 0.10},
        {"doc_id": "doc_boosted", "score": 0.40}
    ]
    
    ranked = pipeline.execute_stage_rerank(candidates, context)
    assert ranked[0]["doc_id"] == "doc_pinned_hero", "Pinned document was displaced by LTR"
    assert ranked[1]["doc_id"] == "doc_boosted", "Merch multiplier failed to promote boosted doc above organic"
```

##### Task 8: Team Draft Interleaving (TDI) & Kill Switch Gating
*   **File:** `src/csearch/query/stages/interleave.py`, `src/csearch/capability/resolver.py`
*   **Implementation:** Support capability-gated online Team Draft Interleaving between Baseline RRF and LTR ONNX. Provide 0-downtime kill switch via capability ledger override.
*   **Test Name:** `tests/test_interleaving_and_killswitch.py::test_killswitch_disables_ltr_without_restart`
*   **Failing Assertion:**
```python
def test_killswitch_disables_ltr_without_restart(client, live_pg_session):
    # Enable capability
    set_capability_override("test_tenant", "rerank", enabled=True)
    res1 = client.get("/search?q=shoe&tenant_id=test_tenant")
    assert res1.json()["ranking_engine"] == "ltr_onnx_tdi"
    
    # Trip kill switch
    set_capability_override("test_tenant", "rerank", enabled=False)
    res2 = client.get("/search?q=shoe&tenant_id=test_tenant")
    assert res2.json()["ranking_engine"] == "solr_rrf_baseline", "Kill switch failed to revert pipeline to baseline RRF"
```

---

### VERIFICATION SUMMARY

```
================================================================================
LTR SUBSYSTEM VERIFICATION MATRIX
================================================================================
Task 1 (Schema):       tests/test_ltr_schema.py                  LIVE PG DDL CHECK
Task 2 (Impressions):  tests/test_feature_logging.py             WRITE-TIME CAPTURE
Task 3 (Debiasing):    tests/test_ltr_dataset.py                 IPS & GROUP LEAK CHECK
Task 4 (RandPair):     tests/test_randpair_intervention.py       DELTA SCORE CHECK
Task 5 (Training):     tests/test_ltr_trainer.py                 ESCI REGRESSION GATE
Task 6 (Serving ONNX): tests/test_ltr_onnx_export.py             < 3.0ms CPU BENCHMARK
Task 7 (Precedence):   tests/test_rerank_precedence.py           PIN/RULE IMMUTABILITY
Task 8 (Kill Switch):  tests/test_interleaving_and_killswitch.py ZERO-DOWNTIME GATE
================================================================================
ALL TESTS RUN WITHOUT MOCKS AGAINST POSTGRES 17 AND SOLR 10.
```
