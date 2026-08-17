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
import glob
import json
import os
import pathlib
import re
import subprocess
import sys

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))

from csearch.api.config import Settings  # noqa: E402
from csearch.enrich.derive import bayesian_rating  # noqa: E402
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

# A GLOB: one shard gives ~75k products, six give ~648k. 400k needs several.
SHARD = os.environ.get("CSEARCH_ESCI_SHARD", "/tmp/esci*.parquet")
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
# `amazon` owns the catalogue claim; `esci-s` owns price, ratings and long copy.
# Two sources, different domains -- which is what precedence is FOR, and what a
# real deployment looks like: a PIM, an ERP and a reviews platform, none of them
# the same system.
PRECEDENCE = PrecedenceConfig(order={d: ["amazon", "esci-s"] for d in Domain})

# esci-s renders numbers as display strings, in three locales.
# The leading `-` is CAPTURED deliberately. Without it "-2 out of 5 stars"
# parses as 2.0 and passes a 0-5 range check, and "-5" parses as a 5.00 price --
# the sign is the one character that turns a rejected value into a plausible one.
_STARS = re.compile(r"(-?[\d.,]+)\s*(?:out of|von|sur|de)?\s*5?", re.I)
_COUNT = re.compile(r"(-?[\d.,]+)")
_PRICE = re.compile(r"([€£$¥₹]|USD|EUR|JPY)?\s*(-?[\d][\d.,]*)\s*([€£$¥₹])?")
_SYMBOL_CCY = {"$": "USD", "£": "GBP", "€": "EUR", "¥": "JPY", "₹": "INR"}
# The locale a product was scraped in, when no symbol survives the string.
_LOCALE_CCY = {"us": "USD", "es": "EUR", "jp": "JPY"}


def _num(text: str) -> float | None:
    """`1,234.56` and `1.234,56` are the same number written in two places.

    Decided by which separator comes LAST, not by locale: esci-s carries US, ES
    and JP rows in one file and the locale field describes the STORE, not the
    number format used in that particular string.
    """
    t = text.strip().replace(" ", "")
    if not t:
        return None
    sign = -1.0 if t.startswith("-") else 1.0
    t = t.lstrip("+-")
    if "," in t and "." in t:
        t = t.replace(",", "") if t.rfind(".") > t.rfind(",") else \
            t.replace(".", "").replace(",", ".")
    elif "," in t:
        # A lone comma is a decimal point only if it looks like one: `12,34`.
        # `1,234` is a thousands separator, and reading it as 1.234 would price
        # a product at a thousandth of its value.
        head, _, tail = t.rpartition(",")
        t = f"{head}.{tail}" if len(tail) == 2 and head else t.replace(",", "")
    return sign * float(t) if t.replace(".", "", 1).isdigit() else None


def parse_stars(text: str) -> float | None:
    """`"3.7 out of 5 stars"` -> 3.7. Refuses anything outside 0-5, because a
    parse that silently yields 37.0 poisons every rating sort downstream."""
    if not text:
        return None
    m = _STARS.search(text)
    v = _num(m.group(1)) if m else None
    return v if v is not None and 0.0 <= v <= 5.0 else None


def parse_rating_count(text: str) -> int:
    """`"1,234 ratings"` -> 1234."""
    if not text:
        return 0
    m = _COUNT.search(text)
    v = _num(m.group(1)) if m else None
    return int(v) if v else 0


def parse_price(text: str, locale: str) -> tuple[float, str] | None:
    """`"$12.34"` -> (12.34, "USD"). Falls back to the store's locale when the
    symbol did not survive scraping, since a price with no currency is not a
    price -- proven the hard way in `index/mapping.py`."""
    if not text:
        return None
    m = _PRICE.search(text)
    if not m:
        return None
    value = _num(m.group(2))
    if value is None or value <= 0:
        return None
    sym = m.group(1) or m.group(3)
    ccy = _SYMBOL_CCY.get(sym, sym if sym in ("USD", "EUR", "JPY") else None)
    return value, ccy or _LOCALE_CCY.get(locale, "USD")


