"""Academy Sports source adapter: schema.org JSON-LD -> feed fragments.

WHY THIS SOURCE. Bass Pro was tried first and returns HTTP 403 from a WAF on
every path including robots.txt, so their crawling terms cannot even be read;
working around that would mean circumventing an access control blind. Academy
publishes a readable robots.txt that permits product pages, a public sitemap,
and schema.org Product markup -- which is machine-readable data the site chose
to publish for exactly this kind of consumption.

WHAT IS RESPECTED:
  - robots.txt disallows /AYRProductJsonView and /ProductListingView. This
    adapter uses NEITHER; only /p/ product pages, which are allowed.
  - The fetcher streams and closes the connection after ~900 KB. Measured: the
    JSON-LD ends at 7.4% of a 10 MB page, so this transfers 91% less and is
    gentler on their origin than a naive crawl.

THE MAPPING IS THE POINT. One page yields fragments in FIVE domains, each with
its own version and its own owner. That is not decoration: it means a price
refresh later touches `price` alone and cannot overwrite a title, and it is why
re-running this crawler for prices costs zero embedding work.

    ProductGroup + hasVariant + variesBy   -> catalog     (variant axis)
    BreadcrumbList                          -> catalog     (category paths)
    offers.price / priceCurrency            -> price
    offers.availability                     -> inventory
    aggregateRating                         -> reviews
    image[]                                 -> media
"""

import json
import re
from dataclasses import dataclass
from typing import Any

SOURCE_ID = "academy"

_LD = re.compile(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', re.S)

_AVAILABILITY = {
    "https://schema.org/InStock": "in_stock",
    "https://schema.org/OutOfStock": "out_of_stock",
    "https://schema.org/BackOrder": "backorder",
    "https://schema.org/PreOrder": "preorder",
    "https://schema.org/Discontinued": "discontinued",
}


@dataclass
class SourceRecord:
    """One product's claims, split by domain, ready to POST to /feed/{domain}."""

    resolution_key: str
    fragments: dict[str, dict[str, Any]]  # domain -> payload


def _blocks(html: str) -> list[dict]:
    out: list[dict] = []
    for raw in _LD.findall(html):
        try:
            parsed = json.loads(raw.strip())
        except (ValueError, TypeError):
            # A single malformed block must not lose the others on the page.
            continue
        out.extend(parsed if isinstance(parsed, list) else [parsed])
    return out


def _typed(blocks: list[dict], wanted: str) -> dict | None:
    return next((b for b in blocks if b.get("@type") == wanted), None)


def _breadcrumb(blocks: list[dict]) -> list[str]:
    crumbs = _typed(blocks, "BreadcrumbList")
    if not crumbs:
        return []
    names = []
    for element in crumbs.get("itemListElement", []):
        item = element.get("item")
        name = item.get("name") if isinstance(item, dict) else element.get("name")
        if name:
            names.append(str(name))
    # Drop the site root and the product's own title: neither is a category, and
    # a leaf equal to the product name would make every product its own category.
    return names[1:-1]


def _variant_axes(group: dict) -> list[str]:
    """`variesBy` carries schema.org URLs; we want bare attribute names.

    This is what turns a colour into a refinement instead of free text, so an
    empty result here silently costs guided navigation an axis.
    """
    return [str(v).rsplit("/", 1)[-1] for v in group.get("variesBy", [])]


def _resolution_key(variant: dict, group_id: str, index: int) -> str:
    """Prefixed, always -- see the feed spec §2.

    GTIN when the source gives one. Otherwise a source-scoped key, which is
    honestly labelled as such: a bare id from two systems is the same string and
    nothing downstream can tell them apart.
    """
    gtin = variant.get("gtin13") or variant.get("gtin12") or variant.get("gtin8")
    if gtin:
        return f"GTIN:{gtin}"
    return f"SKU:{SOURCE_ID}:{group_id}-{index}"


def parse(html: str, url: str) -> list[SourceRecord]:
    """One page -> one SourceRecord per variant.

    Returns [] rather than raising when the page carries no ProductGroup. Some
    /p/ URLs are single products or have been retired, and a crawler that dies
    on the first oddity never finishes a catalogue.
    """
    blocks = _blocks(html)
    group = _typed(blocks, "ProductGroup")
    if not group:
        return []

    group_id = str(group.get("productGroupID") or "")
    brand = (group.get("brand") or {}).get("name")
    categories = _breadcrumb(blocks)
    axes = _variant_axes(group)
    rating = group.get("aggregateRating") or {}
    images = group.get("image") or []
    if isinstance(images, str):
        images = [images]

    records: list[SourceRecord] = []
    variants = group.get("hasVariant") or []
    for index, variant in enumerate(variants):
        offer = variant.get("offers") or {}
        if isinstance(offer, list):
            offer = offer[0] if offer else {}

        key = _resolution_key(variant, group_id, index)
        gtin = variant.get("gtin13") or variant.get("gtin12") or variant.get("gtin8")

        attributes = [
            {"key": axis, "value": str(variant[axis]), "is_variant_axis": True}
            for axis in axes
            if variant.get(axis)
        ]

        catalog = {
            # PARENT/VARIANT, not simple: the rollup is what lets ten colours of
            # one shirt collapse into one result instead of ten.
            "record_type": "variant",
            "product_id": group_id,
            "variant_id": f"{group_id}-{index}",
            "sku": f"{group_id}-{index}",
            "rollup_key": group_id,
            "site_id": "US",
            "catalog_id": "master",
            "locale": "en-US",
            "title": {"en-US": variant.get("name") or group.get("name") or ""},
            "short_desc": {"en-US": (variant.get("description") or "")[:400]},
            "brand": brand,
            "primary_category": categories[-1] if categories else None,
            "category_paths": [" > ".join(categories)] if categories else [],
            "attributes": attributes,
            "source_url": variant.get("url") or url,
        }
        if gtin:
            catalog["gtin"] = str(gtin)

        fragments: dict[str, dict[str, Any]] = {"catalog": catalog}

        price = offer.get("price")
        if price is not None:
            fragments["price"] = {
                "prices": [
                    {
                        "price_group": "default",
                        "currency": offer.get("priceCurrency") or "USD",
                        "list_price": float(price),
                    }
                ]
            }

        availability = _AVAILABILITY.get(offer.get("availability", ""))
        if availability:
            # No quantity is published, and inventing one would be worse than
            # having none: a fabricated count drives sorting and filtering.
            fragments["inventory"] = {"status": availability}

        if rating.get("ratingValue") is not None:
            fragments["reviews"] = {
                "rating_avg": float(rating["ratingValue"]),
                "rating_count": int(str(rating.get("reviewCount") or 0).replace(",", "")),
            }

        variant_image = variant.get("image")
        media = []
        if variant_image:
            media.append({"url": variant_image, "role": "hero"})
        media += [{"url": u, "role": "alternate"} for u in images[:4] if u != variant_image]
        if media:
            fragments["media"] = {"images": media}

        records.append(SourceRecord(resolution_key=key, fragments=fragments))

    return records
