# The open questions, answered — 2026-08-23

**Input:** four Gemini consults, all `finishReason=STOP`, all saved:

| Consult | File | Size |
|---|---|---|
| topology | `docs/CONSULTS/2026-08-23_pending-topology-gemini.md` | 35,928 |
| ingest | `docs/CONSULTS/2026-08-23_pending-ingest-gemini.md` | 31,068 |
| authoring | `docs/CONSULTS/2026-08-23_pending-authoring-gemini.md` | 35,626 |
| strategy | `docs/CONSULTS/2026-08-23_pending-strategy-gemini.md` | 22,489 |

> Every factual claim was checked against the code before it became a decision.
> §2 lists the ones that were **wrong about this codebase** — two of four
> concrete recommendations rested on a premise that is not true here.

---

## §1 · The decisions

### 1.1 🟢 Per-tenant collections — DEFER, and it is cheap to defer

This was the worry: the only architectural recommendation two independent
consults agreed on, appearing nowhere in our design. The answer is that a shared
collection is **correct for our stage**, and the switch is **3–4 engineering
days** now versus 2–3 weeks after cross-tenant analytics exist.

**Keep shared while:** total docs < 500,000 **and** tenants < 5.

**Switch when any of these becomes true:**

| Trigger | Why |
|---|---|
| a single tenant > 100,000 SKUs | its reindex disturbs everyone else's latency |
| more than 5 commercial tenants | `filterCache` bitsets are sized to collection `maxDoc`, so a small tenant pays for a large one |
| tenants need independent reindex schedules | one alias means reindex is all-or-nothing |

⚠️ And at the OTHER end: **200 small tenants would be worse as 200 collections**
than as one — each Solr core costs 5–15MB of heap idle, and a 2g heap will not
hold it. The endgame is hybrid: dedicated collections for large tenants, a
shared pool with composite routing for the long tail.

**The tenant `fq` stays either way**, as defence in depth. An alias
misconfiguration should not be a data leak.

### 1.2 🟢 400k and 1M both FIT on VPS3

Measured envelope, not a guess: 400k × 384-dim float32 = 614MB of vectors plus
~600MB of HNSW graph = **1.2GB off-heap mmap**, against ~8GB of page cache after
Postgres, the JVM heap and the python process. 1M lands at ~3.1GB. Still fits.

So scalar quantization being blocked on Solr 10.0.0 **does not block us**. The
fallback if it ever tightens is a Matryoshka-truncated 128-dim embedding
(~66% smaller, reportedly <0.012 nDCG loss) — untested here, recorded as a lead.

### 1.3 🟢 Full-catalogue replace needs a delete floor

The most dangerous operation in the product: a truncated export deletes the
catalogue and reports success. The design to build:

- **delete-ratio floor** (default 15%) — exceed it and the batch is
  `QUARANTINED`, requiring an explicit admin override call
- **minimum catalogue floor** — a batch under 100 documents errors out
- **never `deleteByQuery(*:*)` on the live collection** — build the side
  collection, verify, swap the alias

### 1.4 🟢 Build parity depth next, not more ML

The strategic answer, and it argues against our instinct: **an Endeca rule
importer with a visual diff inspector** beats any further semantic work. It
converts the Merchandising Director — the person who kills these projects — from
blocker to advocate, by proving their existing rules still run.

Paired with a 14-day empirical test that needs no customer: find retailers still
running Endeca (detectable from response headers), run 50 of their own tail
queries through both, and see which hook gets the meeting — "replace Endeca
without retraining merchandisers" or "cross-lingual semantic search". **If >75%
cite the first, freeze ML work.**

---

## §2 · Where the consult was wrong about this codebase

### 2.1 🔴 "Reduce the rerank window from 50 to 20" — we are already at 25

The advice was to cut a 50-document rerank window to 20, claiming 154ms → 45ms.
**Our default is 25** (`api/config.py:rerank_depth`, `CSEARCH_RERANK_DEPTH`).

The "50" came from our own context, which described the RECALL study that gated
reranking at pool depth 50 — a different thing from the runtime default. The
underlying point (cost is linear in depth) is right and already acted on.

### 2.2 🔴 "`filterCache` at 4096 costs 205MB of heap" — ours is 512

Correct arithmetic, wrong premise. `solrconfig.xml` sets `filterCache`,
`queryResultCache` and `documentCache` to **512** each. At 400k documents that
is ~25MB, not 205MB. The warning does not apply; the recommendation to keep it
small was already followed.

### 2.3 🟢 "ONNX threads are unbounded" — TRUE, and now fixed

Verified on VPS3: `SessionOptions.intra_op_num_threads` reads **0**, which means
ORT uses every physical core. Neither `enrich/embedder.py` nor
`enrich/reranker.py` passed any options. On a 4-core box **shared with the
algo-us, charteq-us and shrutam-us stacks**, a background reindex could hold all
four cores for hours.

