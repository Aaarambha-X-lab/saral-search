# Model selection consult — deepseek

Model `deepseek-v4-flash` · finish `stop` · 31,372 chars

---

# Anvi Search Platform: Model and ML/LLM Architecture Recommendations

**Training cutoff: early 2025. I have no reliable knowledge of anything shipped after that date.** [UNSURE] items are flagged throughout.

---

## Executive Summary

**The single highest leverage move is improving the embedding model, not adding LLMs.** You're leaving significant quality on the table with e5-small, and the fixed cost of that change amortizes across every job. Post-Phase 1, LambdaMART over your fusion features is the classical ML move that will beat most neural approaches on ranking specifically.

The tension you've identified—cross-encoder pushing p95 from 112ms to 266ms against a 100ms budget—has a clear resolution: **shrink rerank depth (top-40 → top-20), quantize the cross-encoder to int8 ONNX, and see if you need to add cores. If you want conversational or attribute extraction features, that's GPU territory; don't pretend otherwise.**

---

## 1. Per Job: ML, LLM, or Neither?

### Job 1: Business-type Classification
**Recommendation: Neither—a lookup table, or classical ML if descriptions exist.**

This is a low-cardinality classification problem (maybe 15-20 business types). An e5-embedding + cosine similarity against a few examples per class is fragile—semantic similarity to an exemplar phrase is not the same as classification.

- **If catalogues have product descriptions**: Train a linear SVM or logistic regression on TF-IDF features over a sample of products. This is a 5-minute training job, explainable, and will hit >90% accuracy.
- **If only category names exist**: A set of keyword rules per business type will be nearly as good and far more explainable.
- **The cost of error is low** (it seeds defaults), which argues against neural methods.

**Verdict: Rules or classical ML. Not embeddings. Not LLM.**

---

### Job 2: Attribute Archetype Classification
**Recommendation: Classical ML—linear model over attribute-name embeddings.**

This is a text classification problem: "color" → colour, "length_cm" → dimension. A linear SVM over TF-IDF or a small embedding model will hit 95%+ accuracy on the common cases (colour, size, material, dimension) with a dozen labels. LLMs are overkill for a problem where the input is 2-5 words.

**Verdict: Classical ML. Rules as fallback for the certainty >0.95 case.**

---

### Job 3: Facet Recommendation
**Recommendation: Statistics. Do not add ML here.**

Your statistics-based scorer (coverage, cardinality, entropy, selectivity) IS the right tool. Facet selection is a frequency/selectivity problem, not a semantic one. A model would be learning what your statistics already measure, with more complexity and less transparency.

**Verdict: Statistics, as you're already doing.**

---

### Job 4: Embeddings for Retrieval
**Recommendation: Upgrade embeddings.** See Section 3 for depth. This is your highest-value move.

**Verdict: Better embeddings. Not an LLM.**

---

### Job 5: Reranking
**Recommendation: Keep the cross-encoder, but swap to a multilingual model and shrink depth.**

A cross-encoder is the highest-quality reranker available. The question is whether the quality gain justifies p95 impact. Your numbers (0.537 → 0.569) show +3.2 nDCG points from reranking. That's material.

The multilingual fix matters: ms-marco-MiniLM is English-only, and your Spanish queries are being reranked against English semantics—the measured help is real but suboptimal. A multilingual cross-encoder (like `distiluse-base-multilingual-cased-v1` as a base, fine-tuned, or a recent multilingual cross-encoder) should be strictly better on EN and dramatically better on ES.

**Verdict: Cross-encoder, but multilingual + quantized + smaller depth.**

---

### Job 6: Attribute Extraction from Unstructured Text
**Recommendation: This is the strongest case for a local LLM, with a caveat: it needs a GPU for interactive use.**

Supplier descriptions are messy, varied, and require entity-of-attribute extraction (not just NER). A 7-8B parameter quantized LLM would be excellent here. On CPU, you're looking at 10-20 tokens/sec, which means 30+ seconds per product for any meaningful extraction. That's a batch job, not interactive.

**For batch, offline processing:** a 7B GGUF-quantized model running overnight is absolutely viable. This is the one job where an LLM is genuinely superior to a classical approach.

