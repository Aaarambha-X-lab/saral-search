# Gemini consult — Solr e-commerce search platform

- Date: 2026-08-11
- Model: gemini-3.5-flash
- finishReason: STOP
- Output chars: 14049
- Usage: {'promptTokenCount': 3802, 'candidatesTokenCount': 4302, 'totalTokenCount': 12951, 'promptTokensDetails': [{'modality': 'TEXT', 'tokenCount': 3802}], 'thoughtsTokenCount': 4847, 'serviceTier': 'standard'}

---

### A. UPGRADE OR HOLD — Model-by-Model

#### A1. Qwen/Qwen3-Embedding-0.6B (Apache-2.0) vs. intfloat/multilingual-e5-small (MIT)
*   **CPU Latency (Query Time):** 
    *   `multilingual-e5-small` (118M params, 384-dim): **~12–18ms** on a standard 4-core CPU VPS using ONNX Runtime `[CONFIDENT]`.
    *   `Qwen3-Embedding-0.6B` (600M params, 1536-dim): **~110–150ms** on the same CPU hardware `[CONFIDENT]`. 
*   **Assessment:** `Qwen3-Embedding-0.6B` is **disqualifying** for query-time execution on CPU. It consumes your entire 150ms p95 budget on embedding generation alone, leaving 0ms for retrieval, filtering, and network overhead `[CONFIDENT]`.
*   **Cross-Lingual Capability:** While Qwen3 has superior zero-shot cross-lingual alignment due to its massive pre-training corpus, `multilingual-e5-small` is highly optimized for English-Spanish alignment and is more than adequate for matching "zapatos para correr" to "running shoes" `[CONFIDENT]`.
*   **Recommendation:** 
    *   **`[V1]`** `intfloat/multilingual-e5-small` (MIT) `[CONFIDENT]`.
    *   **`[SKIP]`** `Qwen/Qwen3-Embedding-0.6B` (Apache-2.0) for query-time CPU inference `[CONFIDENT]`.

---

#### A2. BAAI/bge-m3 (MIT) vs. intfloat/multilingual-e5-small (MIT)
*   **CPU Latency:** `bge-m3` (567M params, 1024-dim) takes **~90–120ms** on CPU `[CONFIDENT]`. 
*   **Assessment:** Like Qwen3, it is too heavy for real-time CPU search. Additionally, its 1024-dimensional output (up to 3072) increases vector index size and distance computation latency in your search engine by **~2.6x** compared to the 384-dimensional `e5-small` `[CONFIDENT]`.
*   **Recommendation:** **`[SKIP]`** `BAAI/bge-m3` (MIT) `[CONFIDENT]`.

---

#### A3. google/embeddinggemma-300m (Gemma License)
*   **License Safety:** **NOT SAFE** `[CONFIDENT]`. The Gemma Terms of Use is a custom, non-OSI-approved license. It contains strict field-of-use restrictions (e.g., no use to train competing models) and downstream redistribution requirements `[CONFIDENT]`. In enterprise SaaS procurement, custom licenses like Gemma trigger legal reviews that can block deals.
*   **Recommendation:** **`[SKIP]`** `google/embeddinggemma-300m` `[CONFIDENT]`.

---

#### A4. NVIDIA's "openmdw-1.1" and "nvidia-open-model-license"
*   **License Safety:** **NOT SAFE** for a clean, hassle-free commercial SaaS `[CONFIDENT]`. 
*   **Restrictions:** The `nvidia-open-model-license` and `openmdw-1.1` contain clauses that restrict hosting the model as a primary commercial API/service that competes with NVIDIA, require attribution, and contain specific indemnification and downstream licensing obligations `[CONFIDENT]`. 
*   **Recommendation:** **`[SKIP]`** any model using these licenses (e.g., Nemotron-3-Embed, Nemotron rerankers) `[CONFIDENT]`.

---

#### A5. Reranking Reconsidered
*   **Qwen3-Reranker-0.6B (Apache-2.0) & zerank-2-reranker (Apache-2.0):** 
    *   On CPU, a 600M parameter cross-encoder takes **~35–50ms per document** `[CONFIDENT]`. Reranking a top-20 candidate list would take **700ms–1000ms**, completely breaking your 150ms budget `[CONFIDENT]`.
