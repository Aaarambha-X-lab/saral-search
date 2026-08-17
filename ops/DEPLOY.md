# Deploying

## 🔴 The 2026-08-16 release cannot be deployed by pulling and restarting

This is not caution. It was measured.

The release changes `docValues` on existing fields, and **a field's docValues
setting cannot be changed in a live Solr collection**. Solr answers every
subsequent write with:

```
cannot change field "exclude_from_search_b" from doc values type=NONE
to inconsistent doc values type=SORTED
```

Deleting every document does not help. `optimize` with `expungeDeletes` does not
help. The type lives in the index's FieldInfos and survives both. Measured
2026-08-16: the only remedy was **deleting the collection and rebuilding it**.

`push-solr-config.sh` will report success, and correctly — the configset is
valid. The failure appears on the next write, not on the reload.

**So: a blue/green rebuild, not a restart.**

🔴 **And the configset goes up under a NEW name.** An earlier draft of this
runbook pushed it under the live name `catalog`, which reloads the live
collection and breaks its writes *before* the rebuild finishes. Reads keep
working, so the symptom is a feed failing while search looks fine. Pushing under
a dated name reloads nothing and the live collection is only replaced by the
alias swap.

---

## What changed that forces it

| Change | Fields |
|---|---|
| `stored=true` added | `title_es`, `brand_text`, `attr_t_*` |
| `docValues=true` added | `exclude_from_search_b` |
| `docValues=false` set explicitly | `display_min_s`, `content_hash` |
| `indexed=true` added | `rating_bayes_f` |
| New fields | `desc_en`, `currency`, `price_flt_f_*`, `variant_rank_i`, `parent_rep_score_f`, `attributes_projected_by` |

New Postgres tables: `attribute_registry`, `fast_lane_watermarks`,
`bundle_dependencies`.

---

## The sequence

Run it in this order. Steps 2 and 3 are the ones that cannot be swapped.

```bash
# 1 · Code and schema
cd /opt/saral-search
git pull origin master
uv sync

# 2 · Postgres FIRST. Three new tables; the API reports missing ones at
#     /health, and a query stage that reads an absent table records the
#     exception in diag and keeps going -- so the symptom is silence.
./ops/bin/init-db.sh

# 3 · Configset to ZooKeeper under a NEW NAME, validated.
#
#     🔴 NOT the live name. push-solr-config.sh reloads every collection using
#     the configset it uploads, and reloading the LIVE collection with a
#     docValues change makes every write return 400 -- its segments still hold
#     the old docValues type. Measured 2026-08-16.
#
#     Under a new name the reload loop finds no live collection, so nothing is
#     touched and writes keep flowing until the alias swap.
#
#     NEVER `zk upconfig` by hand: an invalid configset fails SILENTLY, Solr
#     keeps the last good schema, and RELOAD still answers status 0.
CONFIGSET="catalog_$(date +%Y%m%d)"
CSEARCH_CONFIGSET="$CONFIGSET" ./ops/bin/push-solr-config.sh desc_en

# 4 · Build a NEW collection WITH THAT CONFIGSET, verify, swap the alias.
#     The live collection keeps its old schema and its writes throughout.
curl -sf -X POST http://localhost:8097/admin/reindex \
  -H "Authorization: Bearer $CSEARCH_ADMIN_KEY" \
  -d "{\"tenant_id\":\"<tenant>\",\"alias\":\"catalog_live\",\"configset\":\"$CONFIGSET\"}"

# 5 · Verify BEFORE restarting anything user-facing
curl -sf http://localhost:8097/health | python3 -m json.tool
curl -sf http://localhost:8097/capabilities \
  -H "Authorization: Bearer $CSEARCH_SEARCH_KEY" | python3 -m json.tool

sudo systemctl restart saral-search-api
```

🔴 **`reindex()`, never `load_esci.py` and never a re-ingest.** Pushing
fragments back through `IngestService.ingest()` sends them through the monotonic
guard, which correctly drops everything Postgres already holds. Measured
2026-08-16: it printed `ingested 3,998 products, 1,000 dropped as stale`, exited
**0**, and left the index a thousand documents short with nothing in any log.

---

## Behaviour that changes for callers

Worth telling anyone integrating, because two of these are visible immediately.

| Change | Effect |
|---|---|
| 🔴 **`exclude_from_search` now excludes** | Products a merchandiser hid were being returned by search. They will now disappear. If a result count drops after this deploy, that is the fix working |
| **Ranking has a deterministic tie-break** | `score desc, id asc`. Equal-scoring products may reorder once, then stay stable across nodes |
| **`availability_s` is returned** | New field in every search response |
| **`filters` accepted** on `/search` | Guided navigation refinements can be sent back for the first time |
| New endpoints | `/suggest`, `/capabilities`, `/readiness`, `/price/{domain}`, `/relations`, `/mcp/tools` |

---

## ✅ VPS3 now has an alias, so blue/green actually runs

Until 2026-08-16 `catalog_v1` was a plain collection, and every blue/green
mechanism here -- `reindex()`, `swap_alias()`, `add-search-node.sh` -- assumes an
alias. None could run, and a deploy meant editing `.env` and restarting.

Now `CSEARCH_COLLECTION=catalog_live`, an alias. Proven on production the same
day rather than asserted: `reindex()` built `catalog_live_1786926091`, projected
4,998 of 4,998, verified the count, swapped the alias, and the API served the new
collection **with no restart**.

So a release that does NOT change field flags is three commands:

```bash
git pull origin master
./ops/bin/init-db.sh                       # only if tables were added
curl -sf -X POST http://localhost:8097/admin/reindex \
  -H "Authorization: Bearer $CSEARCH_ADMIN_KEY" \
  -d '{"tenant_id":"acme","alias":"catalog_live"}'
```

A field-flag change still needs the dated configset from step 3, passed to
reindex as `"configset"`, because the new collection must be built with the new
schema. What it no longer needs is a restart.

---

## Rolling back

Postgres is the source of truth and Solr is a disposable projection, so a
rollback is a rebuild rather than a restore:

1. `git checkout <previous tag>` and `uv sync`
2. `./ops/bin/push-solr-config.sh` with the OLD configset
3. Rebuild into a fresh collection and swap the alias back

⚠️ The new Postgres tables are additive and can be left in place. Dropping them
is not part of a rollback and would lose Lane B's watermarks.

---

## Adding capacity

See `ops/HA.md`. A node is **rebuilt from Postgres**, never replicated, and the
parity test asserts two nodes return the same results in the same **order** —
which caught a real defect where identical documents with identical scores
ranked differently because Lucene orders ties by insertion order.
