# The behavioural tier — design and sequencing

**Status:** design agreed, NOT started. Supersedes nothing; it answers
`2026-08-16-behavioural-decision.md`, which has been open since 2026-08-16.

**Input:** five Gemini consults, 2026-08-20, all `finishReason=STOP`, all saved:

| Consult | File | Size |
|---|---|---|
| 1 · whole picture | `docs/CONSULTS/2026-08-20_behavioural-whole-gemini.md` | 37,284 |
| 2 · revenue analytics | `docs/CONSULTS/2026-08-20_behavioural-analytics-gemini.md` | 32,552 |
| 3 · recommendations | `docs/CONSULTS/2026-08-20_behavioural-recs-gemini.md` | 38,402 |
| 4 · learning to rank | `docs/CONSULTS/2026-08-20_behavioural-ltr-gemini.md` | 39,470 |
| 5 · personalization | `docs/CONSULTS/2026-08-20_behavioural-personalization-gemini.md` | 28,121 |

> A consult is an OPINION. The previous one on this codebase got three of four
> claims wrong, and one of its proposed fixes would have emptied every catalogue.
> Every claim below was checked against the code, and §2 lists where we overrule
> the consultant.

---

## §1 · The decision

**Behavioural capture stays OFF until a design-partner contract is signed.**

Turning it on today would collect synthetic development traffic while
permanently incurring the DPIA, consent-surface and key-management obligations.
There is nothing to learn from our own test clicks.

What we build BEFORE that moment is the part that cannot be retrofitted: the
event schema. Everything else can wait for data; a field you did not log is a
year of data you do not have.

**Sequence:**

```
Phase 0  pre-partner    schema, crypto-shredding, redaction, replay guard
Phase 1  partner d1-30  revenue attribution — observability only, no ranking risk
Phase 2  partner d30-60 recommendations — structural now, behavioural on handover
Phase 3  partner d90+   learning to rank — debiased, or not at all
Phase 2b anytime        session-scoped personalization (see §2.3)
```

Analytics first is not arbitrary: it carries **zero ranking-regression risk**
and it proves the telemetry is trustworthy before a model consumes it. A
merchandiser who finds the revenue dashboard disagrees with their ERP will not
trust an automatic reranker afterwards.

---

## §2 · Where we overrule the consultant

### 2.1 🔴 The ledger key must be HMAC-peppered, not SHA-256

Consult 1 correctly identified that our design has an irreversible flaw. We
store `subject_id = HMAC(pepper, tenant ‖ raw)` directly on every event, so
**rotating the pepper orphans every existing row and breaks erasure for them** —
a subject whose identifier hashed under the old pepper can no longer be found.

Its fix — a `subject_key_ledger` mapping identifier → random `subject_uuid`, with
events carrying only the uuid — is right. Erasure then deletes one ledger row and
the history becomes permanently unlinkable, with no rewrite of multi-gigabyte
partitions.

But it proposed keying that ledger on `SHA-256(tenant_id ‖ raw_identifier)`.
**That is a bare hash**, and `events/model.py:57-61` already documents why we
rejected one:

> "A bare `sha256(user_id)` is trivially reversed for any small identifier
> space — email addresses, sequential user ids, phone numbers — by hashing
> candidates until one matches."

Emails and phone numbers are exactly what a storefront sends, and the ledger is
the ONE table that maps to a real human. The consultant fixed the orphan trap and
reintroduced the enumeration attack.

**Take both.** The mechanisms are orthogonal:

| Mechanism | Defeats |
|---|---|
| HMAC-with-pepper | offline enumeration of the lookup key |
| UUID indirection | the rotation-orphan trap |

```
subject_key_ledger:  HMAC(pepper, tenant ‖ raw_id)  ->  random subject_uuid
event_records:       subject_uuid only
```

Rotating the pepper now re-keys ONE table we can walk, and never touches an event
partition. Erasure deletes one row.

### 2.2 `query_log` best-effort is not the anti-pattern it was called

Consult 2 called it one, on the grounds that dropped queries leave clicks
pointing at non-existent `query_id`s. As built it is correct: `query_log` is
**telemetry**, and the design deliberately refuses to fail a shopper's search for
it.

The point survives in a narrower and more important form: **the impression record
LTR trains on must not inherit that durability policy.** A dropped impression
silently corrupts a training pair. Impressions and telemetry are different things
and must not share a table or a policy. That distinction is ours.

### 2.3 Personalization — consult 1 over-reached, consult 5 was right

Consult 1 said abandon it indefinitely. Consult 5, asked to stress-test that,
disagreed in a specific and convincing way:

