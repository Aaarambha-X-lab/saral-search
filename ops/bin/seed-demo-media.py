#!/usr/bin/env python3
"""Give the demo catalogue prices and tile images. GENERATED, not real.

    CSEARCH_DSN=... ./ops/bin/seed-demo-media.py --tenant acme

🔴 **Everything this writes is INVENTED.** The ESCI corpus has neither prices
nor images -- verified against the parquet schema, which carries only
query/title/description/bullet_point/brand/color. So a demo that shows a price
is showing a number this script made up, and a demo that shows a picture is
showing a rectangle this script drew.

That is fine for a demo and NOT fine if anyone mistakes it for data. Three
things keep it honest:

  * the fragment `source_id` is a REAL configured source (`pim` by default),
    because the feed refuses an unconfigured one -- and it is right to: an
    unknown source ranks below every known one and would silently never win, so
    accepting it would mean accepting data that can never be seen. The demo
    values are still removable in one statement, by (source_id, domain), because
    nothing else on this box feeds price or media;
  * prices are plausible-by-category rather than random, because a $900 pocket
    notebook is worse than no price at all -- it makes the whole screen suspect;
  * images are flat colour blocks with the brand written on them, obviously
    drawn rather than photographed. Nobody will mistake one for product
    photography, which is the point: a demo that implies we have imagery we do
    not have is a promise someone else has to keep.

⚠️ Written through the FEED, not straight into Postgres or Solr. Demo data that
takes a shortcut around ingestion is demo data that proves ingestion works when
it does not.
"""

import argparse
import base64
import hashlib
import json
import os
import sys
import time
import urllib.request

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")
)

# Plausible price bands by what the title says the thing IS. Deterministic
# within the band, so a rerun does not reprice the catalogue and a screenshot
# taken last week still matches.
BANDS = (
    (("journal", "notebook", "diary", "planner", "book"), 6, 28),
    (("ceiling fan", "exhaust fan", "ventilation"), 79, 420),
    (("fan",), 25, 260),
    (("shoe", "sneaker", "sandal", "boot"), 32, 180),
    (("monitor", "laptop", "tablet", "headphone", "speaker"), 45, 900),
    (("towel", "sheet", "curtain", "rug", "pillow"), 12, 140),
    (("drain", "faucet", "valve", "socket", "bracket"), 9, 95),
    (("toy", "doll", "figure", "lego"), 8, 70),
)
DEFAULT_BAND = (11, 199)

# Enough hues to look like a catalogue rather than a colour swatch, all dark
# enough for the console's white-ish ink to sit on.
HUES = (
    "#2f4858", "#33658a", "#55828b", "#3d5a4c", "#6b5b45",
    "#7a4a3c", "#5c4b6e", "#40515e", "#4a5240", "#63464b",
)


def _digest(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest()[:12], 16)


def price_for(product_id: str, title: str) -> tuple[float, float | None]:
    """A deterministic, plausible list price, and sometimes a sale price."""
    low, high = DEFAULT_BAND
    lowered = title.lower()
    for words, lo, hi in BANDS:
        if any(w in lowered for w in words):
            low, high = lo, hi
            break

    h = _digest(product_id)
    span = high - low
    # .99 endings, because a demo full of round numbers looks like test data.
    listed = round(low + (h % (span * 100)) / 100.0, 2)
    listed = float(f"{int(listed)}.99")

    # Roughly a fifth of the catalogue on sale, so a "was/now" treatment has
    # something to render without the whole page screaming discount.
    sale = None
    if h % 5 == 0:
        sale = float(f"{int(listed * 0.78)}.99")
    return listed, sale


