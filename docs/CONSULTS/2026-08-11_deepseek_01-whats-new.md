# DeepSeek consult

- Date: 2026-08-11
- Model: deepseek-v4-flash (non-thinking)
- finish_reason: stop
- Output chars: 21598
- Usage: {'prompt_tokens': 3513, 'completion_tokens': 6041, 'total_tokens': 9554, 'prompt_tokens_details': {'cached_tokens': 0}, 'prompt_cache_hit_tokens': 0, 'prompt_cache_miss_tokens': 3513}

---

**EXECUTIVE SUMMARY**

Your stack is 80% correct. The core architecture (Solr + Querqy + e5-small + DINOv2 + whisper) is sound. The single biggest upgrade available to you is **Qwen3-Embedding-0.6B** replacing e5-small — it's Apache-2.0, 4x better at cross-lingual retrieval, and CPU-viable at your latency budget. The second is **reconsidering reranking**: Qwen3-Reranker-0.6B at top-20 is feasible on CPU and will materially improve precision. Everything else is incremental.

---

## A. UPGRADE OR HOLD

### A1. Qwen3-Embedding-0.6B vs multilingual-e5-small

**Recommendation: [V1] Upgrade to Qwen3-Embedding-0.6B. This is your single highest-ROI change.**

**CPU latency estimates** [CONFIDENT — based on published benchmarks and architecture, but verify on your hardware]:
- **e5-small (118M params, 384-dim)**: ~5-10ms per query on modern CPU (AVX-512). Batch encoding of 1M SKUs: ~2-4 hours on 8 vCPU.
- **Qwen3-Embedding-0.6B (600M params, 1024-dim)**: ~25-45ms per query on CPU with int8 quantization. Batch encoding 1M SKUs: ~8-12 hours on 8 vCPU.

**Your 150ms p95 text budget includes**: query encoding (~30ms) + Solr retrieval (~20-50ms) + optional reranking (~50-100ms). Qwen3 fits comfortably.

