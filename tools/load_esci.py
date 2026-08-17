"""Load real Amazon product data + REAL human relevance judgements, through the
feed ingestion service. Run:

    uv run python tools/load_esci.py --products 5000

WHY THIS SOURCE. Two retailers were tried first and both refused: Bass Pro
returns HTTP 403 from a WAF on every path including robots.txt, and Academy
Sports permitted product pages in robots.txt but blocked us — robots.txt
included — after roughly 400 requests. Neither block was circumvented.

ESCI (the Amazon Shopping Queries Dataset) is published BY Amazon for research
under Apache-2.0. No scraping, no blocking, and it carries something no crawl
could give us: **judgements made by humans**, not authored by whoever wrote the
harness. Every relevance number in spec §3.7.1 was measured against judgements
we invented ourselves; these replace them.

    esci_label -> graded relevance
      Exact       3   what the shopper meant
      Substitute  2   would plausibly buy instead
      Complement  1   goes with it, is not it
      Irrelevant  0   explicitly judged wrong -- NOT merely unjudged

That last row is the real prize. The old harness could not tell "irrelevant"
from "nobody looked at it", so a system surfacing good-but-unjudged products was
punished. Here, 0 means a human said no.

The data goes in as FEED FRAGMENTS through IngestService, not straight into
Solr, so this exercises the same path a production feed takes.
"""

import argparse
import json
import os
import pathlib
import sys

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))

from csearch.api.config import Settings  # noqa: E402
from csearch.enrich.embedder import TextEmbedder  # noqa: E402
from csearch.enrich.orchestrator import EnrichmentOrchestrator  # noqa: E402
from csearch.feed.service import IngestService  # noqa: E402
from csearch.fragments.precedence import PrecedenceConfig  # noqa: E402
from csearch.fragments.store import FragmentStore  # noqa: E402
from csearch.index.solr import SolrAdapter  # noqa: E402
from csearch.model.enums import Domain  # noqa: E402

# Read the DEPLOYMENT's own settings rather than hardcoding a dev machine.
#
# 🔴 These were three literals pointing at localhost, so the only way to load a
# server was to hand-edit this file there. VPS3 was found on 2026-08-16 carrying
# exactly that edit: a tracked source file holding a plaintext database
# password, which one careless `git add -A` would have committed, and which
# blocked clean deploys because a modified tracked file is a merge conflict
# waiting to happen. It also still named `catalog_v1`, a collection two
# generations stale, which is why that box's corpus had no product attributes.
#
# Settings also carries the Solr CREDENTIALS, which the hand-edit did not, so
# the edited copy could only ever have 401'd against a hardened Solr.
_SETTINGS = Settings()

SHARD = os.environ.get("CSEARCH_ESCI_SHARD", "/tmp/esci0.parquet")
DSN = _SETTINGS.dsn
SOLR = _SETTINGS.solr_url
# NOT settings.collection: that is what the API SERVES. Loading writes and
# deletes, so it defaults to its own collection and must be named explicitly to
# go anywhere else.
COLLECTION = os.environ.get("CSEARCH_ESCI_COLLECTION", "catalog_esci_v1")
TENANT = "acme"


def _refuse_to_wipe_a_live_alias(adapter, collection: str) -> None:
    """This loader calls `delete_by_query(*:*)` before it writes.

    Against the collection an alias points at, that is an outage: clients keep
    reading through the alias and see an empty catalogue for the length of the
    load. Blue/green exists precisely so this is never necessary -- build a new
    collection, verify it, then swap.

    🔴 TWO names have to be refused, and the first version of this guard only
    refused one. Solr resolves an alias transparently on write as well as read,
    so `--collection catalog_live` -- the ALIAS name -- empties whatever it
    points at, while a guard that only inspects alias TARGETS sees nothing
    wrong. The test covered the target and not the alias, so it passed; a review
    of the deployed command caught it before it ran. A guard needs a test per
    way in, not per idea the author had.
    """
    aliases = adapter.aliases()
    alias = target = None
    if collection in aliases:                       # given the ALIAS name
        alias, target = collection, aliases[collection]
    else:                                           # given a collection an alias points AT
        by_target = {t: a for a, t in aliases.items()}
        if collection in by_target:
            alias, target = by_target[collection], collection

    if alias:
        raise SystemExit(
            f"refusing to load into {collection!r}: alias {alias!r} resolves to "
            f"{target!r}, and Solr applies the alias on WRITE too -- so this "
            f"would empty the collection clients are reading.\n"
            f"Load into a new collection and swap:\n"
            f"  python tools/load_esci.py --collection {alias}_$(date +%s)\n"
            f"then swap_alias({alias!r}, <new>)."
        )

GRADE = {"Exact": 3, "Substitute": 2, "Complement": 1, "Irrelevant": 0}
PRECEDENCE = PrecedenceConfig(order={d: ["amazon"] for d in Domain})