def _clean(value) -> str:
    """`nan` is a float, and str(nan) == 'nan' would become a product title."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


def load_enrichment(path: str, wanted: set[str]) -> dict[str, dict]:
    """Stream the 3.4GB esci-s archive once, keeping only what we will index.

    Streamed rather than loaded: decompressed it is 11.5GB of JSON, and holding
    it would need more memory than the machine has. Filtering to `wanted` and to
    the six fields actually used brings 400,000 products to roughly 200MB.

    `zstd -dc` via a pipe rather than a Python zstd binding, so the tool has no
    dependency the project does not already need for anything else.
    """
    keep: dict[str, dict] = {}
    proc = subprocess.Popen(["zstd", "-dcq", path], stdout=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace")
    seen = 0
    for line in proc.stdout:
        seen += 1
        if not line.strip():
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue  # one malformed line must not abandon 1.66M others
        asin = d.get("asin")
        if asin not in wanted or asin in keep:
            continue
        keep[asin] = {
            "price": d.get("price") or "",
            "stars": d.get("stars") or "",
            "ratings": d.get("ratings") or "",
            "category": d.get("category") or [],
            "attrs": d.get("attrs") or {},
            "locale": d.get("locale") or "us",
        }
        if len(keep) == len(wanted):
            break  # every product found; no reason to read the rest
    proc.stdout.close()
    proc.terminate()
    print(f"  enrichment: matched {len(keep):,} of {len(wanted):,} products "
          f"after reading {seen:,} esci-s records")
    return keep


def _attributes_from(enriched: dict) -> list[dict]:
    """esci-s `attrs` -> facetable attributes.

    This is the point of the whole exercise: `Color` and `Material` appear on
    roughly a third of products, which is what finally gives the facet
    recommender something real to judge. Values are kept verbatim -- normalising
    them is Lane A's job and doing it here would hide how dirty real feed data
    is, which is exactly what a merchandiser needs to see.
    """
    out = []
    for key, value in enriched.get("attrs", {}).items():
        if not key or value in (None, "", [], {}):
            continue
        text = str(value).strip()
        # A "value" longer than this is a sentence of marketing copy, not a
        # refinement, and it would produce a facet with one value per product.
        if not text or len(text) > 60:
            continue
        out.append({
            "key": key.strip().lower().replace(" ", "_"),
            "value": text,
            "is_variant_axis": key.strip().lower() in ("color", "colour", "size"),
        })
    return out


def _taxonomy_from(enriched: dict) -> dict:
    """esci-s `category` is a breadcrumb, root first. The LAST element is the
    most specific and is what a product actually belongs to; the whole path is
    kept so guided navigation has a hierarchy to walk."""
    path = [str(c).strip() for c in enriched.get("category", []) if str(c).strip()]
    if not path:
        return {}
    return {"primary_category": path[-1], "category_paths": ["/".join(path)]}


def _catalog_payload(row, enriched: dict | None = None) -> dict:
    brand = _clean(row.product_brand)
    color = _clean(row.product_color)
    attributes = []
    if color:
        # Colour is the variant axis in this corpus. Marked so it becomes a
        # refinement rather than free text.
        attributes.append({"key": "color", "value": color, "is_variant_axis": True})
    if brand:
        attributes.append({"key": "brand", "value": brand})

    # Attributes and taxonomy are merged into the CATALOG claim rather than sent
    # as a second source, because precedence is winner-takes-DOMAIN: two sources
    # both claiming CATALOG means one of them is discarded entirely, not merged.
    # ESCI and esci-s describe the same Amazon catalogue, so composing one claim
    # from both files is honest. Price, ratings and copy are genuinely different
    # domains and DO arrive as a separate source.
    taxonomy = {}
    if enriched:
        have = {a["key"] for a in attributes}
        attributes += [a for a in _attributes_from(enriched) if a["key"] not in have]
        taxonomy = _taxonomy_from(enriched)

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
        **taxonomy,
    }


def _price_payload(enriched: dict) -> dict | None:
    got = parse_price(enriched.get("price", ""), enriched.get("locale", "us"))
    if not got:
        return None
    value, currency = got
    # list_price only. esci-s carries the price a shopper is quoted, with no
    # was/now split, and inventing a sale price would put a fake discount on a
    # third of the catalogue.
    return {"prices": [{"price_group": "default", "currency": currency,
                        "list_price": value}]}


def _reviews_payload(enriched: dict, catalogue_mean: float) -> dict | None:
    stars = parse_stars(enriched.get("stars", ""))
    if stars is None:
        return None
    count = parse_rating_count(enriched.get("ratings", ""))
    return {
        "rating_avg": stars,
        "rating_count": count,
        # Shrunk towards the catalogue mean, so one 5-star review does not
        # outrank four hundred 4.8-star ones. See enrich/derive.bayesian_rating.
        "rating_bayesian": bayesian_rating(stars, count, catalogue_mean),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--products", type=int, default=5000)
    # 0 = unlimited. 400k products needs thousands of whole queries, and a cap
    # of 200 would silently stop at ~5,000 products while reporting success.
    ap.add_argument("--queries", type=int, default=0)
    ap.add_argument("--batch", type=int, default=500)
    # Monotonic per (source, record, domain). Re-running with the SAME version
    # is correctly a no-op: the guard drops every record as stale. Bump it to
    # actually re-apply -- and watch dropped_stale, not accepted, to see why.
    ap.add_argument("--version", type=int, default=1)
    ap.add_argument("--enriched", action="store_true",
                    help="join esci-s: price, ratings, attributes, taxonomy")
    ap.add_argument("--esci-s", default=os.environ.get(
        "CSEARCH_ESCI_S", "/tmp/esci_s.json.zst"))
    ap.add_argument("--collection", default=COLLECTION,
                    help="target collection. Refuses an alias target: build a "
                         "new collection and swap, never empty a live one.")
    args = ap.parse_args()
    print(f"target: {args.collection} on {SOLR}  (db: {DSN.rsplit('@', 1)[-1]})")

    shards = sorted(glob.glob(SHARD)) if "*" in SHARD else [SHARD]
    shards = [s for s in shards if pathlib.Path(s).exists()]
    if not shards:
        print(f"missing {SHARD} -- run ./ops/bin/fetch-corpus.sh first")
        return 1

    df = pd.concat([pd.read_parquet(s) for s in shards], ignore_index=True)
    us = df[df.product_locale == "us"].copy()
    print(f"{len(shards)} shard(s): {len(df):,} rows, {len(us):,} in the US store")

    # Take WHOLE queries, never a random slice of rows. A judged set holding
    # some of a query's products and not others silently rewrites the ideal
    # ranking, and nDCG against it is measuring the sample, not the system.
    #
    # Iterating the groupby rather than filtering per query: the old form did
    # `us[us.query_id == qid]` inside the loop, a full scan each time. Fine for
    # the 191 queries this started with, quadratic for the thousands that 400k
    # products needs -- it does not fail, it just never finishes.
    chosen: list[int] = []
    seen: set[str] = set()
    for qid, pids in us.groupby("query_id")["product_id"]:
        pids = set(pids)
        if len(pids) < 4:
            continue  # too few candidates to rank; not a usable judged query
        if len(seen | pids) > args.products:
            break
        chosen.append(qid)
        seen |= pids
        if args.queries and len(chosen) >= args.queries:
            break

    subset = us[us.query_id.isin(set(chosen))]
    products = subset.drop_duplicates("product_id")
    print(f"selected {len(chosen):,} whole queries -> {len(products):,} products, "
          f"{len(subset):,} human judgements")

    enrichment: dict[str, dict] = {}
    catalogue_mean = 4.0
    if args.enriched:
        if not pathlib.Path(args.esci_s).exists():
            print(f"missing {args.esci_s} -- run ./ops/bin/fetch-corpus.sh --enriched")
            return 1
        enrichment = load_enrichment(args.esci_s, set(products.product_id))
        # The mean every rating is shrunk towards has to be THIS catalogue's,
        # measured, not a guess -- it is the value an unrated product takes.
        rated = [s for s in (parse_stars(e["stars"]) for e in enrichment.values())
                 if s is not None]
        if rated:
            catalogue_mean = sum(rated) / len(rated)
        priced = sum(1 for e in enrichment.values()
                     if parse_price(e["price"], e["locale"]))
        withattrs = sum(1 for e in enrichment.values() if e["attrs"])
        print(f"  price on {priced:,} ({100 * priced / max(1, len(products)):.0f}%) · "
              f"ratings on {len(rated):,} · attributes on {withattrs:,} · "
              f"catalogue mean {catalogue_mean:.2f}")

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
                    "payload": _catalog_payload(r, enrichment.get(r.product_id)),
                }
                for r in chunk
            ],
        )
        total_accepted += report.accepted
        total_rejected += len(report.rejected)
        total_stale += report.dropped_stale

        # Price and ratings arrive as a SECOND SOURCE on their own domains, so
        # this exercises real multi-domain assembly rather than one fat claim --
        # the path where the assembler was found silently reading 4 of 7 domains.
        #
        # Re-projection here is cheap: hashing.py deliberately excludes prices
        # and signals from the enrichment hash, so a second pass over the same
        # products costs ZERO embedding calls.
        for domain, build in (
            (Domain.PRICE, lambda e: _price_payload(e)),
            (Domain.REVIEWS, lambda e: _reviews_payload(e, catalogue_mean)),
        ):
            records = []
            for r in chunk:
                e = enrichment.get(r.product_id)
                payload = build(e) if e else None
                if payload:
                    records.append({
                        "resolution_key": f"ASIN:{r.product_id}",
                        "source_version": args.version,
                        "payload": payload,
                    })
            if records:
                extra = svc.ingest(
                    tenant_id=TENANT, source_id="esci-s", domain=domain,
                    batch_id=f"esci-s-{domain.value}-{start}", records=records,
                )
                total_rejected += len(extra.rejected)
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