- **Persistent 1:1 profiling: abandon.** Agreed. Heaviest consent burden, the
  gift-purchase failure is real, filter-bubble risk, and stateful latency.
- **Session-scoped, client-supplied context: build.** The storefront passes what
  it already knows about *this* session (just filtered to size 11, viewed three
  running shoes) in the request. We store **nothing**.

That distinction matters enormously: with no server-side storage there is no
subject, no ledger row, no DSAR surface and no retention question. It is
processing, not profiling.

⚠️ **Not yet verified:** consult 5 claims this carries "zero DSAR liability".
That is a legal conclusion, not an engineering one, and it needs a lawyer before
it goes in a customer document. Two things we must enforce regardless:
`query_log` must never persist the session context, and it must never reach Solr.

---

## §3 · What must be captured at write time

This is the part that cannot be retrofitted, and the single most likely way this
whole effort is wasted.

**Verified in the code today (2026-08-20):**

```
events:  id, tenant_id, site_id, subject_id, event_type, at, query, doc_id, position
```

🔴 **There is no `query_id` anywhere in the codebase.** A click cannot be joined
to the impression that produced it. There is no session id, no rendered set, no
per-document features, no price. Position bias cannot be corrected from this, so
LTR cannot be trained from it at all.

Required at query time, on the impression:

| Field | Why it cannot be reconstructed later |
|---|---|
| `rendered_doc_ids[]` | a click at rank 3 says nothing without knowing what 1, 2, 4, 5 were. Re-running the search later hits a moved catalogue, moved prices and moved rules |
| `logged_features[]` per doc — bm25, vector score, rerank score, rule modifier | re-embedding history is **arithmetically out of reach**: the embedder measures **29.4 docs/s** on this box |
| `rules_applied[]` | without it, training attributes a merchandiser's manual pin to organic relevance and corrupts the model |
| `model_version` | otherwise a training set silently mixes two different rankers |
| `page_number`, `page_size` | examination probability depends on position ON THE PAGE |

---

## §4 · Volume thresholds — hypotheses, not measurements

Everything numeric below is the consultant's field experience. **None of it is
ours.** It is recorded as hypotheses to test, not as facts to design around.

| Feature | Claimed minimum | Claimed harmful below |
|---|---|---|
| Revenue attribution | 30 conversions/query | <5/query — variance makes sorting by CVR random |
| Co-occurrence recs | 30–50 co-purchases/pair | <10 — indistinguishable from co-browsing noise |
| LTR | 1,000 debiased clicks per head-query cluster | <100 — naive click reranking is **worse than the cross-encoder** |

🟢 **Two of them are no longer hypotheses.** Measured 2026-08-20 on VPS3 itself
— the real 4-core, no-GPU target, not a laptop — with `tools/measure_ltr_claims.py`
over 500,000 rows shaped like our impressions (10,000 queries x 50 documents,
7 features):

| Claim | Claimed | **Measured** | |
|---|---|---|---|
| LightGBM training, 100 rounds | < 20 s | **4.4 s** | 4.5x headroom |
| Peak RSS while training | < 500 MB | **184 MB** | |
| ONNX scoring, 50 docs, 15 trees | ~1.8 ms | **0.013 ms** p50 | ~138x faster |

So the latency argument holds with room to spare: replacing the 154ms
cross-encoder with a tabular model on head queries costs microseconds, not
milliseconds, and nightly training is minutes rather than hours.

⚠️ Synthetic feature distributions, not real traffic — the SHAPE is right
(unbounded skewed bm25, bounded cosine, tiny CTR/CVR) but the numbers are drawn,
not observed. What this establishes is that the compute envelope is not a
constraint; it says nothing about whether the model will be any good.

⚠️ `ru_maxrss` is KILOBYTES on Linux and BYTES on macOS. The first run reported
"0 MB" and nearly went into this table as a measurement.

### Position bias, which is why "count the clicks" fails

Position 1 gets 4–8× the clicks of position 5 **regardless of relevance**. Train
on raw counts and you get a feedback loop: the item lexical search happened to
put first accumulates clicks, the better item at rank 6 never gets impressions,
and the model locks the wrong item in place permanently. Inverse propensity
scoring is not an optimisation here — without it the model is worse than nothing.

---

## §5 · Architecture

Nothing leaves the customer's infrastructure. No managed services. 4 cores, no
GPU, one worker.

```
POST /events ──► bounded async queue ──► COPY into monthly partition
                                              │
                          nightly cron ───────┤
                            ├── IPS debiasing weights
                            ├── LightGBM (LambdaMART), <500MB RAM
                            └── export ONNX
                                              │
POST /search ──► Solr retrieval ──► LTR tabular scorer (ONNX, ~2ms)
                                 └► cross-encoder (154ms, torso/tail ONLY)
```

