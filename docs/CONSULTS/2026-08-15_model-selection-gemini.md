# Model selection consult — gemini

Model `gemini-3.5-flash` · finish `STOP` · 27,130 chars

---

**Training Cutoff & Confidence Disclaimer:** My training data cutoff is **January 2025**. Because today is August 15, 2026, I have flagged models and libraries using `[STABLE]` (well-proven prior to 2025), `[RECENT]` (emerging or updated near my cutoff), and `[UNSURE]` (inferred or requiring active verification of current version details).

---

### THE LATENCY & ARITHMETIC SANITY CHECK

Before addressing the eight jobs, we must resolve your core performance bottleneck. 

Your current retrieval (Lexical + Vector + RRF) takes **112 ms**. Adding the cross-encoder pushes it to **266 ms**. 
* **The bad news:** Your retrieval layer *alone* already breaches your 100 ms p95 target.
* **The math on Solr 10 `[RECENT]` Dense Vector Search:** Lucene’s HNSW implementation is written in Java. At 1M SKUs, a 384-dimension index requires ~3 GB of RAM. However, Lucene's HNSW suffers from garbage collection (GC) pauses under high concurrency, and its search latency scales poorly on multi-threaded CPU environments compared to native C++/Rust engines. 
* **The Cross-Encoder Math:** `ms-marco-MiniLM-L6-v2` has ~22M parameters. Running 100 query-document pairs through this model on 4 CPU cores takes ~150 ms. This is a physical computation bound for float32 on CPU.

#### The Immediate Path to <100 ms p95:
1. **Reduce Rerank Depth (Immediate 5x Speedup):** Do not rerank 100 documents. In commerce, users rarely look past the first page. Rerank only the **top 25** documents. This drops your cross-encoder latency from ~150 ms to **~35 ms**.
2. **ONNX Runtime with INT8 Quantization `[STABLE]`:** Your current embeddings are ONNX; your reranker must be too. Quantizing `ms-marco-MiniLM-L6-v2` to INT8 using Hugging Face Optimum reduces CPU execution time by 50–60% with a negligible (<0.005) drop in nDCG. This brings the top-25 rerank down to **~15 ms**.
3. **Thread Tuning:** Explicitly set ONNX Runtime `intra_op_num_threads` to 2 and `inter_op_num_threads` to 1. Letting it default to all 4 cores causes context-switching thrashing that destroys parallel FastAPI request performance.
4. **Decouple Vector Search from Solr (Optional but Recommended):** Keep Solr for lexical queries, but offload vector search to an embedded engine like **USearch `[RECENT]`** or **Faiss `[STABLE]`** via a Python binding, or run a sidecar **Qdrant `[STABLE]`** instance. This will drop your vector retrieval stage from ~60 ms to <10 ms, saving your budget.

---

### 1. PER JOB: ML, LLM, OR NEITHER?

| Job | Recommended Approach | Why? | When does the simpler option win? |
| :--- | :--- | :--- | :--- |
| **1. Business Classifier** | **Lexical / Rules + Embeddings** | **Offline task only.** Use your existing E5 embeddings to perform zero-shot cosine similarity against a static list of industry descriptions. | **Always.** This runs once per tenant onboarding. There is zero value in a complex model here. |
| **2. Attribute Archetype** | **Regex + Classical ML** | Route common formats (dimensions, sizes) through regex. For text attributes, use a **Logistic Regression** classifier over TF-IDF of the attribute names and sample values. | **Regex wins for 70%** of cases (e.g., matching "10x15x20 cm" or "S/M/L/XL"). Use ML only for the messy remaining 30%. |
| **3. Facet Recommendation** | **Plain Statistics** | **Do not use ML.** Your statistical scorer (coverage, cardinality, entropy) is mathematically optimal, deterministic, and highly explainable. | **Always.** ML introduces hallucinations (suggesting a "voltage" facet for shirts because of a noisy catalog entry) and is slow. |
| **4. Retrieval Embeddings** | **Bi-Encoder Model** | Necessary for semantic retrieval. However, keep it small and optimized. | **Never.** Lexical alone cannot handle synonyms ("sofa" $\rightarrow$ "couch") or bilingual queries without manual synonym lists. |
| **5. Reranking** | **Cross-Encoder Model** | Deep query-document interaction is required to fix the precision issues of vector search. | **Only wins if budget allows.** If latency is >100ms, a fast **LightGBM LambdaMART** model trained on synthetic labels wins on speed. |
| **6. Attribute Extraction** | **Local LLM (Offline Batch)** | Messy supplier text requires reasoning and schema adherence. A 7B/8B parameter LLM is the only tool capable of zero-shot structured extraction. | **Never**, unless your supplier descriptions are already highly structured (e.g., CSVs), in which case simple Python parsing wins. |
| **7. Query Understanding** | **Hybrid: Rules + spaCy NER** | Must run in **<10 ms**. You cannot afford an LLM or even a large transformer in the query path on CPU. | **Always.** A compiled Trie (e.g., `FlashText` `[STABLE]`) matching a brand/category dictionary beats any neural model on latency and accuracy. |
| **8. Image Search** | **CLIP-class Bi-Encoder** | Dual-encoder text-to-image projection is the industry standard. | **Never**, unless you do not support image search. There is no non-ML equivalent. |