---

## §3 · What was built today

`enrich/onnx.py` — one `build_session()` both models use, so the options cannot
diverge. `CSEARCH_ONNX_THREADS` reaches them from `Settings`.

⚠️ **The default is deliberately UNCHANGED (0 = let ORT decide).** The same
embedder serves `embed_query` on the request path, so a global cap trades query
latency for indexing politeness — and nothing has measured *that* trade. This
adds the valve; turning it is an operator decision with a number behind it.

**The number, measured on VPS3** (300 mixed-length docs per arm, raw ORT so the
result does not depend on which build the box is running):

| intra-op threads | throughput | vs default | 400k embed |
|---|---|---|---|
| default (all 4) | **97.7 docs/s** | — | 1.1 h |
| 3 | 70.8 docs/s | 72.5% | 1.6 h |
| 2 | 51.9 docs/s | 53.1% | 2.1 h |
| 1 | 26.6 docs/s | 27.2% | 4.2 h |

A test asserts a capped embedder produces the **same vectors** (max element
difference < 1e-5). Thread count is a scheduling decision, but reduction order
in a parallel dot product can move the last bits, and a vector that differed
between the indexing job and the query path would silently degrade every
semantic match.

### 🔴 CHASED, and the answer is worse than the question

The gap was chased the same day. **There is no gap. The 29.4 figure is simply
wrong**, and nothing in this repository ever measured it.

Measured on VPS3 with `tools/measure_embed_throughput.py`, using the real
`TextEmbedder` path including tokenisation, forward pass, pooling, L2 normalise
and the per-document `vec.tolist()`:

| | docs/s | 400k |
|---|---|---|
| `TextEmbedder` on real `document_text()` output | **158** | **0.7 h** |
| same model, longer synthetic prose | 97.7 | 1.1 h |
| ~~quoted everywhere~~ | ~~29.4~~ | ~~3.8 h~~ |

**~5x wrong.** The reason is that `document_text()` emits a SHORT templated
string — `passage: title: X | brand: Y | category: Z` — not prose. Tokenised
length is what costs, so measuring on long random text measures a document this
product never produces.

🔴 **How a guess became a fact.** 29.4 appears in specs, in source comments and
in FOUR Gemini consults. In the consults it is cited back at us as *"Claim
Status: KNOWN. Measured on target hardware VPS3"* — because it reached them
through our own context. Nobody lied; the number was simply never measured, and
asking four experts about it made it look established. **A number without a
recorded method is not a measurement, no matter how many documents repeat it.**

Three suspects were profiled before the real answer turned up, and all three are
real but small — recorded so nobody re-chases them:

| suspect | measured | at 400k |
|---|---|---|
| `vec.tolist()` per document | 27% of enrichment | real, small |
| `fragments_for_record` N+1 | **24x** slower than one batched read | ~1 min |
| Solr commit per batch | ~114 ms each | ~3 min |

The N+1 is the one worth fixing eventually: `_project` calls `assemble_one` per
key, and each opens a pooled connection for a single-row query. It is 24x slower
than it needs to be and costs a minute at 400k — cheap now, less cheap at 10M.

### The original note, kept because the reasoning was right even though the number was not

**Raw embedding runs at 97.7 docs/s. Our recorded figure is 29.4 docs/s.**

Both are on realistic mixed-length text, so the 3.3× gap is *not* the embedder —
it is the rest of the enrichment path. Several documents reason from 29.4 as
though embedding were the bottleneck ("re-embedding history is arithmetically
out of reach"). The conclusion still holds, but **the stated reason is wrong**,
and a 400k load may be considerably faster than 3.8 h once the real bottleneck
is found.

⚠️ Not yet chased. Recorded as the next thing to measure, not as a fixed fact:
the 29.4 run may have included Postgres writes, the full enrichment DAG, or a
different batch size. What is certain is that the two numbers measure different
things and only one of them is about the model.

---

## §4 · Still open after this

1. **The behavioural go/no-go** — unchanged, still Ajay's, still blocking four
   features.
2. **Q1 answered strategically but not empirically.** The 14-day protocol in
   §1.4 is the experiment; nobody has run it.
3. **The 29.4-vs-97.7 gap** (§3) — a lead, not a finding.
4. **Availability split** — the consult's experiment design is in the topology
   consult; the split is still un-measured either way.
5. **Per-contract pricing** — a tier matrix with hydration is proposed and not
   designed in detail.
6. **The four authoring questions** — the consult answers all four; none is
   implemented, and `content_id` still blocks the editor's final field list.
7. **R29–R32 config rollback** — the consult argues rollback is what stops a
   first customer being frightened of the tool. Not built.