def tile_svg(title: str, brand: str) -> str:
    """A flat placeholder, drawn from the product's own name.

    A data URI rather than a file or a route: no storage to manage, no endpoint
    to secure, and nothing to fetch -- which also means it cannot become an
    outbound request on a customer's page, the thing docs/PRIVACY.md promises
    does not happen.
    """
    label = (brand or title or "?").strip()
    initials = "".join(w[0] for w in label.split()[:2]).upper()[:2] or "?"
    hue = HUES[_digest(label) % len(HUES)]
    caption = (title or "")[:26]

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="320">'
        f'<rect width="320" height="320" fill="{hue}"/>'
        f'<circle cx="160" cy="132" r="62" fill="rgba(255,255,255,.10)"/>'
        f'<text x="160" y="152" font-family="Georgia,serif" font-size="54" '
        f'fill="rgba(255,255,255,.82)" text-anchor="middle">{initials}</text>'
        f'<text x="160" y="248" font-family="monospace" font-size="12" '
        f'fill="rgba(255,255,255,.55)" text-anchor="middle">'
        f"{_escape(caption)}</text>"
        f'<text x="160" y="292" font-family="monospace" font-size="9" '
        f'fill="rgba(255,255,255,.30)" text-anchor="middle">PLACEHOLDER</text>'
        "</svg>"
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def _escape(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tenant", default="acme")
    ap.add_argument("--site", default="US")
    ap.add_argument("--api", default="http://127.0.0.1:8097")
    ap.add_argument("--key", default=os.environ.get("CSEARCH_ADMIN_KEY"))
    ap.add_argument("--dsn", default=os.environ.get("CSEARCH_DSN"))
    ap.add_argument("--limit", type=int, default=0, help="0 = every product")
    ap.add_argument("--batch", type=int, default=500)
    # Must be one the deployment's PrecedenceConfig knows -- pim, erp, wms,
    # amazon, academy. `pim` is where a real retailer's images and prices come
    # from, so the demo takes the same path a customer's would.
    ap.add_argument("--source", default="pim")
    args = ap.parse_args()
    if not args.key:
        ap.error("no admin key: pass --key or set CSEARCH_ADMIN_KEY")
    if not args.dsn:
        ap.error("no DSN: pass --dsn or set CSEARCH_DSN")

    import sqlalchemy as sa

    engine = sa.create_engine(args.dsn, future=True)
    with engine.connect() as conn:
        rows = conn.execute(
            sa.text(
                "SELECT resolution_key, payload FROM fragments "
                "WHERE tenant_id = :t AND domain = 'catalog' ORDER BY resolution_key"
            ),
            {"t": args.tenant},
        ).all()
    if args.limit:
        rows = rows[: args.limit]
    print(f"  {len(rows)} products")

    # A run stamp as the source_version. The feed's monotonic guard drops a
    # claim whose version is not greater than the stored one, so a fixed 1
    # would make every rerun a silent no-op -- it would print "accepted" and
    # change nothing, which is the worst possible combination.
    version = int(time.time())

    prices, media = [], []
    for key, payload in rows:
        title = next(iter((payload.get("title") or {}).values()), "")
        brand = payload.get("brand") or ""
        pid = payload.get("product_id") or key
        listed, sale = price_for(pid, title)

        base = {
            "product_id": pid,
            "sku": payload.get("sku") or pid,
            "site_id": args.site,
            "catalog_id": payload.get("catalog_id") or "master",
            "record_type": payload.get("record_type") or "simple",
            "locale": payload.get("locale") or "en-US",
        }
        prices.append({
            "resolution_key": key,
            "source_version": version,
            "payload": {**base, "prices": [{
                "price_group": "default", "currency": "USD",
                "list_price": listed, "sale_price": sale,
            }]},
        })
        media.append({
            "resolution_key": key,
            "source_version": version,
            # 🔴 role MUST be "hero". index/mapping.py picks the display image
            # with `next(i.url for i in doc.images if i.role == "hero")` -- any
            # other role is indexed and then silently never shown, which looks
            # exactly like the image never arrived.
            "payload": {**base, "images": [{
                "url": tile_svg(title, brand),
                "role": "hero",
                "alt_text": title[:120],
            }]},
        })

    for domain, claims in (("price", prices), ("media", media)):
        sent = 0
        for i in range(0, len(claims), args.batch):
            chunk = claims[i : i + args.batch]
            body = json.dumps({
                "source_id": args.source,
                "batch_id": f"demo-{domain}-{version}-{i // args.batch}",
                "records": chunk,
            }).encode()
            req = urllib.request.Request(
                f"{args.api}/feed/{domain}",
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {args.key}",
                },
            )
            with urllib.request.urlopen(req, timeout=600) as r:
                out = json.loads(r.read().decode())
            sent += out.get("accepted", len(chunk))
            print(f"    {domain}: {sent}/{len(claims)}", end="\r", flush=True)
        print(f"    {domain}: {sent} claims accepted        ")

    print(f"\n  Done. Everything above is INVENTED, fed as source_id={args.source!r}.")
    print("  Remove with:")
    print(f"    DELETE FROM fragments WHERE source_id = '{args.source}' "
          "AND domain IN ('price','media');")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