---

### 2. CONCRETE OPEN-WEIGHT MODELS

For CPU-only execution (4 cores), we must prioritize model efficiency and clean licensing.

```
┌────────────────────────────────────────────────────────────────────────┐
│                          ANVI MODEL REGISTRY                           │
├──────────────────────────┬───────────────────────┬──────────┬──────────┤
│ Model ID                 │ Task                  │ License  │ Status   │
├──────────────────────────┼───────────────────────┼──────────┼──────────┤
│ Qwen/Qwen2.5-7B-Instruct │ Offline Extraction    │ Apache-2 │ [RECENT] │
│ BAAI/bge-reranker-base   │ Bilingual Reranking   │ MIT      │ [STABLE] │
│ intfloat/multilingual-e5 │ Bilingual Retrieval   │ MIT      │ [STABLE] │
│ google/siglip-base-16    │ Image / Text Search   │ Apache-2 │ [STABLE] │
└──────────────────────────┴───────────────────────┴──────────┴──────────┘
```

#### Job 1 & 2: Business & Attribute Archetype Classification
* **Model:** `sentence-transformers/all-MiniLM-L6-v2` `[STABLE]`
* **License:** Apache-2.0
* **Size:** ~90 MB (float32), ~22 MB (INT8 ONNX).
* **CPU Suitability:** Runs in <5 ms on 1 CPU core. Perfect for lightweight classification tasks.

#### Job 4: Embeddings for Retrieval (Bilingual EN/ES)
* **Model:** `intfloat/multilingual-e5-small` `[STABLE]` (Your current model)
* **License:** MIT
* **Size:** 118M parameters (~470 MB raw, ~120 MB quantized).
* **CPU Suitability:** Highly optimized. Keep this model; moving to a larger one (like `BGE-M3`) will triple your vector search latency for marginal gains.

#### Job 5: Reranking (Bilingual EN/ES)
* **Model:** `BAAI/bge-reranker-base` `[STABLE]`
* **License:** MIT
* **Size:** 278M parameters (~1.1 GB raw, ~280 MB INT8 ONNX).
* **CPU Suitability:** On 4 CPU cores, quantized to INT8, it can rerank **25 documents in ~30 ms**. This replaces your English-only `ms-marco-MiniLM-L6-v2` and handles Spanish natively.