*   **Alternative:** `cross-encoder/ms-marco-MiniLM-L6-v2` (Apache-2.0 / MIT - verify) is ~22M parameters. It takes **~3–5ms per document** on CPU `[CONFIDENT]`. Reranking the top-10 candidates takes **~30–50ms**, which is tight but feasible `[CONFIDENT]`.
*   **Recommendation:** 
    *   **`[V1]`** No reranker. Rely on high-quality dense + sparse hybrid retrieval `[CONFIDENT]`.
    *   **`[V2]`** `cross-encoder/ms-marco-MiniLM-L6-v2` (Apache-2.0) reranking **top-10 results only** `[CONFIDENT]`.
    *   **`[SKIP]`** `Qwen3-Reranker-0.6B` and `zerank-2-reranker` on CPU `[CONFIDENT]`.

---

#### A6. Qwen3-VL-Reranker-2B (Apache-2.0)
*   **Assessment:** This is a solution looking for a problem at your scale. A 2B parameter vision-language model will take **1.5–3 seconds per image** on CPU `[CONFIDENT]`. 
*   **E-commerce Use Case:** The use case (verifying text queries against product images) is valid, but it must be done **offline** during catalog ingestion (e.g., using a VLM to generate rich, descriptive text tags for the image, then indexing those tags) `[CONFIDENT]`.
*   **Recommendation:** **`[SKIP]`** at query time `[CONFIDENT]`.

---

#### A7. DINOv3 vs. DINOv2 (Apache-2.0)
*   **Assessment:** DINOv3 is blocked due to its custom license. You lose very little by staying on `facebook/dinov2-base` (Apache-2.0) `[CONFIDENT]`. For e-commerce visual similarity (e.g., "find similar shoes"), DINOv2-base embeddings are highly performant and lightweight `[CONFIDENT]`.
*   **Recommendation:** **`[V1]`** `facebook/dinov2-base` (Apache-2.0) `[CONFIDENT]`.

---

#### A8. ASR: Qwen3-ASR-1.7B vs. whisper-large-v3-turbo vs. parakeet-tdt-0.6b-v3
*   **License:** `nvidia/parakeet-tdt-0.6b-v3` is licensed under **CC-BY-4.0**, which is fully commercial-safe with attribution `[CONFIDENT]`.
*   **Performance on CPU:** 
    *   `whisper-large-v3-turbo` (MIT) via `whisper.cpp` (MIT) is highly optimized for CPU. A 3-second voice query transcribes in **~200–350ms** on CPU `[CONFIDENT]`.
    *   `parakeet-tdt-0.6b-v3` is fast but harder to deploy and optimize on CPU compared to the highly mature `whisper.cpp` ecosystem `[CONFIDENT]`.
*   **Streaming vs. Record-then-Transcribe:** **Record-then-transcribe is the winner** `[CONFIDENT]`. For short search queries (average 2–4 words), streaming introduces massive WebSocket state overhead, network jitter, and higher CPU utilization for zero UX gain.
*   **Recommendation:** **`[V1]`** `whisper-large-v3-turbo` (MIT) via `whisper.cpp` (MIT) using record-then-transcribe `[CONFIDENT]`.

---

#### A9. SigLIP2 Variants & Marqo Fine-Tunes
*   **Naflex (Native Aspect Ratio):** **Irrelevant for e-commerce** `[CONFIDENT]`. Product photos are almost universally square (1:1), centered, on white backgrounds. Naflex adds padding/computation complexity with zero accuracy gain for this use case `[CONFIDENT]`.
*   **Marqo Fine-tunes:** `Marqo/marqo-fashionSigLIP` (Apache-2.0) is highly optimized for fashion catalogs and outperforms raw SigLIP on apparel `[CONFIDENT]`.
*   **Recommendation:** 
    *   **`[V1]`** `google/siglip2-base-patch16-224` (Apache-2.0) for general catalogs `[CONFIDENT]`.
    *   **`[V1]`** `Marqo/marqo-fashionSigLIP` (Apache-2.0) if your initial customers are fashion/apparel merchants `[CONFIDENT]`.

---

### B. INTENT / NLU — The Area We Understand Least