def _clean(value) -> str:
    """`nan` is a float, and str(nan) == 'nan' would become a product title."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


def _catalog_payload(row) -> dict:
    brand = _clean(row.product_brand)
    color = _clean(row.product_color)
    attributes = []
    if color:
        # Colour is the variant axis in this corpus. Marked so it becomes a
        # refinement rather than free text.
        attributes.append({"key": "color", "value": color, "is_variant_axis": True})
    if brand:
        attributes.append({"key": "brand", "value": brand})

    return {
        "record_type": "simple",
        "product_id": row.product_id,
        "sku": row.product_id,
        "site_id": "US",
        "catalog_id": "master",
        "locale": "en-US",
        "title": {"en-US": _clean(row.product_title)[:300]},
        "short_desc": {"en-US": _clean(row.product_bullet_point)[:400]},
        "brand": brand or None,
        "attributes": attributes,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--products", type=int, default=5000)
    ap.add_argument("--queries", type=int, default=200)
    ap.add_argument("--batch", type=int, default=500)
    # Monotonic per (source, record, domain). Re-running with the SAME version
    # is correctly a no-op: the guard drops every record as stale. Bump it to
    # actually re-apply -- and watch dropped_stale, not accepted, to see why.
    ap.add_argument("--version", type=int, default=1)
    ap.add_argument("--collection", default=COLLECTION,
                    help="target collection. Refuses an alias target: build a "
                         "new collection and swap, never empty a live one.")
    args = ap.parse_args()
    print(f"target: {args.collection} on {SOLR}  (db: {DSN.rsplit('@', 1)[-1]})")

    if not pathlib.Path(SHARD).exists():
        print(f"missing {SHARD} -- download an ESCI shard first")
        return 1

    df = pd.read_parquet(SHARD)
    us = df[df.product_locale == "us"].copy()

    # Take WHOLE queries, never a random slice of rows. A judged set holding
    # some of a query's products and not others silently rewrites the ideal
    # ranking, and nDCG against it is measuring the sample, not the system.
    per_query = us.groupby("query_id").size()
    usable = per_query[per_query >= 4].index
    chosen: list[int] = []
    seen: set[str] = set()
    for qid in usable:
        rows = us[us.query_id == qid]
        if len(seen | set(rows.product_id)) > args.products:
            break
        chosen.append(qid)
        seen |= set(rows.product_id)
        if len(chosen) >= args.queries:
            break

    subset = us[us.query_id.isin(chosen)]
    products = subset.drop_duplicates("product_id")
    print(f"selected {len(chosen)} whole queries -> {len(products):,} products, "
          f"{len(subset):,} human judgements")

    # Credentials from the same settings the API uses. Without them this 401s
    # against any Solr that has been hardened, and the hand-edited copy on VPS3
    # had no way to pass them at all.
    adapter = SolrAdapter(SOLR, user=_SETTINGS.solr_user,
                          password=_SETTINGS.solr_password)
    collection = args.collection
    _refuse_to_wipe_a_live_alias(adapter, collection)
    try:
        adapter.build_projection(collection, "catalog")
        print(f"created collection {collection}")
    except Exception:
        print(f"collection {collection} already exists")
    adapter.delete_by_query(collection, "*:*")

    # The orchestrator, not the bare embedder. It hash-gates, so re-running this
    # loader costs ZERO model calls for unchanged products -- and until now it
    # had no caller anywhere outside the test suite.
    model_dir = pathlib.Path("models/multilingual-e5-small-onnx")
    enrichers = []
    if (model_dir / "model.onnx").exists():
        enrichers = [EnrichmentOrchestrator([TextEmbedder(model_dir)])]
        print("enrichment: e5-small ONNX, hash-gated")
    else:
        print("enrichment: SKIPPED (no model) -- semantic search will return nothing")

    svc = IngestService(
        store=FragmentStore(__import__("sqlalchemy").create_engine(DSN, future=True)),
        adapter=adapter,
        collection=collection,
        precedence=PRECEDENCE,
        enrichers=enrichers,
    )

    total_accepted = total_rejected = total_stale = 0
    rows = list(products.itertuples())
    for start in range(0, len(rows), args.batch):
        chunk = rows[start : start + args.batch]
        report = svc.ingest(
            tenant_id=TENANT,
            source_id="amazon",
            domain=Domain.CATALOG,
            batch_id=f"esci-{start}",
            records=[
                {
                    "resolution_key": f"ASIN:{r.product_id}",
                    "source_version": args.version,
                    "payload": _catalog_payload(r),
                }
                for r in chunk
            ],
        )
        total_accepted += report.accepted
        total_rejected += len(report.rejected)
        total_stale += report.dropped_stale
        # dropped_stale is printed, not inferred from a low accepted count.
        # Omitting it here would reproduce exactly the silence the feed spec
        # warns about -- and it did, on the first re-run of this loader.
        print(f"  {start + len(chunk):>6,}/{len(rows):,}  accepted={report.accepted} "
              f"stale={report.dropped_stale} rejected={len(report.rejected)} "
              f"projected={report.projected}")

    print(f"\ningested {total_accepted:,} products, {total_stale:,} dropped as stale, "
          f"{total_rejected} rejected")
    if total_stale and not total_accepted:
        print("  -> every record was already at this source_version. "
              "Re-run with a higher --version to re-apply.")
    print(f"orphans: {svc.orphan_count(TENANT)}")

    judged: dict[str, dict[str, int]] = {}
    for r in subset.itertuples():
        query = _clean(r.query)
        if not query:
            continue
        judged.setdefault(query, {})[f"{TENANT}!US!{r.product_id}"] = GRADE[r.esci_label]

    out = pathlib.Path("tools/judged_set_esci.json")
    out.write_text(json.dumps(judged, indent=1))
    graded = sum(len(v) for v in judged.values())
    zeros = sum(1 for v in judged.values() for g in v.values() if g == 0)
    print(f"wrote {out}: {len(judged)} queries, {graded:,} judgements "
          f"({zeros:,} explicit Irrelevant)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