**Retention:** raw events 90 days in monthly range partitions, dropped with
`DROP TABLE` — O(1), no vacuum bloat. De-identified aggregate statistics
(`query_hash, doc_id, click_count, examine_count, order_count`) carry no
identifiers and are kept 365 days so LTR can learn across seasons.

**The latency prize:** for head queries with behavioural confidence, the tabular
LTR model REPLACES the cross-encoder rather than adding to it — 266ms → ~55ms.
The cross-encoder stays for torso, tail and cross-lingual, where behavioural
signal is absent and it is the only thing that works.

**Precedence, unchanged from today's design:** pinned documents are extracted
BEFORE scoring and never rescored. Then LTR sorts the remainder, then
merchandiser boost/bury multipliers apply, then slots are filled. A model must
never silently overrule a merchandiser.

---

## §6 · The evaluation, designed not to flatter itself

This project retracted "vector beats lexical by +0.206" because it was measured
against a judged set we wrote ourselves — an exam written around the candidate.
Click-trained models have the identical failure: **a model trained on clicks and
evaluated on clicks always declares victory**, while optimising for clickbait.

Every candidate model must pass three independent evaluations:

1. **Micro AND macro click nDCG@10.** Micro must improve ≥ +0.015; macro must not
   drop. Micro alone lets head queries carry a model that hurts everything else.
2. **The human-judged anchor.** Score the 5,482 ESCI judgements. A click-trained
   model will score below a human-overfitted one, but it **must not fall below
   0.532**, the lexical+vector RRF floor. Below that it is learning position bias,
   not relevance.
3. **Head / torso / tail stratification.** Tail queries have no CTR features. A
   tail drop >0.010 means the model is over-indexing on popularity.

**Do not ship if:** tail nDCG drops >0.010, category diversity for broad queries
collapses >30%, or ESCI falls below 0.532.

**The cheapest guard against the whole effort being wasted** —
`test_offline_ltr_replay.py`: read real recorded events from Postgres, train a
two-tree model, assert nDCG moves on a held-out split. If the logging schema is
missing a feature LTR needs, this fails in CI on the day the schema is wrong,
not six months later.

---

## §7 · Recommendations — the parts worth keeping

**Association measure: shrinkage-adjusted NPMI**, not raw lift, not Jaccard, not
raw PMI. Raw lift makes two items bought once together look astronomically
related. Jaccard suppresses valid popular-plus-niche accessory pairs.

**The batteries problem:** popular items (AA batteries, gift cards, shipping
insurance) co-occur with everything and would otherwise become "related to" every
camera and TV. Damp with `P(B)^0.75` — the same exponent word2vec uses for
negative sampling — then shrink by `N/(N+10)` so a single co-purchase scores 0.09
of its raw value and 100 co-purchases score 0.91.

**Slots are different products.** Similar/substitute, complementary/accessory,
variant siblings and "complete the set" need different logic. Merchandisers think
of them separately and a single "related products" list satisfies none of them.

**Provenance is a sales requirement.** The workbench must show WHICH source
produced each recommendation — structural or behavioural. Until behaviour
exists, the label must say "Related Products (Catalog Attributes & Text)" and
never "Customers Also Bought". Mislabelling this destroys merchandiser trust the
first time two coincidentally-similar items appear together.

---

## §8 · Analytics — the parts worth keeping

**Never call it "Revenue".** The workbench says **"Attributed Line-Item GMV"**,
because that is what it is: line-item base price × quantity. The merchandiser
will compare it to their ERP and it will disagree — legitimately — because of
tax, shipping, cart-level coupons, cancellations, returns and currency
consolidation.

So we ship a **reconciliation panel**, not just a number: total line-item GMV
ingested, attributed portion, unmatched storefront orders, discarded malformed
orders. An explainable difference is a credible product; an unexplainable one
loses the room on day one.

**PII redaction does not exist today.** Verified: no `redact`/`sanitize`/`scrub`
anywhere in `src/`. `query_log.query` stores whatever the shopper typed, which
includes the cases where they typed a card number or their own name. A redaction
pass must run in the write path, and its tests must use synthetic patterns —
never real PII in a fixture.

---

## §9 · What we will not build