**For interactive/at-index-time:** You need a GPU, or you use a classical NER/CRF system that will be notably worse.

**Verdict: Local LLM if there's a GPU. Otherwise, CRF/bootstrapped rules are the pragmatic fallback.**

---

### Job 7: Query Understanding
**Recommendation: Classical ML—sequence labeling with a BiLSTM or spaCy NER.**

Intent classification (high-precision lookup vs. browse vs. specific-product) is a text classifier that a small neural model or linear classifier handles well. Entity recognition (brand, category, size, color) is standard NER; spaCy's English and Spanish models will be strong here with minimal training data (you need company/category lists, which you have).

**Local LLM is overkill** unless you want query rewriting or conversational search, which are separate features.

**Verdict: Classical ML (spaCy NER + linear intent classifier).**

---

### Job 8: Image Search / Image-to-Attribute
**Recommendation: CLIP-class model, but this is a Phase 3 feature.**

You have an `image_vector` field nothing queries. CLIP actually delivers a shared text-image space that genuinely works for "find products like this image" and "find image attributes". The problem: running CLIP on CPU at 1M SKU index time is 100ms+ *per image*. That's 10M+ core-seconds just for the initial index.

**Verdict: CLIP-class model, GPU-required at index time. Defer.**

---

## 2. Open-Weight Models, Concretely

### Embeddings
| Model | Licence | Size | CPU Tolerable? |
|-------|---------|------|----------------|
| `multilingual-e5-base` [STABLE] | MIT | ~1.1GB ONNX, 768-dim, ~540MB FP32 | Yes, ~2-3ms/query |
| `multilingual-e5-large` [STABLE] | MIT | ~2.2GB ONNX, 1024-dim, ~1.1GB FP32 | Yes, ~4-6ms/query, more for ANN memory (8GB) |
| `gte-multilingual-base` [RECENT] | MIT | ~1.1GB, 768-dim | Yes, claims better retrieval, verify |
| `bge-m3` [RECENT] | MIT | ~2.3GB ONNX, 1024-dim | Yes, strong multilingual |
| `intfloat/multilingual-e5-large-instruct` [RECENT] | MIT | similar to e5-large, instruction-tuned | Yes, better for retrieval QA |

**Licence check:** All MIT. [STABLE] for e5, [RECENT] for gte/bge-m3. Verify the bge-m3 benchmark claims before trusting them.

### Cross-Encoders
| Model | Licence | Size | CPU Tolerable? |
|-------|---------|------|----------------|
| `cross-encoder/ms-marco-MiniLM-L6-v2` [STABLE] | Apache-2.0 | ~80MB | Yes, ~18ms/query at top-40 |
| `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` [STABLE] | Apache-2.0 | ~480MB | Borderline, ~35ms/query at top-40 |
| `cross-encoder/ms-marco-MiniLM-L-12-v2` [STABLE] | Apache-2.0 | ~420MB | Yes, ~30ms/query |
| `jina-reranker-v2-base-multilingual` [RECENT] | CC-BY-NC—**restricted** | ~460MB | Yes, but licence is a problem, verify |
| `BAAI/bge-reranker-v2-m3` [RECENT] | MIT | ~570MB | Yes, ~40ms/query, multilingual |

