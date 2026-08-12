"""Fetch a product sample from Academy Sports. Run:

    uv run python tools/crawl_academy.py --target 5000 --out data/academy

POLITENESS IS THE DESIGN, not a setting:

  - Only /p/ product pages. robots.txt disallows /AYRProductJsonView and
    /ProductListingView; neither is touched.
  - Each response is STREAMED and the connection closed after ~900 KB. Measured:
    the JSON-LD ends at 7.4% of a 10 MB page, so this moves 91% less data than
    fetching the page -- 4.3 GB instead of 48 GB for 5,000 products.
  - Bounded concurrency plus a per-request delay.
  - RESUMABLE. Every page is written as it is parsed, and a re-run skips what is
    already on disk, so an interrupted crawl is never re-fetched from scratch.

WHY NOT BASS PRO: measured 2026-08-12, every path including robots.txt returns
HTTP 403 from a WAF, so their crawling terms cannot be read. Not circumvented.
"""

import argparse
import asyncio
import json
import pathlib
import random
import re
import sys
import time

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from tools.sources.academy import parse  # noqa: E402

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
SITEMAPS = [f"https://www.academy.com/sitemap_product_{i}.xml.gz" for i in range(1, 6)]
# Measured: last ld+json block ends at byte 768,081 of a 9.9 MB page. 900 KB
# leaves headroom for longer variant lists without pulling the whole document.
READ_CAP = 900_000


def _slug_category(url: str) -> str:
    """Coarse bucket from the URL slug, used ONLY to spread the sample.

    The real category comes from the page's BreadcrumbList. This is a sampling
    heuristic, not data -- it never reaches a fragment.
    """
    slug = url.rsplit("/p/", 1)[-1]
    for token in (
        "fishing", "hunting", "camping", "kayak", "boot", "shoe", "shirt", "jacket",
        "tent", "cooler", "grill", "rod", "reel", "bike", "kayaks", "golf", "gun",
        "ammo", "knife", "backpack", "bottle", "sock", "hat", "short", "pant",
        "football", "basketball", "baseball", "soccer", "yoga", "dumbbell", "treadmill",
    ):
        if token in slug:
            return token
    return "other"


async def _sitemap_urls(client: httpx.AsyncClient) -> list[str]:
    urls: list[str] = []
    for sm in SITEMAPS:
        try:
            r = await client.get(sm, headers={"User-Agent": UA}, timeout=90)
            r.raise_for_status()
        except Exception as exc:  # pragma: no cover - network
            print(f"  sitemap {sm} failed: {exc}")
            continue
        found = re.findall(r"<loc>(https://www\.academy\.com/p/[^<]+)</loc>", r.text)
        urls += found
        print(f"  {sm.rsplit('/', 1)[-1]}: {len(found):,} product URLs")
    return urls


def _spread(urls: list[str], target: int) -> list[str]:
    """Round-robin across coarse categories.

    Taking the first N of a sitemap would return one department, and a judged
    set built on it would measure nothing but that department.
    """
    buckets: dict[str, list[str]] = {}
    for u in urls:
        buckets.setdefault(_slug_category(u), []).append(u)
    for b in buckets.values():
        random.shuffle(b)
    print(f"  {len(buckets)} coarse buckets: "
          + ", ".join(f"{k}={len(v)}" for k, v in sorted(buckets.items()))[:300])

    out: list[str] = []
    names = sorted(buckets)
    i = 0
    while len(out) < target and any(buckets.values()):
        b = buckets[names[i % len(names)]]
        if b:
            out.append(b.pop())
        i += 1
    return out


async def _fetch_one(client: httpx.AsyncClient, url: str, out_dir: pathlib.Path,
                     sem: asyncio.Semaphore, delay: float) -> int:
    name = url.rsplit("/p/", 1)[-1][:120].replace("/", "_")
    path = out_dir / f"{name}.json"
    if path.exists():
        return -1  # already have it; resumability is why this is cheap to re-run

    async with sem:
        await asyncio.sleep(delay)
        try:
            chunks, got = [], 0
            async with client.stream(
                "GET", url, headers={"User-Agent": UA}, timeout=60
            ) as r:
                if r.status_code != 200:
                    return 0
                async for chunk in r.aiter_bytes(65536):
                    chunks.append(chunk)
                    got += len(chunk)
                    if got >= READ_CAP:
                        break  # stop reading and close -- the point of the whole design
            html = b"".join(chunks).decode("utf-8", "replace")
        except Exception:
            return 0

    records = parse(html, url)
    if not records:
        return 0
    path.write_text(
        json.dumps(
            [{"resolution_key": r.resolution_key, "fragments": r.fragments} for r in records]
        )
    )
    return len(records)


async def main_async(target: int, out: str, concurrency: int, delay: float) -> int:
    out_dir = pathlib.Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)

    async with httpx.AsyncClient(follow_redirects=True) as client:
        print("Reading sitemaps...")
        urls = await _sitemap_urls(client)
        if not urls:
            print("no product URLs found")
            return 1
        print(f"  total: {len(urls):,}\n")

        # Pages are ProductGroups; each yields several variants. Ask for fewer
        # pages than the product target and check progress as we go.
        pages = _spread(urls, max(target // 3, 400))
        print(f"\nFetching {len(pages):,} pages "
              f"(concurrency={concurrency}, delay={delay}s, cap={READ_CAP // 1024} KB)\n")

        sem = asyncio.Semaphore(concurrency)
        t0 = time.perf_counter()
        products = skipped = failed = 0
        tasks = [_fetch_one(client, u, out_dir, sem, delay) for u in pages]
        for i, coro in enumerate(asyncio.as_completed(tasks), start=1):
            n = await coro
            if n < 0:
                skipped += 1
            elif n == 0:
                failed += 1
            else:
                products += n
            if i % 100 == 0 or products >= target:
                el = time.perf_counter() - t0
                print(f"  {i:,}/{len(pages):,} pages | {products:,} products | "
                      f"{skipped:,} cached | {failed:,} empty | {el:.0f}s")
            if products >= target:
                print(f"\nreached target of {target:,}")
                break

    on_disk = len(list(out_dir.glob("*.json")))
    print(f"\nDONE: {products:,} products this run, {on_disk:,} page files in {out_dir}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=5000)
    ap.add_argument("--out", default="data/academy")
    ap.add_argument("--concurrency", type=int, default=6)
    ap.add_argument("--delay", type=float, default=0.35)
    a = ap.parse_args()
    return asyncio.run(main_async(a.target, a.out, a.concurrency, a.delay))


if __name__ == "__main__":
    raise SystemExit(main())