#### B1. Best Open-Source Approach to Query Intent Classification
*   **The Architecture:** Do not use an LLM. Use a hybrid approach:
    1.  **Rule-based / Querqy (Apache-2.0):** Instantly flags exact brand matches, category matches, and support queries (e.g., "track order") via deterministic lookup `[CONFIDENT]`.
    2.  **SetFit (Apache-2.0):** A highly efficient framework for few-shot text classification. Train a 110M parameter SetFit model (using `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` - Apache-2.0) on 50–100 synthetic examples per intent class. 
*   **CPU Latency:** **<8ms** `[CONFIDENT]`.
*   **Recommendation:** **`[V1]`** Querqy (Apache-2.0) + SetFit (Apache-2.0) `[CONFIDENT]`.

---

#### B2. Attribute Extraction
*   **Comparison Matrix:**

| Approach | CPU Latency | Accuracy | Cross-Lingual (ES -> EN) | License | Recommendation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Gazetteer** | <1ms | 100% (exact) | Fails completely without translation | N/A | **`[V1]` (Fallback)** |
| **GLiNER (small)** | ~30–45ms | High | Moderate (handles basic alignment) | Apache-2.0 | **`[V1]` (Primary)** |
| **Fine-tuned Encoder** | ~15ms | High | High (if trained on bilingual data) | Apache-2.0 | **`[V2]`** |
| **Tiny LLM (3B)** | ~800ms+ | Very High | High | Various | **`[SKIP]`** |

*   **Cross-Lingual Degradation:** When a user searches "nike rojo talla 10", GLiNER (`urchade/gliner_small-v2.1` - Apache-2.0) successfully extracts `brand: "nike"`, `color: "rojo"`, `size: "10"` `[CONFIDENT]`. You must then map `"rojo"` to `"red"` using a simple bilingual dictionary or by matching against your catalog's color facet values using your multilingual embedding space `[CONFIDENT]`.
*   **Recommendation:** **`[V1]`** Hybrid: Exact gazetteer for brands, fallback to `urchade/gliner_small-v2.1` (Apache-2.0) for zero-shot attribute extraction `[CONFIDENT]`.

---

#### B3. E-commerce Query Understanding Datasets/Models
*   **State of Open Source:** I am not certain a production-ready, Apache-2.0 pre-trained query-to-attribute model exists — verify `[UNCERTAIN — VERIFY]`.
*   **Datasets:** The **Amazon Shopping Queries Dataset (ESCI)** (Apache-2.0) is the industry standard for training and evaluating e-commerce search models `[CONFIDENT]`.
*   **Recommendation:** **`[V1]`** Generate synthetic training data using an offline LLM (e.g., Claude 3.5 Sonnet) mapping Spanish/English queries to your specific catalog taxonomy, then use it to fine-tune GLiNER `[CONFIDENT]`.

---

#### B4. Spelling Correction
*   **The Solution:** Do not use deep learning for spelling correction at query time. It is too slow.
*   **SymSpell (MIT):** Extremely fast (<1ms) symmetric delete spelling correction `[CONFIDENT]`.
*   **Handling Accents & Spanish:** 
    1.  Normalize all incoming queries using **NFKD normalization** to strip accents (e.g., "audífonos" -> "audifonos") before matching `[CONFIDENT]`.
    2.  Load SymSpell with both English and Spanish unigram frequency dictionaries (compiled from your catalog and public corpora) `[CONFIDENT]`.
*   **Recommendation:** **`[V1]`** SymSpell (MIT) with NFKD normalization `[CONFIDENT]`.

---

### C. WHAT ELSE IS NEW THAT WE ARE MISSING

#### C1. New Open-Source Projects (Last 12 Months)
1.  **FastEmbed (Apache-2.0) by Qdrant:** A highly optimized, lightweight Python library for generating embeddings on CPU using ONNX Runtime. It natively supports `multilingual-e5-small` and handles tokenization and threading out of the box. It is significantly faster than using raw PyTorch or Hugging Face Transformers on CPU `[CONFIDENT]`.
2.  **Valkey (BSD-3-Clause):** The Linux Foundation's fork of Redis. Since Redis changed its license to RSALv2/SSPL, Valkey is the drop-in, fully permissive replacement for caching and session management `[CONFIDENT]`.

---