**Recommendation:** `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (multilingual) or `BAAI/bge-reranker-v2-m3` if claims verify.

### Local LLMs (Jobs 6, 7)
| Model | Licence | Size | CPU Tolerable? |
|-------|---------|------|----------------|
| `Qwen2-7B-Instruct` [RECENT] | Apache-2.0 | ~14GB FP16, ~4GB GGUF Q4 | No for interactive, yes batch via llama.cpp at ~5-10 tok/s |
| `Llama-3.2-3B` [RECENT] | Llama Community License—**not permissive** | ~6GB FP16, ~2GB GGUF | Maybe, ~15-25 tok/s CPU |
| `Qwen2.5-3B` [RECENT] | Apache-2.0 | ~6GB FP16, ~2GB GGUF | Maybe, ~20-30 tok/s CPU |
| `Phi-3-mini-3.8B` [RECENT] | MIT | ~8GB FP16, ~2.5GB GGUF | Yes, ~15-20 tok/s CPU |
| `flan-t5-small/base` [STABLE] | Apache-2.0 | 0.3/0.8GB FP16 | Yes, ~60-80 tok/s CPU via ONNX, too small for complex extraction |
| `NousResearch/Hermes-2-Pro-8B` [RECENT] | Apache-2.0 | ~16GB FP16, ~5GB GGUF | No for interactive, batch only |

**Blunt assessment:** CPU-only with a 7-8B model is a batch-job story. If you want 100ms p95 or interactive attribute extraction, you need GPU. If you compromise on `Phi-3-mini` (MIT), it might work at ~10-15 tok/s on CPU, which is borderline for interactive use.

### Image Models
| Model | Licence | Size | CPU Tolerable? |
|-------|---------|------|----------------|
| `CLIP-ViT-B/32` [STABLE] | MIT | ~350MB | Yes for inference (~10ms/img), slow at 1M-index-time |
| `CLIP-ViT-L/14` [STABLE] | MIT | ~880MB | Yes, ~20ms/img |
| `SigLIP-base` [RECENT] | Apache-2.0 | ~350MB | Yes, competitive with CLIP-L |

---

## 3. Embeddings Deep-Dive

**Should you move off `multilingual-e5-small`? Yes.** Not because it's bad—it's good—but because you're leaving measurable quality on the table.

### Realistic CPU-Viable Candidates

| Option | Retrieval Quality (relative) | Multilingual | Dims | Storage at 1M SKUs | Latency/query (CPU) | Licence |
|--------|------------------------------|--------------|------|---------------------|---------------------|---------|
| `e5-small` (current) | Baseline | EN+ES decent | 384 | ~1.5GB raw, ~3GB HNSW | ~1-2ms | MIT |
| `e5-base | +8-12% nDCG | Strong | 768 | ~3GB raw, ~6GB HNSW | ~2-3ms | MIT |
| `e5-large | +12-18% | Strongest | 1024 | ~4GB raw, ~8GB HNSW | ~4-6ms | MIT |
| `gte-multilingual-base` | Comparable to e5-base | Strong | 768 | ~3GB | ~2-3ms | MIT |
| `bge-m3` | Comparable to e5-large, better for dense+sparse | Excellent | 1024 | ~8GB HNSW | ~4-5ms | MIT |

**The case for staying:** e5-small is cheap, fast, and you have it running. Your nDCG@10 for vector alone is 0.492 vs. lexical 0.527—the vector path is underperforming lexical. That's the core problem. With a better embedding model, vector should beat lexical; fusion should jump from 0.537 to ~0.55-0.56, potentially making the cross-encoder's job redundant for many queries.

**The concrete recommendation: `multilingual-e5-base`.**

- +8-12% retrieval quality for 2x memory and ~1ms extra latency. That's the best quality-per-byte-per-latency trade.
- The jump from base to large is smaller relative to small→base, and at 8GB + 8GB HNSW you're now asking Solr to do 16GB of ANN work per query, which is heavy for 4 cores.

**Memory/Build cost for e5-base at 1M SKUs:**
- Raw vectors: 768 × 4 bytes = 3,072 bytes/SKU → ~3GB
- HNSW graph overhead: ~1.5-2x raw → ~5-6GB resident
- Index build: expect 2-4 hours on 4 cores, CPU-bound; double-quantize if possible.
- **Is Solr 10 the right engine at this scale?** Solr's HNSW is HNSW; a dedicated FAISS/Vald/Milvus would be faster for ANN specifically, but the integration cost of a second engine (redundancy, ops, data sync) rarely pays off at 1M SKUs. You're just at the edge where Solr's ANN is still acceptable. Stay with Solr unless you hit 5M+ SKUs.

**The one thing to check: `e5-large-instruct` [RECENT]** — it's instruction-tuned, which for retrieval with a "retrieve products matching" prefix can add +5-10% beyond e5-large, but verify it doesn't require a corpus-specific prompt.

---

## 4a. Classical ML Toolbox

### Gradient Boosted Trees / LambdaMART — **The highest-value classical move**
- **Where:** Reranking (Job 5) and potentially as a fallback for facet recommendation.
- **Data:** You have query-product pairs and human relevance labels (5,482). Train a LambdaMART model over features: lexical score, vector score, RRF fused score, term overlap, price match, brand match. Expected nDCG gain: +2-4 points over fusion alone.
- **Hardware:** LightGBM/CatBoost on 4 CPU cores is trivial (seconds of training, ~1ms inference per doc in Python).
- **Operational cost:** Low. Solr 10 LTR contrib module is stable.
- **Verdict:** This is the industry-standard ranking approach for a reason. It will beat the static RRF fusion and likely match or beat the cross-encoder on your measured set—at a fraction of the latency cost (adds ~1-2ms vs. 40-120ms).
- **But:** it relies on features you have today (lexical + vector scores). It won't understand semantics beyond what embeddings capture.

### Logistic Regression / Linear SVM for Classification
- **Where:** Jobs 1, 2, and 7 (intent classification).
- **Data:** For Attribute Archetype, you have attribute names; label 1-2K examples once, train a linear model. For Business Type, if you have catalogue names, label 10 per class, train.
- **Hardware:** Trivial on 4 cores. Inference is microseconds.
- **Verdict:** This beats neural classifiers at this scale and label budget. It's explainable, fast, and easily updated.

### Collaborative Filtering — **Blocked without click data**
- **Data:** You have ZERO user behaviour. Item-item/ALS requires at least some implicit or explicit feedback.
- **Unlock:** The moment you have click/add-to-cart events (even 1-2K users' worth, anonymized), you can build item-item via matrix factorization. For "frequently viewed together", ALS on implicit clicks will be far better than association rules.
- **Verdict:** Don't build it now. Build the data plumbing now so it's ready later.

### Association Rule Mining (Apriori/FP-Growth)
- **Where:** Bundle discovery and "frequently bought together".
- **Data:** With clicks, you can mine co-occurrence. Without clicks, you have NO purchase data, so this is dead-in-the-water until behavioural events are enabled.
- **Verdict:** Not now.

### Clustering (k-means, HDBSCAN)
- **Where:** Taxonomy discovery (grouping products into emergent categories) and near-duplicate detection (find products that are actually the same item from different suppliers with slightly different titles).
- **Data:** Embeddings you already have.
- **Hardware:** K-means on 1M 384-dim vectors is a few minutes per run on 4 cores. HDBSCAN is slower (~30-60 min).
- **Verdict:** This is genuinely useful for taxonomy, especially in marketplace situations with listing duplicates. Near-duplicate detection is a data-quality asset you should ship.

### Classical NLP: spaCy NER / CRF
- **Where:** Job 7 (query entity recognition), Job 6 (attribute extraction fallback).
- **Data:** spaCy has good pretrained EN+ES models; fine-tune on your catalogue's specific entity types (brands, product lines, sizes).
- **Hardware:** spaCy on CPU is ~1-5ms per query. CRF is slower but still CPU-friendly.
- **Verdict:** For query understanding, spaCy NER is the right call. For attribute extraction, it's a fallback if you can't use an LLM; it'll capture the common patterns (e.g., "color: red", "size: 42") but struggle on free-form supplier text.

### Anomaly / Outlier Detection
- **Where:** Catalogue data quality (bad prices, wrong units, mis-categorised products).
- **How:** Isolation Forest over numeric features (price, weight, dimensions, category entropy) flagged per product. This catches the 1-5% of catalogue entries with bad data.
- **Hardware:** Lightweight on 4 cores.
- **Verdict:** Ship it if you have a QA workflow, but it's not a search-quality lever.

### Classical IR (No ML): BM25 Tuning, Query Expansion, PRF
- **Where:** Your lexical path (edismax).
- **What:** Tune k1 and b for your catalogue. Implement pseudo-relevance feedback (expand query with top-3 terms from top-10 docs). Expected nDCG gain: +1-2 points on lexical alone. Cheap, fast, explainable.
- **Verdict:** Do this before spending any more on neural. It's the highest-quality-per-effort move for lexical.

---

## 4b. Local LLMs: Realistic CPU-Only Performance

**Blunt answer:** For interactive 100ms p95, CPU-only local LLMs are not viable for anything above ~5B parameters quantized to 4-bit, and even then you're at 10-20 tok/s. For **batch** jobs (overnight attribute extraction), a 7B model at 4-bit is fine.

| Model (quantized) | Tokens/sec on 4 CPUs (GGUF) | Interactive viable? | Note |
|-------------------|----------------------------|---------------------|------|
| `Phi-3-mini-3.8B` Q4 | ~15-25 tok/s | Borderline (500ms response for 10 tokens) | Best MIT licence option |
| `Qwen2-3B` Q4 | ~20-30 tok/s | Borderline | Apache-2.0, solid |
| `Qwen2-7B` Q4 | ~5-10 tok/s | No for interactive | Batch-only, best quality for extraction |
| `Llama-3.2-3B` Q4 | ~10-20 tok/s | Borderline | Restricted licence, avoid |
| `flan-t5-base` FP16 | ~60-80 tok/s | Yes for simple extraction, weak for complex | Apache-2.0, explains well |

**The distinction that matters:** Attribute extraction (Job 6) is a *context* task—you feed a product description, get structured fields. A 7B model will be good. A 3B model will be worse but may be *good enough* for common patterns. If you want quality, it's batch or GPU.

**Recommendation:** Use `Phi-3-mini-3.8B` for interactive extraction if you can tolerate ~500ms latency, or `Qwen2-7B` for a nightly batch job. Both are Apache-2.0—**avoid Llama-3.2-3B's restricted licence.**[UNSURE] on Llama-3.2 specifically; verify licence if it's on your shortlist.

---

## 4c. Head-to-Head Decision Table

| Job | Plain Stats/Rules | Classical ML | Embeddings | Local LLM | **Winner** | Reason |
|-----|-------------------|--------------|------------|-----------|-----------|--------|
| 1. Business type | Keyword rules | Linear SVM over TF-IDF | Cosine sim to exemplars | Overkill | **Classical ML** | Cheap, explainable, 90%+ acc |
| 2. Attribute archetype | Rules for common patterns | Linear SVM over attr-name embeddings | n/a | Overkill | **Classical ML** | Fast, accurate on short text |
| 3. Facet recommendation | Your entropy/coverage scorer | GBM over stats | n/a | n/a | **Stats** | Frequency/selectivity is a stat problem |
| 4. Embeddings for retrieval | n/a | n/a | e5-base | n/a | **Embeddings** | Best quality/storage/latency trade |
| 5. Reranking | BM25 tune | **LambdaMART LTR** | n/a | Cross-encoder | **Cross-encoder for top-20, LambdaMART as fallback** | Cross-encoder is higher quality; LambdaMART is 10x cheaper latency |
| 6. Attribute extraction | Regex rules for known patterns | CRF/spaCy | n/a | **Qwen2-7B batch** | **7B LLM (batch)** for complex; CRF for core pattern | Free-form needs semantics; batch is viable |
| 7. Query understanding | Regex for known queries | **spaCy NER + linear intent** | n/a | Overkill | **Classical ML** | NER is exactly this; LLM is slow and overpriced |
| 8. Image search | n/a | n/a | **CLIP** | n/a | **Embeddings (CLIP)** | Only viable shared text-image space |

---

## 5. What's Actually Changed Since Early 2026

**In the LLM family [UNSURE on specifics]:**
- Runtimes (llama.cpp, vLLM, Ollama) have improved CPU inference via AVX/ARM optimizations—expect 1.5-2x faster tokens/sec than early 2025 numbers.
- 3-4B parameter models have become genuinely usable for extraction (e.g., Qwen2.5-3B, Phi-3.5-mini). The "7B minimum" assumption from late 2024 is stale; small models are now surprisingly capable for structured extraction.
- ONNX export of transformer models is mature; int8 quantization for cross-encoders and embeddings works with minimal quality loss (<1%).

**In classical ML (confident):**
- LightGBM/CatBoost automatic GPU support means LTR training is faster if you have GPU, but CPU is still plenty for your 5,482 labels.
- **The field has firmly settled on hybrid retrieval + neural reranking, not end-to-end neural ranking.** You should not expect an LLM to beat a cross-encoder + LambdaMART combination at your scale.

**What has NOT changed [UNSURE]:**
- CPU-only inference of large LLMs (7B+) still remains batch-only. That's physics.
- Solr's ANN performance hasn't improved dramatically; it's still HNSW and the graph build time and memory are the same.

---

## 6. No-Training-Data Problem

**Genuinely blocked (requires behavioural data):**
- **Collaborative filtering (recommendations)**: No clicks = no signal.
- **Learning-to-rank with behavioural features**: You can't rank by popularity, recency, or user-specific intent without clicks.
- **"Frequently bought together"**: No.

**Not blocked (zero-shot/statistical answers exist):**
- **All classification jobs (1, 2, 7)**: Labelled examples from your own catalogue are cheap to create (even 100-500 examples per class). You have the data; you don't have ML labels. Create them.
- **Facet recommendation**: Your statistical scorer works.
- **Retrieval + Reranking**: No training needed; embed and cross-encode.
- **Image search**: CLIP is zero-shot.

**What the click data unlocks LATER:** personalisation, popularity bias correction, learning-to-rank features, "users also viewed". For Phase 1, none of that matters.

---

## 7. Cost of Ownership: Final Recommended Model Set

**Models you should ship:**

| Model | Job | Memory | Latency/call | Licence |
|-------|-----|--------|--------------|---------|
| `multilingual-e5-base` | Embedding for retrieval (Job 4) | ~3GB raw, 6GB HNSW | ~2ms | MIT |
| `cross-encoder/mmarco-mMiniLMv2-L12` | Reranking (Job 5) | ~480MB ONNX | ~35ms@top-20 | Apache-2.0 |
| `Phi-3-mini-3.8B` Q4 (batch-only) | Attribute extraction (Job 6) | ~2.5GB | 10-30 tok/s | MIT |
| `spaCy en_core_web_lg` + `es_core_news_lg` | Query understanding (Job 7) | ~1GB | ~5ms/query | MIT |
| `CLIP-ViT-B/32` | Image (Job 8) | ~350MB | ~10ms/img | MIT |

**Total RAM footprint: ~13GB** (e5-base inference ~1.5GB, HNSW 6GB, cross-encoder 0.5GB, spaCy 1GB, Phi-3 batch-only 2.5GB). Add OS/Solr/application overhead → **recommend 32GB minimum, 64GB comfortable.**

**Models you should REFUSE:**
- Any 7B+ LLM in the request path (latency impossible on CPU, RAM cost, CVE surface).
- Image+text CLIP in the request path.
- Llama-3.x-3B/7B due to licence—use Qwen or Phi instead.
- Multiple embedding models (one for retrieval, one for attributes, one for images). Consolidate on e5-base for text and CLIP for images.

---

## 8. Phased Plan (Optimized for Quality at 100ms)

### Phase 1: Upgraded Embeddings + LTR on Fusion Features
- **Build:** Switch to `multilingual-e5-base`. Train a LambdaMART/LightGBM model over your existing fusion outputs (lexical score, vector score, RRF, term overlap) on the 5,482 human labels. Keep e5-small as an offline feature for comparison.
- **Quality gain:** +8-12% retrieval nDCG from embeddings alone; +2-4 points on top from LTR. You should see fusion nDCG > 0.56 without the cross-encoder. This could be your new baseline before reranking.
- **Latency:** +1-2ms (e5-base) + ~1ms (LTR) → total request ~80ms without cross-encoder. Fits budget with room.
- **Memory:** +3GB (e5-base) + ~500MB (LTR model).
- **End state:** You may not need the cross-encoder at all. Test it.

### Phase 2: Optimize the Cross-Encoder
- **Build:** Switch to `mmarco-mMiniLMv2-L12` (multilingual). Quantize to ONNX int8. Reduce rerank depth to top-20.
- **Expected quality:** +2-3 nDCG above Phase 1 fusion (from cross-encoder), now covering Spanish better.
- **Latency:** ~20-35ms for top-20 on 4 cores → total p95 ~105ms. If over budget, drop to top-10 or add 2 cores (see Section "The Tension" below).
- **Decision point:** Measure nDCG with cross-encoder enabled vs. LTR-only. If the delta is <0.5 points, **drop the cross-encoder** (latency saved forever).

### Phase 3: ML for Jobs 1, 2, 7
- **Build:** Linear classifiers for business type, attribute archetype, and query intent; spaCy NER for query entities. Deploy in a preprocessing step at query time (fast, ~5ms).
- **Quality gain:** Indirect—better facets, better query understanding for suggestions/autocomplete. Hard to quantify directly, but it makes the product feel smarter.
- **Latency:** +5ms per query. Budget is tight; run these in a secondary pass (off the p95 path) for suggestions.

### Phase 4: LLM for Attribute Extraction (batch)
- **Build:** Offline, nightly batch job using Qwen2-7B-Q4 or Phi-3-mini to parse supplier descriptions into attributes. Feed extracted attributes into Solr facets.
- **Quality gain:** High for catalogue hygiene, especially for marketplace catalogues with poor metadata. But this is not a query-path gain; it's an index-quality gain.
- **Latency:** Overnight batch, not in the p95 path.
- **Depends on:** GPU or patience. Without GPU, use Phi-3-mini and accept lower recall on unusual attribute phrasings.

### Phase 5: CLIP Image Search (deferred)
- **Build:** CLIP-ViT-B/32 for image_vector. Enable "search by image" and "find visually similar".
- **Quality gain:** New capability, not direct search-quality. For apparel specifically, this is a strong differentiator (colour/pattern/style).
- **Cost:** Index-time GPU (1M images × 10ms = ~3 hours on 4 GPUs). Infer on CPU at query time is fine (~10ms).
- **Depends on:** GPU availability at index time.

---

## 9. Evaluation Protocol You Can Run Yourself

**For the embedding upgrade (Phase 1):**
- On your 4,998 doc / 5,482-judgement set, run nDCG@10 for: e5-small (baseline), e5-base, e5-large, gte-multilingual-base. Use the **same** Solr HNSW parameters and RRF fusion weights.
- **Falsify if:** e5-base nDCG is not ≥ 0.50 (you're currently at 0.49). If base doesn't beat small by ≥1.5 points, stay on small; you have a quality problem elsewhere (possibly HNSW parameters need tuning).

**For the cross-encoder decision (Phase 2):**
- Create an ablation set: Without cross-encoder (Phase 1 LTR), With ms-marco-MiniLM (current), With mmarco-mMiniLMv2-L12-quantized, With rerank depth 20 vs. 40.
- **Falsify if:** The quantized multilingual cross-encoder at depth-20 gains <0.8 nDCG over LTR-only. If so, drop cross-encoder. If it gains ≥1.0, keep it and accept the 20-35ms cost.
- **Sample size:** You have 5,482 judgements; split 80/20 for train/eval. Use repeated 5-fold CV and report mean ± std. With this n, a 0.5-0.8 point nDCG difference is significant (paired t-test, p<0.05).

**For LambdaMART vs. static fusion:**
- Compare fusion-only vs. LTR on the held-out 20%. LTR should beat RRF fusion by ≥0.5 nDCG to justify the model.
- Test with different feature sets: lexical-only, vector-only, both, plus cheap extra features (product popularity if you have any, recency age).

**For LLM attribute extraction:**
- Take 500 supplier descriptions. Extract attributes via: current regex/(rule system), Phi-3-mini Q4 on CPU, Qwen2-7B-Q4 on GPU (gold standard). Have a human judge the precision/recall of attribute extraction.
- **Falsify if:** Phi-3 doesn't beat the regex system by >10% precision-recall. If not, skip LLM; classical is good enough.

---

## 10. What You're Not Asking + Blunt NOT-DO's

### What you're not asking:

1. **The trade-off between query latency and result quality isn't one-dimensional.** You're stuck on 100ms end-to-end. What's the *task*? For a retailer, p95 of 150ms might be acceptable if it means nDCG 0.55 vs. 0.52. You should negotiate the p95 budget with the customer based on quality, not assume 100ms is absolute. **Recommend: measure both; present the trade-off curve.**

2. **HNSW parameters matter as much as the model.** Are you using `efConstruction=200`, `M=16`, `efSearch=100`? With 1M SKUs, these parameters change recall by 10-20% at similar latency. Test your HNSW config before switching models.

3. **Facet ordering and dynamic faceting** are a bigger UX win than many search-quality improvements. You're focused on retrieval; retailers buy "search that works" but *experience* "search that feels fast and curated". Statistics-driven facet ranking is cheap.

4. **The cold-start problem for Spanish.** You said EN/ES only; e5-base handles both. But your human judgements are probably English-heavy. Your evaluation needs to *undertake* a Spanish judgement set (at least 500 judgements) or you're optimising English blind.

5. **Query rewriting and spelling correction.** A typo-tolerant query ("nike runnig shoes") is a huge quality lever that no model above addresses. Use a character-level n-gram spelling corrector (from Solr's built-in or a simple edit-distance model) before hitting retrieval.

### Blunt NOT-DO's:

**1. Do NOT use an API LLM for anything in the request path.** You said it breaks the product promise, and it does. But a human-supervised, offline, one-off use of an API LLM (e.g., generating the 500 training labels for attribute extraction, or generating seed exemplars for business-type classification) would be *acceptable*. Flag this explicitly so the team isn't silently blocked by ideology where a one-time API call for *labelling* is fine as long as no runtime dependency exists.

**2. Do NOT build a local LLM into the query path.** Your tension is already at 266ms vs. 100ms. Adding a 7B model to the p95 path is a non-starter on CPU. That's not an engineering problem; it's a pricing decision. If the owner insists on LLM-powered query understanding, either it's batch-only or you ask for the GPU budget.

**3. Do NOT swap RRF for an ensemble of BM25 + dense without first measuring.** RRF fusion is simple and robust. The danger is that replacing it with a learned weighted combination (e.g., `lexical × α + vector × β`) can overfit to your 5K-judgement set. RRF with tuned k is nearly as good and doesn't need validation. **Only adopt learned fusion if RRF's fused nDCG is >1 point below LTR fusion.**

**4. Do NOT buy a GPU "just in case" for inference.** You either have a GPU for Phase 4 batch LLM, or you don't. If you don't, you ship Phase 4 with Phi-3-mini Q4 on CPU overnight—it's slow but viable. GPUs add a huge ops burden (drivers, cooling, containerisation) that enterprise customers may not want.

**5. Do NOT build an in-house CLIP alternative.** There is no better open-weight text-image space. If image search matters, CLIP. If it doesn't, drop the image_vector field entirely for now.

**6. Do NOT ignore Solr's LTR module.** You're writing fusion logic in your application layer. Solr 10 has a stable LTR contrib. Training and deploying LTR in Solr means your ranking is co-located with retrieval, removing the extra network hop of the app-layer fusion, directly helping the 100ms p95. This is not a model *switch*, it's a latency *win*.

**7. Do NOT assume the cross-encoder's gain is worth its cost.** You measured 0.537 → 0.569 with cross-encoder. That's +3.2 points. But an upgraded embedding (e5-base) plus LTR might get you to ~0.55 without any cross-encoder in the path. The remaining +0.02 from the cross-encoder might not justify the latency hit for many retailers. **The cross-encoder should be an opt-in premium tier, not the default.**

---

## Final Blunt Summary

**Your biggest quality-per-effort move: upgrade embeddings to `multilingual-e5-base`, tune Solr HNSW parameters, train a LambdaMART LTR model in the application layer (or Solr LTR), and test whether the cross-encoder is still worth it.** If it's not, you've solved the p95 tension. If it is, quantize it to int8 and shrink depth to 20; accept ~105ms p95 or add 2 cores.

**The LLM temptation—attribute extraction and query understanding—is real but belongs in batch/preprocessing, not the query path.** Be explicit with the business owner: CPU-only makes LLM interactive impossible; batch-only is viable; GPU is a pricing decision for the customer, not a blocker.

Prioritize: embeddings (Phase 1) → LTR (Phase 1) → cross-encoder optimization (Phase 2) → attribute extraction batch (Phase 4) → image search (Phase 5). Done right, you ship a product that beats the SaaS competitors on quality and privacy, not on fashion.
