# High availability

## The arrangement

**Not SolrCloud, and not replication.** Postgres is the source of truth and
search nodes hold no state, so scaling is horizontal: stateless API+Solr nodes
behind the customer's load balancer, each one **rebuilt from Postgres**. There
is no ZooKeeper ensemble to operate and no replica set to keep in sync.

```
                    customer's load balancer
                     /                     \
        ┌───────────────────┐     ┌───────────────────┐
        │  node A           │     │  node B           │
        │  API + Solr       │     │  API + Solr       │
        │  (holds no state) │     │  (holds no state) │
        └───────────────────┘     └───────────────────┘
                     \                     /
                      ────────┬────────────
                              │
                     ┌────────────────┐
                     │   Postgres     │  ← the source of truth
                     └────────────────┘
```

Two consequences worth stating, because they change how you operate this:

- **A corrupt index is fixed by rebuilding, never by repairing.** There is
  nothing in Solr that does not also exist in Postgres.
- **A node is disposable.** Losing one loses nothing. Adding one costs a
  rebuild, not a resync.

---

## Adding a node

```bash
./ops/bin/add-search-node.sh http://newnode:8983/solr newnode:9983 <tenant>
```

It pushes the configset through the **validated** path, creates the collection,
projects every document from Postgres, and then **refuses to report success
unless the new node holds the same document count as the reference node**.

🔴 **Do not route traffic on a green exit alone.** Run the parity test:

```bash
CSEARCH_SOLR_URL_B=http://newnode:8983/solr uv run pytest tests/ha -v
```

A matching document count is necessary and not sufficient — see below.

---

## Why the parity test asserts ORDER, not just the same set

**Measured 2026-08-16 across two live nodes.** Both held 4,998 documents, zero
deleted, three segments each, and identical scores. For `"bathroom fan"` they
agreed on ranks 1–3 and **swapped ranks 4 and 5**.

The cause: Lucene orders equal-scoring documents by **internal docid**, which
depends on the order they were indexed. Node A was built by the loader; node B
by a projection in sorted-key batches. Same documents, same scores, different
insertion order, different ranking.

Behind a load balancer that is a shopper seeing a product twice on page 2 and
never on page 3 — and it cannot reproduce on a single node, which is where
anyone would try to reproduce it.

**Fixed in the adapter:** every query now sorts by `score desc, id asc`. The
uniqueKey is stable across a rebuild, so ranking is reproducible on every node.
The tie-break is skipped when a kNN rerank is active, because Solr keeps the
rerank and silently discards the sort.

⚠️ **If you change the sort in `SolrAdapter`, run the parity test.** It is the
only test that can see this class of defect.

---

## Draining a node

1. Take it out of the load balancer.
2. Leave it running. Nothing needs to be flushed — it holds no state.
3. Rebuild or discard it as convenient.

There is no drain sequence to get wrong, which is the point of holding no state.

---

## When parity fails

| Symptom | Cause | Action |
|---|---|---|
| Document counts differ | The rebuild ran through `ingest()` rather than `reindex()` — the monotonic guard drops everything Postgres already holds | Rebuild the node. **Measured 2026-08-16:** `load_esci.py` reported `3,998 ingested, 1,000 dropped as stale` and **exit 0**, leaving the index a thousand documents short with nothing in any log |
| Counts match, order differs | A sort without a deterministic tie-break | Check `_TIE_BREAK` in `src/csearch/index/solr.py` |
| Counts match, semantic order differs | Vectors are rebuilt per node, not copied. A node without the e5 model ranks by lexical alone and still reports the same count | Confirm `models/multilingual-e5-small-onnx/model.onnx` is present on both |
| One node returns fewer facet values | Different configset | Re-push with `push-solr-config.sh`. 🔴 An invalid configset fails **silently**: Solr keeps the last good schema and `RELOAD` still answers `status: 0` |

---

## Two nodes locally, for testing this

```bash
B="$HOME/opt/solr-node-b"
mkdir -p "$B" && cp ~/opt/solr-10.0.0/server/solr/solr.xml "$B/"
~/opt/solr-10.0.0/bin/solr start -p 8984 --solr-home "$B"

./ops/bin/add-search-node.sh http://localhost:8984/solr localhost:9984 acme
CSEARCH_SOLR_URL_B=http://localhost:8984/solr uv run pytest tests/ha -v
```

The parity test **skips** when `CSEARCH_SOLR_URL_B` is unset, so a single-node
machine does not turn the suite red for an infrastructure gap. 🔴 A skipped test
proves nothing — stand the second node up before trusting HA.

---

## What is still not built

- **Automatic failover.** Routing between nodes is the customer's proxy. This
  document is the contract it has to satisfy; there is no load balancer here.
- **Automatic node replacement.** Adding a node is a command someone runs.
- **Cross-region.** Every node reads the same Postgres, so latency to it bounds
  where a node can usefully live.