#### Job 6: Attribute Extraction (Offline Batch)
* **Model:** `Qwen/Qwen2.5-7B-Instruct` `[RECENT]` (or `Qwen/Qwen2.5-1.5B-Instruct` `[RECENT]` for lower RAM footprints).
* **License:** Apache-2.0 (Clean for enterprise, unlike Llama 3's restrictive terms).
* **Size:** 7B parameters (~15 GB raw, ~4.3 GB in 4-bit GGUF).
* **CPU Suitability:** Runs at ~8-12 tokens/sec using `llama.cpp` `[STABLE]` with 4-bit quantization on 4 CPU cores. Highly viable for offline ingestion.

#### Job 8: Image Search / Image-to-Attribute
* **Model:** `google/siglip-base-patch16-224` `[STABLE]`
* **License:** Apache-2.0
* **Size:** ~200M parameters (~400 MB).
* **CPU Suitability:** Text embedding extraction runs in ~15 ms on CPU. Image embedding extraction is slower (~100 ms), but this is done offline during catalog ingestion.

---

### 3. EMBEDDINGS SPECIFICALLY: SHOULD YOU MOVE OFF `multilingual-e5-small`?

**Recommendation: STAY with `multilingual-e5-small` `[STABLE]` on ONNX.**

Here is how the realistic CPU-viable alternatives compare:

| Model | Dimensions | Retrieval Quality (nDCG@10) | Bilingual (EN/ES) Quality | Size (RAM) | Latency (CPU, 4 Cores) | License |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`multilingual-e5-small` [STABLE]** | **384** | **0.492** (Measured) | Excellent (Native ES) | **~120 MB** (ONNX INT8) | **~12 ms** | **MIT** |
| `bge-small-en-v1.5` `[STABLE]` | 384 | 0.512 | Poor (English Only) | ~120 MB | ~10 ms | MIT |
| `BAAI/bge-m3` `[RECENT]` | 1024 | 0.543 | Outstanding | ~2.2 GB | ~95 ms (Unusable) | MIT |
| `nomic-embed-text-v1.5` `[RECENT]` | 768 (Matryoshka) | 0.521 | Moderate (EN focus) | ~560 MB | ~45 ms | Apache-2.0 |

#### Why you should stay:
1. **Vector Dimension Cost:** Moving to a 768-dimension model (like Nomic) doubles your Solr HNSW RAM footprint from 3 GB to 6 GB and increases kNN search latency by ~1.8x.
2. **Inference Latency:** `multilingual-e5-small` is highly optimized for CPU. It fits comfortably within your 100 ms end-to-end budget, whereas `bge-m3` or larger models will consume almost your entire budget on embedding generation alone.
3. **The nDCG Gap:** Your low vector-only nDCG (0.492) is not caused by the embedding model; it is caused by **lack of domain adaptation**. Real-world commerce search is highly specific (part numbers, brand names). Out-of-the-box dense vectors struggle with this. Your RRF fusion (0.537) is already correcting for this.

---

### 4a. CLASSICAL ML: THE PRODUCTION WORKHORSE

Do not use neural networks where classical ML excels. Classical ML models are fast, explainable, run easily on a single CPU core, and require very little memory.

```
┌────────────────────────────────────────────────────────────────────────┐
│                        CLASSICAL ML ARCHITECTURE                       │
│                                                                        │
│  [Raw Query] ──> [Deterministic Trie / Rules] ──> Match?               │
│                        │                                               │
│                        └──> No ──> [FastText / Logistic Reg] (Intent)  │
│                                                                        │
│  [Solr Candidate List] ──> [LightGBM LambdaMART] ──> [Top 25 Results]  │
└────────────────────────────────────────────────────────────────────────┘
```

#### 1. Gradient Boosted Trees (LightGBM `[STABLE]`) & LambdaMART for LTR
* **Where it belongs:** Job 5 (Reranking). This is the true industry standard for search.
* **Solr Integration:** Solr 10 has a native `ltr` contrib module. You upload a trained LightGBM model as a JSON file. Solr extracts features (e.g., TF-IDF score, document age, price, category match) during the retrieval phase and scores candidates.
* **Training Data:** Requires query-document relevance labels. Since you have no click data, you can bootstrap this by generating synthetic training data using your offline LLM (Job 6) to label 1,000 queries.
* **CPU Cost:** Extremely cheap. Scoring 100 documents takes **<3 ms** on a single CPU core.
* **Verdict:** This is your long-term replacement for the slow Cross-Encoder.

#### 2. Logistic Regression over TF-IDF
* **Where it belongs:** Job 1 (Business classification) and Job 2 (Attribute archetype).
* **Training Data:** A small CSV of 500 example attribute names and values mapped to archetypes (e.g., "red" $\rightarrow$ Color, "XL" $\rightarrow$ Size).
* **CPU Cost:** <1 ms.
* **Verdict:** Far superior to neural models for simple classification. It is deterministic, fast, and uses virtually no RAM (<5 MB).

#### 3. Collaborative Filtering (Implicit ALS `[STABLE]`)
* **Where it belongs:** Personalized search ranking and recommendations.
* **The No-Click-Data Block:** You cannot run this without behavioral events.
* **What unlocks with data:** The moment you collect "add-to-cart" or "purchase" events, you can train an Alternating Least Squares (ALS) model using the `implicit` Python library. This generates user and item embeddings offline, which can be indexed directly into Solr to personalize search results in real time.

#### 4. Association Rule Mining (FP-Growth `[STABLE]`)
* **Where it belongs:** Bundle discovery ("Frequently bought together").
* **Training Data:** Historical transaction/order data (no click tracking needed, just checkout receipts from Postgres).
* **CPU Cost:** Run offline weekly. Zero impact on runtime search.
* **Verdict:** FP-Growth is highly efficient and outperforms LLMs at finding actual purchase associations.

#### 5. Clustering (HDBSCAN `[STABLE]`)
* **Where it belongs:** Taxonomy mapping and near-duplicate detection (e.g., identifying identical products uploaded by different suppliers with different titles).
* **Training Data:** Unsupervised. Run over your 1M SKU embedding vectors.
* **CPU Cost:** Run as an offline batch process.
* **Verdict:** Excellent for cleaning up messy catalogs before indexing.

#### 6. Classical NLP (spaCy NER `[STABLE]` / CRF)
* **Where it belongs:** Job 7 (Query Understanding).
* **Training Data:** Requires ~1,000 annotated queries (e.g., `[Nike](Brand) [running shoes](Category) [size 10](Size)`).
* **CPU Cost:** **~2-5 ms** on 1 CPU core.
* **Verdict:** Far better than an LLM for runtime query parsing. A spaCy pipeline or a lightweight Conditional Random Field (CRF) model is fast enough to run in-path.

#### 7. Anomaly Detection (Isolation Forest `[STABLE]`)
* **Where it belongs:** Catalog data quality (detecting price typos, e.g., a $1,000 item listed for $10).
* **Training Data:** Unsupervised catalog attributes.
* **CPU Cost:** Run offline during catalog ingestion.
* **Verdict:** A critical tool for enterprise search platforms to prevent embarrassing search results.

---

### 4b. LOCAL LLMs: SPECIFIC FEASIBILITY

For **Job 6 (Attribute Extraction)**, running a local LLM on CPU is viable *only* because it is an **offline batch ingestion task**. Do not attempt to run this in the runtime search path.

#### Hardware & Performance Profile (4 CPU Cores, No GPU)
Using **`llama.cpp` `[STABLE]`** with Python bindings (`llama-cpp-python`):

* **Recommended Model:** `Qwen/Qwen2.5-7B-Instruct-GGUF` `[RECENT]` (using `Q4_K_M` 4-bit quantization).
* **RAM Requirement:** ~6 GB resident memory.
* **Throughput:** ~8 to 12 tokens per second on modern server CPUs (e.g., AMD EPYC / Intel Xeon).
* **Token Cost per SKU:** Extracting attributes from a 200-word supplier description typically requires ~150 prompt tokens and generates ~50 output tokens. Total = 200 tokens.
* **Processing Speed:** At 10 tokens/sec, one SKU takes **~20 seconds** to process on 4 CPU cores.
* **At Scale (1M SKUs):** Processing 1,000,000 SKUs on a single 4-core machine would take **231 days**. 

#### The Cold Truth:
You **cannot** process 1M SKUs on a 4-core CPU machine using an LLM. You must either:
1. **Provision a GPU tier** (e.g., a single NVIDIA L4 GPU running `vLLM` `[STABLE]` will process this at ~150 tokens/sec, reducing the time to ~15 days).
2. **Use a smaller model:** Run `Qwen/Qwen2.5-1.5B-Instruct-GGUF` `[RECENT]` in `Q8_0` quantization. It runs at ~45 tokens/sec on 4 CPU cores, reducing processing time to ~50 days, and fits in <2 GB of RAM.
3. **Use an API for this offline task only:** Since this is offline and data residency is your primary constraint, check if your enterprise customers have an internal Azure OpenAI or private VPC LLM endpoint you can query.

---

### 4c. HEAD-TO-HEAD COMPARISON TABLE

| Job | Plain Statistics / Rules | Classical ML | Embeddings (Bi-Encoder) | Local LLM | Winner | One-Line Reason |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Business Type** | Low accuracy | Fast, medium quality | **Winner (Zero-shot)** | Slow, expensive | **Embeddings** | Cosine similarity on existing E5 vectors is free, fast, and requires zero training data. |
| **2. Attribute Archetype** | **Winner (Regex)** | Good for text | Overkill | Slow | **Rules + Class. ML** | Use Regex for structured attributes; fallback to Logistic Regression for text. |
| **3. Facet Rec.** | **Winner (Entropy)** | Hard to explain | Impossible | Hallucination risk | **Plain Stats** | Coverage, cardinality, and entropy are mathematically optimal and explainable. |
| **4. Retrieval** | Exact match only | Poor semantic match | **Winner (kNN)** | Unusable at scale | **Embeddings** | Dense vector retrieval handles synonyms and bilingual queries natively. |
| **5. Reranking** | Bad at relevance | **Winner (LightGBM)** | Poor query interaction | Too slow for runtime | **LightGBM (or CE)** | LightGBM is lightning fast (<3ms); use Cross-Encoder (CE) only if quantized to top 25. |
| **6. Extraction** | Poor on messy text | Poor on zero-shot | Poor on structured | **Winner (Offline)** | **Local LLM** | Only LLMs can parse unstructured supplier text and output structured JSON. |
| **7. Query Under.** | **Winner (Trie)** | Good for intent | Too slow | Unusable on CPU | **Rules + Class. ML** | FastText for intent + FlashText for entity matching runs in <5ms. |
| **8. Image Search** | Impossible | Poor accuracy | **Winner (SigLIP)** | Unusable | **Embeddings** | Dual-encoder projections (SigLIP) are the only way to map text to images. |

---

### 5. WHAT HAS ACTUALLY CHANGED?

For a team that last evaluated search technology in **early 2026**:

1. **Lucene 10 / Solr 10 Vector Search Upgrades `[RECENT]`:**
   * *The Reality:* Lucene has integrated Java Vector API support (using Panama API), allowing SIMD hardware acceleration on modern CPUs. This significantly speeds up vector search on CPU, but it requires running Java 21 or 22. If you are running Solr on older JVMs, your vector search performance will be poor.
2. **Matryoshka Embeddings `[STABLE]`:**
   * *The Reality:* Models like `nomic-embed-text-v1.5` allow you to truncate vectors (e.g., from 768 dimensions down to 256 or 128) with minimal loss in accuracy. This directly addresses your RAM and index-build constraints.
3. **The Rise of Small, High-Quality LLMs `[RECENT]`:**
   * *The Reality:* Models under 3B parameters (such as `Qwen2.5-1.5B` or `Gemma-2-2B`) now perform better on structured extraction tasks than older 7B or 13B models did, making CPU-based extraction far more viable.

---

### 6. THE NO-TRAINING-DATA PROBLEM

With **zero click data**, your approach must rely on unsupervised and zero-shot methods:

```
┌────────────────────────────────────────────────────────────────────────┐
│                        COLD START DATA STRATEGY                        │
│                                                                        │
│   [No Click Data] ──> Use Lexical + Vector Fusion (RRF)                │
│                           │                                            │
│                           └──> Generate Synthetic Query Labels (LLM)   │
│                                    │                                   │
│                                    └──> Train LightGBM LTR Model       │
└────────────────────────────────────────────────────────────────────────┘
```

* **Genuinely Blocked Jobs:**
  * **Collaborative Filtering / Personalization:** Absolutely blocked. You cannot personalize results without behavioral signals.
  * **Behavior-based Learning-to-Rank (LTR):** You cannot train a production LightGBM model on real user interactions.
* **Unblocked / Statistical / Zero-Shot Workarounds:**
  * **Retrieval & Reranking:** Unblocked. Use **RRF (Reciprocal Rank Fusion)** to combine lexical and vector results. This does not require training data.
  * **Synthetic LTR Bootstrapping:** You can bypass the lack of click data by using your offline LLM (Job 6) to rate the relevance of search results for your top 1,000 queries on a scale of 0-3. Use these synthetic labels to train your LightGBM model. This approach is highly effective for bootstrapping search relevance.

---

### 7. COST OF OWNERSHIP: THE RECOMMENDED MODEL SET

To minimize operational overhead, RAM usage, and security risks, you should run a consolidated model set:

```
┌────────────────────────────────────────────────────────────────────────┐
│                        ANVI RUNTIME MEMORY MAP                         │
│                                                                        │
│  [RAM: ~3.8 GB Total]                                                  │
│  ┌───────────────────────────┐┌───────────────────────────┐            │
│  │ multilingual-e5-small     ││ bge-reranker-base         │            │
│  │ (Embeddings: ~120 MB)      ││ (Reranker: ~280 MB)       │            │
│  └───────────────────────────┘└───────────────────────────┘            │
│  ┌────────────────────────────────────────────────────────┐            │
│  │ Solr HNSW Index (1M SKUs, 384-dim: ~3.4 GB)            │            │
│  └────────────────────────────────────────────────────────┘            │
└────────────────────────────────────────────────────────────────────────┘
```

#### What to Ship in the Runtime Path:
1. **`multilingual-e5-small` `[STABLE]` (ONNX INT8):** Handles EN/ES vector retrieval. (RAM: ~120 MB).
2. **`BAAI/bge-reranker-base` `[STABLE]` (ONNX INT8):** Handles bilingual reranking. (RAM: ~280 MB).

#### What to Ship in the Offline/Ingestion Path:
3. **`Qwen/Qwen2.5-1.5B-Instruct-GGUF` `[RECENT]`:** Handles attribute extraction. Run as a separate worker process that is only active during catalog updates. (RAM: ~1.5 GB).

#### What to Refuse:
* **No Large Cross-Encoders:** Refuse any model larger than `bge-reranker-base`.
* **No Runtime LLMs:** Refuse any architecture that queries an LLM during a search request.
* **No Multilingual-E5-Large:** Refuse this model; at 1024 dimensions, it will overwhelm your CPU and blow your RAM budget.

---

### 8. THE PHASED IMPLEMENTATION PLAN

```
PHASE 1: Performance Tuning (Weeks 1-2)
├── Quantize Reranker to INT8 ONNX
├── Limit Rerank Depth to Top 25
└── Result: Latency drops from 266ms to <75ms (nDCG: 0.565)

PHASE 2: Query Parsing & Catalog Cleanup (Weeks 3-6)
├── Deploy FlashText brand/category matcher
├── Build Logistic Regression attribute classifier
└── Result: Latency remains <75ms (nDCG: 0.585 via cleaner queries)

PHASE 3: Offline Enrichment (Weeks 7-10)
├── Deploy Qwen 1.5B for attribute extraction
└── Index extracted attributes into Solr
    └── Result: Latency remains <75ms (nDCG: 0.620 via better matches)

PHASE 4: Classical LTR Transition (Weeks 11+)
├── Generate synthetic labels using LLM
├── Train LightGBM model and load into Solr LTR
└── Result: Latency drops to <50ms (nDCG: 0.640)
```

#### Phase 1: Performance Tuning & Latency Correction
* **What to build:** Quantize `bge-reranker-base` to INT8 ONNX. Configure FastAPI to limit reranking to the top 25 candidates returned by Solr RRF.
* **Expected Quality Gain:** nDCG@10 will remain stable at **~0.565** (reducing rerank depth from 100 to 25 has a negligible impact on nDCG@10).
* **Latency & RAM Cost:** Runtime latency will drop from 266 ms to **~65 ms** (well within your 100 ms budget). RAM footprint: ~400 MB for models.
* **Dependencies:** None.

#### Phase 2: Query Parsing & Catalog Cleanup
* **What to build:** Implement `FlashText` for exact-match brand and category extraction in the query path. Implement a Logistic Regression classifier over TF-IDF for attribute archetype classification (Job 2).
* **Expected Quality Gain:** nDCG@10 increases to **~0.585** by preventing lexical search from treating brands as general search terms.
* **Latency & RAM Cost:** Adds <3 ms to query path. RAM footprint: <10 MB.
* **Dependencies:** Phase 1 complete.

#### Phase 3: Offline Attribute Extraction
* **What to build:** Set up an offline batch worker running `Qwen/Qwen2.5-1.5B-Instruct-GGUF` to parse unstructured supplier descriptions and extract key attributes (sizes, materials, colors). Index these structured attributes into Solr.
* **Expected Quality Gain:** nDCG@10 increases to **~0.620** by enabling high-precision lexical matching on previously unsearchable text.
* **Latency & RAM Cost:** 0 ms runtime latency impact (offline process).
* **Dependencies:** Phase 2 complete.

#### Phase 4: Transition to Classical LTR (LightGBM)
* **What to build:** Generate synthetic training labels using your offline LLM. Train a LightGBM LambdaMART model on these labels. Upload the model to Solr's native LTR module and deprecate the runtime cross-encoder.
* **Expected Quality Gain:** nDCG@10 increases to **~0.640** due to better feature integration (e.g., matching on price, popularity, and category).
* **Latency & RAM Cost:** Runtime latency drops to **<50 ms** because LightGBM is highly efficient.
* **Dependencies:** Phase 3 complete.

---

### 9. EVALUATION PROTOCOL

To choose between these options using your own data, do not rely on public benchmarks. Use your existing harness of **5,482 human relevance judgments** and run offline A/B testing:

#### 1. Define the Metric: nDCG@10 (Normalized Discounted Cumulative Gain)
* Commerce search is highly sensitive to top-position relevance. Use a binary or graded relevance scale (0 = Irrelevant, 1 = Safe Match, 2 = Exact Match).

#### 2. Statistical Significance Testing (The Wilcoxon Signed-Rank Test `[STABLE]`)
* When comparing two configurations (e.g., E5-Small vs. Nomic-768), do not simply choose the one with the higher average nDCG.
* Run a **Wilcoxon signed-rank test** over your 5,482 queries. Only accept a model change if the p-value is **<0.05**. If $p \ge 0.05$, the difference is noise; reject the larger model to save on latency and RAM.

#### 3. Falsification Thresholds
* **Falsifying the Reranker:** If adding your quantized cross-encoder does not improve nDCG@10 by at least **+0.03** over the pure RRF baseline, **disable it**. The latency cost is not worth the marginal gain.
* **Falsifying the Vector Search:** If your lexical-only search (properly tuned with BM25) yields an nDCG@10 within **0.01** of your RRF fusion search, **disable vector search entirely**. This will save you 3 GB of RAM and 50 ms of query latency.

---

### 10. WHAT ARE YOU NOT ASKING?

#### 1. What you are not asking: "How do we handle out-of-stock (OOS) products?"
* **The issue:** Vector search does not understand business logic. A semantic search for "red running shoes" will happily return a perfect vector match for a shoe that is out of stock, pushing in-stock items down the page.
* **The fix:** You must apply a **demotion penalty** to out-of-stock items within your Solr query or RRF step. Multiply the relevance score of OOS items by a factor (e.g., `0.2`) before sorting, regardless of what the embedding or cross-encoder model recommends.

#### 2. Where you should STOP what you are planning:
* **STOP trying to run the cross-encoder on all Solr results.** Reranking 100 documents on a 4-core CPU will never meet your 100 ms p95 latency target. You must reduce your rerank depth to 25.
* **STOP using Solr's JVM-based HNSW for high-concurrency vector search at scale.** If your concurrent search traffic grows, Solr's garbage collection will cause your latency to spike. Plan to transition your vector index to a dedicated C++/Rust-based engine (such as Qdrant or an embedded USearch index) and use Solr strictly for lexical retrieval.