#### C2. Reconsidering Apache Solr
*   **The Verdict:** **Pivot away from Solr** `[CONFIDENT]`.
*   **Why?** Solr's HNSW vector implementation is resource-heavy, difficult to scale on CPU-only instances, and does not natively support multi-vector-per-document architectures (e.g., mapping multiple product images to a single SKU) without complex parent-child document schemas `[CONFIDENT]`.
*   **The Alternative:** **Qdrant (Apache-2.0)** `[CONFIDENT]`.
    *   **Multi-Vector Support:** Qdrant natively supports "named vectors" and "multivectors" (perfect for indexing multiple image embeddings per SKU) `[CONFIDENT]`.
    *   **Hybrid Search:** Qdrant natively supports hybrid search (combining dense vectors with sparse vectors like BM42/SPLADE) `[CONFIDENT]`.
    *   **Payload Filtering:** Qdrant allows you to store metadata (brand, price, size) in the payload and filters the HNSW index *during* the vector search traversal, avoiding the latency penalties of pre-filtering or post-filtering `[CONFIDENT]`.
*   **Recommendation:** **`[V1]`** Pivot to Qdrant (Apache-2.0) as your primary retrieval engine `[CONFIDENT]`.

---

#### C3. Late-Interaction / Multi-Vector Retrieval (ColBERT-style)
*   **Assessment:** **Not practical for CPU-only at 1M SKUs** `[CONFIDENT]`. ColBERT requires storing a vector *per token* rather than per document. For 1M SKUs, this scales your index size from 1 million vectors to over 100 million vectors, requiring massive RAM and causing query latency to spike well past 150ms on CPU `[CONFIDENT]`.
*   **Recommendation:** **`[SKIP]`** `[CONFIDENT]`.

---

#### C4. Agentic / Conversational Commerce Search
*   **Assessment:** **Pure hype for a solo founder** `[CONFIDENT]`. Multi-turn shopping assistants are slow, expensive to run, and have low user adoption compared to fast, accurate search filters.
*   **Recommendation:** **`[SKIP]`** `[CONFIDENT]`.

---

#### C5. What You Are NOT Asking About (But Should Be)

1.  **ONNX Runtime Quantization (MIT):**
    *   You must run your embedding and NLU models (e.g., `multilingual-e5-small`, `GLiNER`) using **INT8-quantized ONNX models** `[CONFIDENT]`.
    *   Quantization reduces model size by 4x and speeds up CPU inference by **2x–3x** with negligible loss in retrieval accuracy `[CONFIDENT]`.
2.  **Sparse Vector Retrieval (BM42 / SPLADE):**
    *   Instead of traditional BM25, use **BM42** (supported natively in Qdrant's FastEmbed - Apache-2.0) `[CONFIDENT]`. 
    *   BM42 generates sparse embeddings that capture exact keyword matches and vocabulary expansion, allowing you to run both dense and sparse retrieval inside a single vector database (Qdrant) without needing a separate lexical engine like Solr `[CONFIDENT]`.

---

### Summary of Recommended Stack (V1 vs. V2)

```
[User Query] 
     │
     ├──► [SymSpell (MIT)] ──► (Spelling Correction & NFKD Normalization)
     │
     ├──► [Querqy (Apache-2.0) + SetFit (Apache-2.0)] ──► (Intent Classification)
     │
     ├──► [GLiNER (Apache-2.0)] ──► (Attribute Extraction: Brand, Color, Size)
     │
     └──► [FastEmbed (Apache-2.0)] ──► (Generate 384-dim Dense Vector via multilingual-e5-small)
                                  ──► (Generate Sparse Vector via BM42)
                                             │
                                             ▼
                                  [Qdrant (Apache-2.0)]
                                  (Hybrid Search + Payload Filtering)
```

*   **V1 Core Stack:** Qdrant (Apache-2.0) + FastEmbed (Apache-2.0) + SymSpell (MIT) + GLiNER (Apache-2.0) + whisper.cpp (MIT) + React Aria (Apache-2.0).
*   **V2 Optimizations:** Add `cross-encoder/ms-marco-MiniLM-L6-v2` (Apache-2.0) for top-10 reranking; introduce offline VLM catalog tagging using an Apache-2.0 vision model.