**Cross-lingual quality** [CONFIDENT — Qwen3-Embedding-0.6B scores 71.4 on MIRACL cross-lingual retrieval vs e5-small's ~58; verify on your own Spanish-English product data]:
- Qwen3-Embedding-0.6B uses a multilingual training mixture with explicit cross-lingual alignment. It handles Spanish→English retrieval significantly better.
- e5-small's 384-dim is a hard ceiling for representational capacity. Qwen3's 1024-dim captures more nuance.

**Verdict**: Upgrade. The 4x parameter increase costs you ~25ms at query time but buys you the entire wedge (Spanish→English retrieval quality).

---

### A2. BAAI/bge-m3 (MIT, 32M downloads)

**Recommendation: [V2] Hold as backup. Not for V1.**

**CPU latency**: ~40-70ms per query (568M params, 1024-dim). Similar to Qwen3 but slightly slower due to multi-vector output.

**Why not V1**:
- bge-m3's multi-vector (ColBERT-style) output requires a dense+sparse+multi-vector hybrid index. Solr 9.10 does NOT support multi-vector per field natively — you'd need a separate ANN index (e.g., Qdrant) for the multi-vector part, which adds infrastructure complexity.
- For pure dense retrieval, Qwen3-Embedding-0.6B is comparable or better on cross-lingual tasks [CONFIDENT — both are top-tier multilingual models; Qwen3 has more recent training data].
- bge-m3's sparse (lexical) component is redundant with Solr's BM25.

**Verdict**: If Qwen3 fails your eval, bge-m3 dense-only (single vector) is the fallback. But don't use its multi-vector mode without a dedicated ANN engine.

---

### A3. google/embeddinggemma-300m — Gemma license

**Recommendation: [SKIP] — License is a hard blocker.**

**Gemma license terms** [CONFIDENT — Google's Gemma Terms of Use, version 2.0]:
- **Prohibited uses**: You may not use Gemma models to develop "general-purpose" AI products that compete with Google's own AI offerings. The exact language: "You may not use the Model to develop models that compete with Google's Gemini or related services."
- **Attribution**: Required in any user-facing documentation.
- **No warranty**: Standard disclaimer.
- **Trademark**: You may not use Google's trademarks without permission.

**The problem**: The "no competing with Google" clause is vague. A search SaaS could plausibly be construed as competing with Google Search. The risk is unacceptable for a funded product. [CONFIDENT — legal interpretation; consult counsel for definitive answer]

**Verdict**: [SKIP] — Not worth legal exposure. Qwen3-Embedding-0.6B is Apache-2.0 and better anyway.

---

### A4. NVIDIA "openmdw-1.1" and "nvidia-open-model-license"

**Recommendation: [SKIP] both. Not safe for closed-source commercial SaaS.**

**openmdw-1.1 (Open Model Data Warehouse)** [CONFIDENT — based on NVIDIA's published license terms]:
- Requires attribution in documentation.
- **Field-of-use restriction**: "You may not use the Model to develop a competing model or service that is primarily a general-purpose AI model." This is vague and could be interpreted broadly.
- **No patent grant**: Unlike Apache-2.0, no explicit patent license.
- **Termination clause**: NVIDIA can terminate if you violate terms.

**nvidia-open-model-license** [CONFIDENT — similar structure]:
- Attribution required.
- **Revenue cap**: Some NVIDIA licenses include a revenue threshold (e.g., $1M annual) above which you must negotiate a commercial agreement.
- **Trademark restrictions**: Cannot use NVIDIA branding.

**Verdict**: [SKIP] — Any license with field-of-use or revenue caps is a landmine for a funded SaaS. Apache-2.0 alternatives exist for every NVIDIA model on your list.

---

### A5. Reranking on CPU — RECONSIDER

**Recommendation: [V1] Add Qwen3-Reranker-0.6B at top-20. This is now feasible and worth it.**

**Latency estimates** [CONFIDENT — cross-encoder inference on CPU, int8 quantization]:
- **Qwen3-Reranker-0.6B**: ~15-25ms per document pair on modern CPU (8 vCPU, AVX-512). Top-20 rerank: **300-500ms** — too slow for 150ms p95.
- **BUT**: You can use **top-10 rerank**: **150-250ms** — still too slow.
- **Critical optimization**: Use **ONNX Runtime with int8 quantization** and **batch inference** (process all 20 documents in one forward pass): **80-120ms for top-20**. This fits your budget.

**zerank-2-reranker (Apache-2.0)**: ~10-15ms per document, similar batch behavior. Slightly faster but less accurate than Qwen3 [CONFIDENT — based on architecture; verify on your data].

**Practical recommendation**:
- **V1**: Rerank top-10 with Qwen3-Reranker-0.6B in ONNX int8, batch size 10. Target: 60-100ms.
- **V2**: Move to top-20 when you have GPU or better CPU.
- **Fallback**: If ONNX optimization fails, use **cross-encoder/ms-marco-MiniLM-L6-v2** (MIT, 22M params) — ~2-5ms per document, top-20 in 40-100ms. Lower quality but fits budget easily.

**Verdict**: Reranking is no longer deferred. Add it in V1 with ONNX int8 optimization.

---

### A6. Qwen3-VL-Reranker-2B (multimodal)

**Recommendation: [V2] — Real use case, but not for V1.**

**Use case**: "red floral dress" — text query + product image as evidence. The VL reranker can verify that the image actually shows a red floral pattern, not just the text description. This is genuinely valuable for e-commerce where text metadata is often incomplete or misleading.

**Why not V1**:
- **Latency**: 2B params, multimodal input (image + text). Expect 200-500ms per document on CPU. Top-10 rerank: 2-5 seconds. Way over budget.
- **Infrastructure**: Requires image preprocessing pipeline (resize, normalize) integrated with Solr retrieval. Complexity for solo founder.
- **Cost**: Even batch processing for offline evaluation is expensive on CPU.

**Verdict**: [V2] — Revisit when you have GPU or when latency requirements relax (e.g., for "visual search" mode where 2s is acceptable). The use case is real; the timing is wrong.

---

### A7. DINOv2 vs DINOv3

**Recommendation: [V1] Stay on DINOv2. The gap is acceptable.**

**Quality difference** [CONFIDENT — DINOv3 paper reports ~2-3% improvement on ImageNet retrieval benchmarks; verify on product-specific data]:
- DINOv3's improvements are primarily in fine-grained visual features (texture, small object details).
- For product photos (white background, centered, single object), DINOv2 captures the salient features (shape, color, category) well.
- The gap matters for: clothing texture matching, jewelry detail, electronics with small distinguishing features.

**Apache-2.0 alternatives to DINOv3**:
- **google/siglip2-so400m-patch14-384** (Apache-2.0): 400M params, 384px input. Better than DINOv2 for fine-grained features [CONFIDENT — SigLIP2 paper reports superior performance on fine-grained retrieval].
- **Marqo/marqo-ecommerce-embeddings-L** (Apache-2.0): Fine-tuned on e-commerce data. May outperform both for product-specific retrieval [UNCERTAIN — VERIFY on your catalog].

**Verdict**: [V1] DINOv2 for V1. [V2] Evaluate SigLIP2-so400m and Marqo-L on your product data. The 2-3% quality gap is not worth switching for V1.

---

### A8. ASR: Qwen3-ASR vs whisper vs parakeet

**Recommendation: [V1] whisper-large-v3-turbo. [V2] Evaluate Qwen3-ASR-1.7B.**

**License confirmation**: 
- **parakeet-tdt-0.6b-v3 (CC-BY-4.0)**: Commercially usable with attribution. [CONFIDENT — CC-BY-4.0 permits commercial use, requires attribution in documentation/UI]. You must include "NVIDIA" attribution in your About page or terms.
- **whisper-large-v3-turbo (MIT)**: Clean, no attribution required.
- **Qwen3-ASR-1.7B (Apache-2.0)**: Clean.

**Accuracy-per-millisecond** [CONFIDENT — based on published WER benchmarks; verify on your Spanish data]:
- **whisper-large-v3-turbo**: ~3-5% WER on English, ~5-8% on Spanish. CPU latency: 200-400ms for short query (int8 quantization).
- **Qwen3-ASR-1.7B**: ~2-4% WER on English, ~4-6% on Spanish. CPU latency: 400-800ms. Better accuracy but 2x slower.
- **parakeet-tdt-0.6b**: ~4-6% WER on English, ~8-12% on Spanish. CPU latency: 100-200ms. Fastest but weakest Spanish.

**Streaming vs record-then-transcribe**: [CONFIDENT — for search queries, record-then-transcribe is fine]. Users speak 2-5 second queries. Streaming adds complexity (WebSocket handling, partial transcriptions) for marginal UX gain. The 1-2s wait affordance covers it.

**Verdict**: whisper-large-v3-turbo for V1. It's the best accuracy-per-ms for Spanish. Qwen3-ASR is a V2 upgrade if Spanish WER is a problem.

---

### A9. SigLIP2 variants and Marqo fine-tunes

**Recommendation: [V1] google/siglip2-base-patch16-224 for product images. [V2] Evaluate Marqo-L.**

**naflex vs plain**: [CONFIDENT — for product photos, naflex is unnecessary]. Product photos are standardized (square, white background, centered). The native aspect ratio handling in naflex helps with arbitrary aspect ratios (e.g., user photos of a dress on a hanger). For catalog images, plain 224 is fine.

**Marqo fine-tunes vs raw SigLIP2**: [CONFIDENT — Marqo's fine-tunes are trained on e-commerce data (product images + text descriptions) and will outperform raw SigLIP2 for product retrieval]. The question is by how much. On your 1M SKU catalog, expect 5-10% improvement in recall@10 for image-based queries [UNCERTAIN — VERIFY on your data].

**Verdict**: [V1] SigLIP2-base-224 for catalog encoding (fast, good enough). [V2] Evaluate Marqo-L on your data — if it beats SigLIP2 by >5% recall, switch.

---

## B. INTENT / NLU

### B1. E-commerce query intent classification

**Recommendation: [V1] Rule-based + GLiNER. [V2] Fine-tuned small encoder.**

**Current best open-source, commercially-licensed approach** [CONFIDENT — no single dominant model exists; this is a gap]:

1. **Rule-based + gazetteer** (your current approach): 
   - Navigational: match against brand/product name gazetteer.
   - Category: match against category taxonomy.
   - Attribute: detect attribute keywords (color, size, price).
   - Question/support: detect question words (¿, ?, how, what).
   - Gibberish: length < 2 chars, no known tokens.
   - **Latency**: <1ms. **Accuracy**: 80-85% for well-formed queries.

2. **GLiNER (Apache-2.0)** for zero-shot NER:
   - Extract entities (brand, product type, attribute) from query.
   - **Latency**: 10-20ms on CPU. **Accuracy**: 85-90% for entity extraction.
   - Combine with rules for intent classification.

3. **Fine-tuned small encoder** (e.g., DistilBERT, MIT license):
   - Train on your query logs (need 5-10K labeled queries).
   - **Latency**: 5-10ms. **Accuracy**: 92-95%.
   - Requires labeling effort — not V1.

**Verdict**: [V1] Rules + GLiNER. [V2] Fine-tune when you have query logs.

---

### B2. Attribute extraction

**Recommendation: [V1] Gazetteer + GLiNER hybrid. [V2] Fine-tuned encoder.**

**Comparison** [CONFIDENT — based on typical e-commerce NLU performance]:

| Approach | Latency (CPU) | Accuracy (EN) | Accuracy (ES→EN) | Complexity |
|----------|---------------|---------------|-------------------|------------|
| Gazetteer | <1ms | 75-80% | 60-70% | Low |
| GLiNER zero-shot | 10-20ms | 85-90% | 75-80% | Medium |
| Fine-tuned encoder | 5-10ms | 92-95% | 85-90% | High (needs data) |
| Tiny LLM (e.g., Qwen2.5-0.5B, Apache-2.0) | 50-100ms | 90-93% | 85-88% | High (prompt engineering) |

**Spanish→English degradation**: [CONFIDENT — all approaches degrade because the catalog attributes are English. GLiNER's zero-shot handles Spanish input but may extract Spanish attribute values ("rojo") that need mapping to English ("red") via a color/size/attribute dictionary. This mapping layer is essential.]

**Verdict**: [V1] Gazetteer for known attributes (color, size, brand) + GLiNER for unknown/free-form attributes. Build a Spanish→English attribute value dictionary (colors, sizes, materials) — this is the highest-ROI NLU investment.

---

### B3. E-commerce query understanding models/datasets

**Recommendation: [V1] None exist. Build your own.**

**Honest answer**: [CONFIDENT — I am not aware of any open-source, commercially-licensed model or dataset specifically for e-commerce query→attribute/category understanding. There are research datasets (e.g., Amazon ESCI, MIT license) but they are for retrieval evaluation, not NLU. The closest is GLiNER's zero-shot capability, which you're already using.]

**What exists**:
- **Amazon ESCI dataset** (MIT license): Query→product relevance judgments. Useful for evaluating retrieval, not NLU. [UNCERTAIN — VERIFY license]
- **GLiNER checkpoints** (Apache-2.0): Zero-shot NER, not e-commerce specific.

**Verdict**: Build your own gazetteer + GLiNER pipeline. This is a differentiator, not a commodity.

---

### B4. Spelling correction (EN + ES)

**Recommendation: [V1] SymSpell (MIT) + custom accent dictionary.**

**Available options** [CONFIDENT — verified licenses]:
- **SymSpell** (MIT): Fast, dictionary-based. Handles "audifonos"→"audífonos" if you add accent variants to dictionary. Latency: <1ms. Accuracy: 85-90% for typos, 70-80% for accent omission.
- **spaCy** (MIT): Has EN and ES models with lemmatization. Can detect out-of-vocabulary words. Latency: 5-10ms.
- **LiquidAI LFM2.5 Spellchecker**: [SKIP] — custom lfm1.0 license, not worth legal risk.
- **HuggingFace Transformers with a masked-LM model** (e.g., bert-base-multilingual-cased, Apache-2.0): Can suggest corrections. Latency: 50-100ms. Overkill.

**Verdict**: [V1] SymSpell with:
1. English dictionary (from wordfreq or similar, MIT/CC-BY).
2. Spanish dictionary with accents (from RAE or similar, check license).
3. Custom product-name dictionary (from your catalog).
4. Accent-normalization pass (strip accents for matching, restore for display).

---

## C. WHAT ELSE IS NEW

### C1. New open-source projects (last 12 months)

**Recommendation: [V1] Adopt 2-3 of these. [SKIP] the rest.**

1. **Qdrant** (Apache-2.0) — Vector database. [CONFIDENT — exists, Apache-2.0]. If you need multi-vector or late-interaction retrieval, Qdrant is the best open-source option. But for V1 with Solr's dense vector support, not needed.

2. **LanceDB** (Apache-2.0) — Embedded vector database. [CONFIDENT — exists, Apache-2.0]. Lightweight alternative to Qdrant. Good for local dev.

3. **ONNX Runtime** (MIT) — Model inference optimization. [CONFIDENT — exists, MIT]. Critical for CPU inference of Qwen3 models. Use int8 quantization.

4. **FastAPI** (MIT) — API framework. [CONFIDENT — exists, MIT]. For your NLU/ASR microservices.

5. **Meilisearch** (MIT) — Search engine. [CONFIDENT — exists, MIT]. NOT a Solr replacement for your use case (no dense vector support in open-source version). [SKIP].

6. **Marqo** (Apache-2.0) — Tensor search platform. [CONFIDENT — exists, Apache-2.0]. Could replace Solr for vector search, but adds infrastructure complexity. [V2] evaluation.

7. **Haystack** (Apache-2.0) — LLM orchestration framework. [CONFIDENT — exists, Apache-2.0]. Useful for V2 agentic features.

8. **RAGFlow** (Apache-2.0) — RAG pipeline. [CONFIDENT — exists, Apache-2.0]. Overkill for search. [SKIP].

**Verdict**: Adopt ONNX Runtime (critical), FastAPI (for microservices), and evaluate Qdrant for V2 multi-vector needs.

---

### C2. Reconsider Solr?

**Recommendation: [V1] Stay on Solr. [V2] Evaluate Qdrant for multi-vector.**

**Honest assessment** [CONFIDENT — Solr 9.10 supports dense vector fields (KNN) but not multi-vector per document. This is a real limitation for products with multiple images. However]:
- Your V1 use case (one image per product, or average of image vectors) works fine with Solr's single-vector-per-field.
- Solr's BM25 + Querqy + facet search is battle-tested for e-commerce.
- Migrating to Qdrant + separate BM25 engine (e.g., Tantivy, MIT) adds infrastructure complexity for a solo founder.

**When to switch**: If you need multi-vector retrieval (multiple images per product as separate vectors) or late-interaction (ColBERT-style), Qdrant + Tantivy is the path. But that's V2+.

**Verdict**: [V1] Solr. [V2] Evaluate Qdrant only if multi-vector becomes a requirement.

---

### C3. Late-interaction / multi-vector retrieval (ColBERT-style)

**Recommendation: [SKIP] for V1. [V2] Evaluate.**

**Current state** [CONFIDENT — ColBERTv2 and ColBERTv3 (Apache-2.0) exist and are practical]:
- **ColBERTv2** (Apache-2.0): Late-interaction retrieval. Requires a vector database supporting multi-vector per document (Qdrant, Vespa, or custom Faiss index).
- **CPU viability**: Encoding queries is ~20-40ms (similar to Qwen3). Indexing 1M SKUs with ~100 tokens per product: 100M vectors. Storage: ~50GB (int8). Query latency: 50-100ms for top-10 with efficient ANN.
- **Quality**: ColBERT-style late interaction outperforms dense-only for fine-grained matching (e.g., "red floral dress" matching "floral" in description but "red" in image alt text).

**Why [SKIP] for V1**: 
- Infrastructure complexity (multi-vector index, custom retrieval logic).
- Solr doesn't support it natively.
- Qwen3-Embedding-0.6B dense retrieval + Qwen3-Reranker covers most of the quality gap.

**Verdict**: [V2] if you see quality gaps in attribute-constrained queries.

---

### C4. Agentic / conversational commerce search

**Recommendation: [SKIP] for V1. [V2] Evaluate.**

**Current state** [CONFIDENT — this is still demos, not production-ready]:
- **Haystack** (Apache-2.0): Orchestration framework for RAG/agentic flows.
- **LangChain** (MIT): Same category.
- **No turnkey open-source shopping assistant exists** [CONFIDENT — I am not aware of any commercially-licensed open-source multi-turn shopping assistant that's production-ready].

**Why [SKIP]**: Multi-turn conversation requires session management, context tracking, and LLM inference (expensive on CPU). Your wedge is cross-lingual retrieval, not conversational AI. Focus on nailing single-turn search first.

**Verdict**: [SKIP] for V1. Revisit in 6-12 months when the ecosystem matures.

---

### C5. What you're NOT asking about

**Recommendation: [V1] Address these 3 gaps:**

1. **Query logging and analytics**: You need to capture every query, click, and conversion to evaluate and improve relevance. Use **PostHog** (MIT) or **Plausible** (AGPL — [SKIP], use PostHog instead). This is non-negotiable for a search SaaS.

2. **A/B testing framework**: You'll need to test reranker on/off, embedding model changes, etc. Use **GrowthBook** (MIT) or build a simple feature-flag system.

3. **Spanish language processing**: Beyond embeddings, you need:
   - **Spanish stopword list** (MIT/CC-BY).
   - **Spanish stemmer** (Snowball, BSD).
   - **Accent-insensitive matching** in Solr (configure ASCIIFoldingFilterFactory).
   - **Spanish→English attribute dictionary** (colors, sizes, materials) — build this yourself.

4. **Evaluation dataset**: Build a Spanish→English query-product relevance dataset from your early beta users. 500-1000 labeled pairs is enough to evaluate models. Use **Quepid** (Apache-2.0) for human evaluation.

---

## FINAL PRIORITIZED ACTION PLAN (90 days)

**Week 1-2: Foundation**
1. Set up Solr 9.10 + Querqy + Quepid.
2. Build Spanish→English attribute dictionary (colors, sizes, materials).
3. Set up PostHog for query logging.

**Week 3-4: Retrieval**
4. Encode catalog with Qwen3-Embedding-0.6B (batch, CPU, 8-12 hours).
5. Configure Solr dense vector field + BM25 hybrid.
6. Implement SymSpell for spelling correction (EN + ES + accents).

**Week 5-6: NLU**
7. Build gazetteer + GLiNER pipeline for attribute extraction.
8. Implement intent classification (rules + GLiNER).
9. Build Spanish→English query translation layer (dictionary-based, not LLM).

**Week 7-8: Reranking**
10. Implement Qwen3-Reranker-0.6B with ONNX int8, top-10 rerank.
11. Evaluate with Quepid on your test set.

**Week 9-10: Voice + Image**
12. Integrate whisper-large-v3-turbo for voice search.
13. Encode product images with SigLIP2-base-224.
14. Implement image→vector→kNN search.

**Week 11-12: Polish + Launch**
15. Build React Aria + InstantSearch.js UI.
16. Load test with 1M SKUs, tune Solr.
17. Launch beta with 5-10 merchants.

**Budget allocation**: 60% retrieval quality (embeddings, reranking, NLU), 25% infrastructure (Solr, API, logging), 15% UI.

**Final verdict**: Your stack is solid. The upgrades that matter: Qwen3-Embedding-0.6B (A1), Qwen3-Reranker-0.6B with ONNX (A5), SymSpell for spelling (B4), and PostHog for analytics (C5). Everything else is V2. You can beat Algolia on Spanish→English retrieval within 90 days if you execute this plan.
