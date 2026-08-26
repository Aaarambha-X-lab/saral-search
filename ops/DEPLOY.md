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
# 🔴 CSEARCH_SOLR_HOME must be set on VPS3: the script defaults to
# ~/opt/solr-10.0.0 and Solr lives at /opt/solr-10.0.0 there.
export CSEARCH_SOLR_HOME=/opt/solr-10.0.0
CONFIGSET="catalog_$(date +%Y%m%d_%H%M)"
CSEARCH_CONFIGSET="$CONFIGSET" ./ops/bin/push-solr-config.sh desc_en

# 4 · Build a NEW collection WITH THAT CONFIGSET, verify, swap the alias.
#     The live collection keeps its old schema and its writes throughout.
# NO tenant_id in the body -- it comes from the KEY, and ReindexRequest
# forbids extras, so sending it is a 422. This runbook said otherwise until
# 2026-08-26.
curl -sf -X POST http://localhost:8097/admin/reindex \
  -H "Authorization: Bearer $CSEARCH_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d "{\"alias\":\"catalog_live\",\"configset\":\"$CONFIGSET\"}"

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
  -H "Content-Type: application/json" \
  -d '{"alias":"catalog_live"}'
```

A field-flag change still needs the dated configset from step 3, passed to
reindex as `"configset"`, because the new collection must be built with the new
schema. What it no longer needs is a restart.

---

## 🔴 A copyField change needs a REINDEX, and its absence is SILENT

Done 2026-08-26 for `identifiers` (sku, product_id, mpn, gtin, upc -> one field
so identifier lookup is one query). A copyField populates at INDEX TIME, so
pushing the configset is only half the job: every document written before it
existed has the field in the schema and NOTHING in it, and the branch that reads
it then finds nothing **silently** -- an empty result is indistinguishable from
"no such identifier". `/health` stays green throughout.

The full sequence that was actually run, and worked:

```bash
export CSEARCH_SOLR_HOME=/opt/solr-10.0.0
CONFIGSET="catalog_$(date +%Y%m%d_%H%M)"
CSEARCH_CONFIGSET="$CONFIGSET" ./ops/bin/push-solr-config.sh identifiers

curl -sf -X POST http://127.0.0.1:8097/admin/reindex \
  -H "Authorization: Bearer $ADMIN_KEY" -H "Content-Type: application/json" \
  -d "{\"alias\":\"catalog_live\",\"configset\":\"$CONFIGSET\"}"
# -> 4,998 records, 4,998 projected, verified, swapped. 2m33s.

.venv/bin/python -c 'import django;django.setup();
  from django.core.management import call_command;
  call_command("collectstatic", interactive=False)'
sudo systemctl restart saral-search-api
```

**Verify with a real identifier, not with /health.** Before: `B000MOO21W` -> 0
hits. After: 1 hit with `diag.notes.matched_identifier = true`.

---

## 🔴 PARTITIONED TABLES — one deploy step, and one cron NOT yet installed

Since 2026-08-20 `events` and `query_impressions` are RANGE-partitioned by month.
A partitioned parent with **no child covering a row's timestamp REJECTS the
insert**, so partitions must exist ahead of the months being written.

`./ops/bin/init-db.sh` provisions three months ahead every time it runs, so a
normal deploy is covered. **What is NOT yet in place is the recurring job.**

🟢 **INSTALLED on VPS3, 2026-08-21.** `crontab -l` on `root@2.25.146.97`:

```cron
5 3 1 * * cd /opt/saral-search && set -a && . ./.env && set +a && \
  .venv/bin/python ops/bin/partition-events.py --months-ahead 3 \
  >> /var/log/anvi-partitions.log 2>&1
```

`--retain-days` is deliberately omitted: capture is off, so there is nothing to
expire, and a retention flag added before the policy is decided is a retention
policy nobody chose. **Add it when Phase 1 sets the retention period.**

Verified the way cron will actually run it, not the way an ssh shell does:

```bash
env -i HOME=/root PATH=/usr/bin:/bin /bin/sh -c '<the cron line verbatim>'   # exit 0
```

That distinction matters — cron uses `/bin/sh` with almost no environment, so a
command that works interactively can still fail at 03:05 on the 1st, and the
only symptom would be partitions quietly running out months later.

⚠️ The existing `*/2 * * * * /opt/aarambha-algo-us/auto-deploy.sh` entry was
backed up to `/root/crontab.backup-20260821` first and verified still present
afterwards. Never edit this crontab without checking that line survives.

⚠️ Partitions are ALSO provisioned by hand out to **2029-02**, so a silently
broken cron has years of runway rather than months. That is belt-and-braces, not
a reason to skip the job: nobody will notice the cron is dead until the runway
ends.

⚠️ Failure is written to `/var/log/anvi-partitions.log` and nothing reads it. If
this ever becomes load-bearing — i.e. once capture is ON — it needs an alert,
not a log line.

🔴 **Converting `events` to a partitioned table required DROPPING it.**
`metadata.create_all` will not convert an existing table, and Postgres cannot
partition one in place. That was safe only because the table was EMPTY --
verified immediately before the drop, twice. **The moment a tenant has
behavioural data this is no longer a drop; it is a full table rewrite under an
ACCESS EXCLUSIVE lock, and it needs a maintenance window.**

---

## 🔴 Since the capability framework, a deploy has a step that cannot be skipped

`effective = deployment ∩ tenant ∩ runtime ∩ privacy ∩ health`, and the TENANT
gate reads rows in `tenant_capability`. A tenant with **no rows gets the bare
core**: no rules, no synonyms, no CMS pages, no semantic, and 404 on the 13
routes those capabilities declare.

That is the framework working as designed, and it is also how you take
production's features away by pulling and restarting. Provision BEFORE the
restart — the old process does not read the table, so there is no window:

```bash
./ops/bin/init-db.sh                     # creates tenant_capability
for c in cms rules semantic rerank recommend migrate; do
  .venv/bin/python ops/bin/capability.py enable --tenant <tenant> --name $c --actor <you>
done
.venv/bin/python ops/bin/capability.py list --tenant <tenant>
sudo systemctl restart saral-search-api
```

`signals` and `personalize` are privacy-sensitive and will REFUSE without
`--acknowledge-dpia`. Do not add the flag to make the error go away: it records
who acknowledged, and it is asking whether a DPIA, a consent surface, a
retention period and a pepper-rotation policy exist. Rotating the pepper later
orphans existing rows and breaks erasure for them.

**Prove parity, don't assume it.** Capture `/search` for a few real queries
BEFORE the merge and compare the ordered `doc_id` list afterwards. Comparing
`total` alone misses a reordering; comparing whole responses flags `diag`
changes the deploy is supposed to introduce.

## 🔴 The box has no GitHub credentials — ship a bundle, don't add a PAT

`/root/.git-credentials` is empty (the stored token expired 2026-08-17), so
`git pull` fails with "could not read Username". Putting a fresh PAT on a
server is how the aarambhax-legal token leaked. Ship the commits instead:

```bash
git bundle create /tmp/x.bundle <remote-head>..master     # on the laptop
scp /tmp/x.bundle root@2.25.146.97:/root/
# on the box:
git fetch /root/x.bundle master:refs/remotes/origin/master --force
git merge --ff-only origin/master && rm /root/x.bundle
```

`git bundle verify` names the commit the box must already have, so a bundle
built from the wrong base fails loudly instead of half-applying.

**`collectstatic` is not optional for a UI change.** Django serves `_static/`;
editing `static/` alone changes nothing that is served. Verify by hashing what
the server RETURNS against the committed file, not by checking the file exists.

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