| Trap | Why |
|---|---|
| Real-time multi-armed bandits | continuous online state on one worker; non-reproducible rankings make debugging impossible |
| Generative answers / RAG in search | 4–8s per query on this box; catalogue hallucination is a legal liability; shoppers want a product grid |
| Persistent 1:1 profiling | heaviest consent burden for the least reliable signal — see §2.3 |
| ML facet reordering | facets jumping between page loads destroys spatial memory; merchandisers universally hate it |

---

## §10 · Open, and honest

1. The volume thresholds in §4 are unverified. The two compute claims should be
   measured before Phase 3 is planned in detail.
2. The "zero DSAR liability" claim for session-scoped context (§2.3) needs a
   lawyer, not an architect.
3. Attribution windows and touch models are **arguable**, therefore configurable.
   Which defaults ship is not yet decided.
4. Whether `recommend_behavioural` is a separate capability from `recommend`, or
   the same capability with a different data source, is undecided. It changes
   what a customer buys.
5. None of this is scheduled. There is no design partner yet, and Phase 0 is the
   only part that can start without one.

---

## §11 · Phase 0 — DONE, 2026-08-20

Shipped in `12931fd`, `8039622`, `7763e99`, `ff0b80d`. **1418 tests pass** (from
1353). Everything that cannot be retrofitted is in place; capture stays OFF.

| | Proof |
|---|---|
| Subject ledger + crypto-shredding | 11 tests, incl. erasure after rotation for a shopper who never returned |
| PII redaction on write | 14 tests, incl. **0 false positives over 26,416 real queries** |
| Branch signals kept through fusion + rerank | 9 tests, ranking asserted UNCHANGED |
| Impression capture, gated on `signals` | 13 tests, both halves of the gate |
| Monthly partitions + retention | 7 tests, incl. a partition only PARTLY expired is KEPT |

Verified end to end against a running server: gate off → 0 impressions with a
`query_id` still issued; gate on → 1 row, query stored as `ceiling fan for
[EMAIL]`, in partition `query_impressions_2026_08`.

### Three things the implementation found that the design did not

1. 🔴 **Bulk pepper re-keying cannot exist.** The first draft of the ledger test
   asserted a `rekey_from()`. Re-keying means computing
   `HMAC(new_pepper, tenant ‖ raw_id)`, and the ledger deliberately does not
   store `raw_id`. The only moment the identifier is in hand is the next time
   that shopper appears — so rotation is LAZY, the previous pepper stays
   readable, and erasure tries both. §2.1 above was right about the mechanism
   and silent about its cost.

2. 🔴 **`fuse()` was discarding every feature LTR needs.** Not in any plan —
   found by reading the code. The lexical and vector scores were collapsed into
   one fused number and dropped, as was the cross-encoder's score. Had capture
   shipped first, the first months of impressions would have had empty feature
   columns and nobody would have known until a model underperformed.

3. 🔴 **Partitioning broke retry-idempotency, and the test caught it.** A UNIQUE
   index on a partitioned table must include the partition key, so uniqueness is
   `(tenant_id, query_id, at)`. With `at` defaulted at write time a retry gets a
   new timestamp, misses the conflict and inserts a second row — double-counting
   every position. `at` is now REQUIRED and means the time of the SEARCH.

### Still open after Phase 0

* `events` itself is not partitioned — only `query_impressions`. Its
  `purge_older_than` is DELETE-based and works; converting it is a follow-up.
* No consent surface, no DSAR endpoint changes, no aggregate rollup. Those are
  Phase 1 and need a design partner.
* The volume thresholds in §4 remain unverified hypotheses.

---

## §12 · After Phase 0 — `events` partitioned, claims measured (2026-08-20)

**`events` is now range-partitioned too.** It was left out of Phase 0 and
retained by DELETE, which is the slow instrument. The two behavioural tables
grow together and expire together, so having one O(1) and the other O(rows) was
a difference with nothing behind it. `ops/bin/partition-events.py` provisions and
expires both.

🔴 **Free only because capture has never run.** Partitioning a populated table
is a full rewrite under an ACCESS EXCLUSIVE lock. Partitioning an empty one is
one DDL statement. This window closes the day a design partner signs.

🔴 **`PostgresEventStore.record()` now COUNTS its drops.** It always swallowed
failures — correctly, since telemetry must not fail a shopper's interaction —
but once the table is partitioned the most likely failure is a MISSING
PARTITION, which loses every event for a month while search looks perfectly
healthy. The impression store already counted; leaving this one silent would
have meant the two halves of one data set failing differently.

⚠️ Trap #12 (the `db` fixture only creates tables whose schema module was
imported) fired for the THIRD time in this work. `query_impressions` existed
only because some test module happened to import it. Both new modules are now in
the fixture's import block.

**1423 tests pass.**
