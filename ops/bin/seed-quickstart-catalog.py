#!/usr/bin/env python3
"""Zero-download instant showcase seed for Anvi Search (`make demo` / Docker).

Seeds a rich bilingual commerce catalog (18 products across Home Ventilation,
Ceiling Fans, Power Tools, Lighting, Kitchen Espresso, Smart Audio, and Running
Footwear) through the REAL multi-source `IngestService` pipeline (`pim`, `erp`,
`wms`), provisions tenant capabilities, and runs `seed-demo.py` (pages, rules,
synonyms, and the `demo` / `demo-anvi-2026` Wagtail Merchandiser Workbench user).
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from csearch.api.config import Settings  # noqa: E402
from csearch.api.deps import get_services, reset_services  # noqa: E402
from csearch.capability.resolve import PipelineKey  # noqa: E402
from csearch.capability.store import TenantCapabilityStore  # noqa: E402
from csearch.model.enums import Domain  # noqa: E402

TENANT = "acme"
SITE = "US"

QUICKSTART_PRODUCTS: tuple[dict, ...] = (
    {
        "id": "B07DK4XR2J",
        "title": "Panasonic WhisperCeiling DC 110 CFM Ultra-Quiet Bathroom Exhaust Fan",
        "es": "Extractor y ventilador de techo silencioso para baño 110 CFM",
        "brand": "Panasonic",
        "category": "home>bath>ventilation",
        "color": "White",
        "price": 164.99,
        "sale": 149.99,
        "stock": 42,
        "img": "/images/catalog/prod-bath-vent.jpg",
        "desc": (
            "How quiet is this bathroom exhaust fan? Rated at less than 0.3 sones "
            "for whisper-quiet ceiling ventilation with Pick-A-Flow 50/80/110 CFM "
            "ECM motor and Energy Star efficiency."
        ),
    },
    {
        "id": "B001E6DMKY",
        "title": "Broan-NuTone Very Quiet Ceiling Bathroom Exhaust Fan 80 CFM",
        "es": "Ventilador extractor silencioso de baño Broan 80 CFM",
        "brand": "Broan",
        "category": "home>bath>ventilation",
        "color": "White",
        "price": 119.99,
        "sale": None,
        "stock": 31,
        "img": "/images/catalog/prod-bath-vent.jpg",
        "desc": (
            "Engineered for continuous quiet bathroom humidity removal at 0.7 sones "
            "with TrueSeal damper technology that reduces air leakage by up to 50%."
        ),
    },
    {
        "id": "B00MARNO5Y",
        "title": "Aero Pure Super Quiet 80 CFM Recessed Bathroom Fan with LED Light",
        "es": "Ventilador de baño empotrado super silencioso con luz LED",
        "brand": "Aero Pure",
        "category": "home>bath>ventilation",
        "color": "Satin Nickel",
        "price": 134.99,
        "sale": 118.99,
        "stock": 19,
        "img": "/images/catalog/prod-bath-vent.jpg",
        "desc": (
            "Recessed 0.4 sone quiet bathroom exhaust fan approved for installation "
            "directly over tub or shower."
        ),
    },
    {
        "id": "B001PO9I58",
        "title": "Broan-NuTone 70 CFM Quiet Exhaust Fan and Dimmable Overhead Light",
        "es": "Extractor de aire para baño con lámpara regulable",
        "brand": "Broan",
        "category": "home>bath>ventilation",
        "color": "Brushed Nickel",
        "price": 98.99,
        "sale": None,
        "stock": 27,
        "img": "/images/catalog/prod-bath-vent.jpg",
        "desc": (
            "Compact quiet bathroom ventilation fan with corrosion-resistant "
            "galvanized steel housing."
        ),
    },
    {
        "id": "B096W1Q216",
        "title": "Hunter Dempsey 52-Inch Indoor Low-Profile Ceiling Fan with LED & Remote",
        "es": "Ventilador de techo moderno de 52 pulgadas con luz LED y control remoto",
        "brand": "Hunter",
        "category": "home>ceiling-fans",
        "color": "Brushed Nickel",
        "price": 219.99,
        "sale": 189.99,
        "stock": 55,
        "img": "/images/catalog/prod-ceiling-fan.jpg",
        "desc": (
            "WhisperWind reversible 3-speed ceiling fan motor delivers ultra-powerful "
            "airflow with quiet performance for living rooms and bedrooms."
        ),
    },
    {
        "id": "B08CEIL002",
        "title": "Minka-Aire Light Wave 52-Inch Walnut Architectural Ceiling Fan",
        "es": "Ventilador de techo arquitectónico nogal silencioso 52 pulgadas",
        "brand": "Minka-Aire",
        "category": "home>ceiling-fans",
        "color": "Walnut",
        "price": 289.99,
        "sale": None,
        "stock": 24,
        "img": "/images/catalog/prod-ceiling-fan.jpg",
        "desc": (
            "Contemporary three-blade walnut ceiling fan with integrated dimmable "
            "warm-white LED module."
        ),
    },
    {
        "id": "B08CEIL003",
        "title": "Monte Carlo Maverick 60-Inch Outdoor Damp-Rated Wood Ceiling Fan",
        "es": "Ventilador de techo exterior de madera 60 pulgadas motor DC",
        "brand": "Monte Carlo",
        "category": "home>ceiling-fans",
        "color": "Aged Pewter",
        "price": 349.99,
        "sale": 309.99,
        "stock": 14,
        "img": "/images/catalog/prod-ceiling-fan.jpg",
        "desc": "6-speed energy-efficient DC motor outdoor patio and great-room ceiling fan.",
    },
    {
        "id": "B07DEWALT1",
        "title": "DEWALT 20V MAX XR Brushless Cordless Compact Hammer Drill/Driver Kit",
        "es": "Taladro inalámbrico sin escobillas DEWALT 20V MAX XR",
        "brand": "DEWALT",
        "category": "tools>power-drills",
        "color": "Yellow",
        "price": 179.99,
        "sale": 149.99,
        "stock": 68,
        "img": "/images/catalog/prod-power-drill.jpg",
        "desc": (
            "High-efficiency brushless DEWALT drill delivers 57% more runtime over "
            "brushed motors with 2-speed all-metal transmission and LED footlight."
        ),
    },
    {
        "id": "B07DEWALT2",
        "title": "DEWALT ATOMIC 20V MAX Brushless 1/2-Inch Cordless Drill/Driver",
        "es": "Taladro compacto inalámbrico DEWALT ATOMIC 20V",
        "brand": "DEWALT",
        "category": "tools>power-drills",
        "color": "Yellow",
        "price": 129.99,
        "sale": None,
        "stock": 44,
        "img": "/images/catalog/prod-power-drill.jpg",
        "desc": "Compact 6.3-inch front-to-back head fits tight cabinet and framing spaces.",
    },
    {
        "id": "B07MILWK01",
        "title": "Milwaukee M18 FUEL 1/2-Inch Brushless Hammer Drill Driver Kit",
        "es": "Taladro percutor inalámbrico Milwaukee M18 FUEL",
        "brand": "Milwaukee",
        "category": "tools>power-drills",
        "color": "Red",
        "price": 199.99,
        "sale": None,
        "stock": 37,
        "img": "/images/catalog/prod-power-drill.jpg",
        "desc": "POWERSTATE brushless motor delivers 1,400 in-lbs of peak torque.",
    },
    {
        "id": "B09LAMP001",
        "title": "Nordic Brushed Brass Dome Architectural Pendant Lamp 16-Inch",
        "es": "Lámpara colgante de latón cepillado para comedor y cocina",
        "brand": "LumenCraft",
        "category": "home>lighting",
        "color": "Brushed Brass",
        "price": 159.99,
        "sale": 134.99,
        "stock": 29,
        "img": "/images/catalog/prod-pendant-lamp.jpg",
        "desc": "Warm glare-free spun-brass dome pendant fixture compatible with E26 LED bulbs.",
    },
    {
        "id": "B09LAMP002",
        "title": "Matte Ceramic & Oak Kitchen Island Linear Pendant Light",
        "es": "Lámpara colgante cerámica mate y roble para isla de cocina",
        "brand": "LumenCraft",
        "category": "home>lighting",
        "color": "Warm Ivory",
        "price": 189.99,
        "sale": None,
        "stock": 18,
        "img": "/images/catalog/prod-pendant-lamp.jpg",
        "desc": "Hand-glazed matte ceramic shade delivering 2700K architectural task lighting.",
    },
    {
        "id": "B002YI2IG0",
        "title": "Breville Barista Express Brushed Stainless Espresso Machine",
        "es": "Cafetera expreso de acero inoxidable con molinillo integrado",
        "brand": "Breville",
        "category": "home>kitchen",
        "color": "Stainless Steel",
        "price": 699.99,
        "sale": 599.99,
        "stock": 22,
        "img": "/images/catalog/prod-home-appliance.jpg",
        "desc": "Dose-control conical burr grinder and digital PID temperature control.",
    },
    {
        "id": "B01N7853IC",
        "title": "Fellow Ode Brew Grinder Gen 2 Flat-Burr Pour-Over Coffee Mill",
        "es": "Molinillo de café de muelas planas silencioso para cocina",
        "brand": "Fellow",
        "category": "home>kitchen",
        "color": "Matte Black",
        "price": 345.99,
        "sale": None,
        "stock": 33,
        "img": "/images/catalog/prod-home-appliance.jpg",
        "desc": "64mm stainless flat burrs with anti-static technology and quiet grinding.",
    },
    {
        "id": "B09AUDIO01",
        "title": "Sonos Era 100 Wireless Smart Studio Bookshelf Speaker",
        "es": "Altavoz inteligente inalámbrico estéreo para estudio y hogar",
        "brand": "Sonos",
        "category": "electronics>audio",
        "color": "Warm Sand",
        "price": 249.99,
        "sale": None,
        "stock": 51,
        "img": "/images/catalog/prod-smart-audio.jpg",
        "desc": "Dual-angled tweeters and mid-woofer tuned for room-filling stereo separation.",
    },
    {
        "id": "B09AUDIO02",
        "title": "Sennheiser Momentum 4 Adaptive Noise-Canceling Wireless Headphones",
        "es": "Auriculares inalámbricos con cancelación activa de ruido",
        "brand": "Sennheiser",
        "category": "electronics>audio",
        "color": "Graphite",
        "price": 329.99,
        "sale": 279.99,
        "stock": 40,
        "img": "/images/catalog/prod-smart-audio.jpg",
        "desc": "42mm audiophile transducer system with 60-hour battery life and adaptive ANC.",
    },
    {
        "id": "B07JH5LBRZ",
        "title": "ASICS Gel-Venture 9 Trail Running Shoes",
        "es": "Zapatillas para correr en senderos ASICS Gel-Venture",
        "brand": "ASICS",
        "category": "footwear>running",
        "color": "Slate Grey",
        "price": 79.99,
        "sale": 69.99,
        "stock": 85,
        "img": "/images/catalog/prod-smart-audio.jpg",
        "desc": "Rearfoot GEL technology cushioning and trail-specific lug outsole.",
    },
    {
        "id": "B08FY583NX",
        "title": "Brooks Ghost 16 Neutral Road Running Trainers",
        "es": "Tenis ligeros para correr en carretera Brooks Ghost",
        "brand": "Brooks",
        "category": "footwear>running",
        "color": "Navy",
        "price": 139.99,
        "sale": None,
        "stock": 62,
        "img": "/images/catalog/prod-smart-audio.jpg",
        "desc": "Nitrogen-infused DNA LOFT v3 cushioning for smooth everyday road running.",
    },
)


def _ensure_solr_collection(settings: Settings) -> None:
    svc = get_services()
    resp = svc.adapter._client.get(
        f"{svc.adapter._base}/admin/collections",
        params={"action": "LIST", "wt": "json"},
    )
    resp.raise_for_status()
    existing_collections = set(resp.json().get("collections", []))
    existing_aliases = set(svc.adapter.aliases().keys())
    if settings.collection in existing_collections or settings.collection in existing_aliases:
        return
    print(f"  creating Solr collection {settings.collection!r} from configset 'catalog'...")
    svc.adapter.build_projection(settings.collection, "catalog")


def main() -> int:
    settings = Settings()
    print(f"==> Quickstart demo seed on collection={settings.collection!r}")
    reset_services()
    svc = get_services()

    cap_store = TenantCapabilityStore(svc.engine)
    key = PipelineKey(tenant_id=TENANT)
    for cap_name in ("cms", "rules", "semantic", "rerank", "recommend", "migrate"):
        cap_store.set(key, cap_name, True, actor="quickstart-seed")
    print("  enabled capabilities: cms, rules, semantic, rerank, recommend, migrate")

    _ensure_solr_collection(settings)

    version = int(time.time())
    catalog_records, price_records, inv_records, media_records = [], [], [], []
    for idx, item in enumerate(QUICKSTART_PRODUCTS, start=1):
        pid = item["id"]
        cat_parts = item["category"].split(">")
        paths = [">".join(cat_parts[:i]) for i in range(1, len(cat_parts) + 1)]
        catalog_records.append(
            {
                "resolution_key": pid,
                "source_version": version,
                "payload": {
                    "record_type": "simple",
                    "product_id": pid,
                    "sku": pid,
                    "gtin": f"00840000{idx:04d}",
                    "site_id": SITE,
                    "catalog_id": "master",
                    "locale": "en-US",
                    "title": {"en-US": item["title"], "es-ES": item["es"]},
                    "brand": item["brand"],
                    "short_desc": {"en-US": item["desc"], "es-ES": item["es"]},
                    "long_desc": {"en-US": item["desc"]},
                    "features": [item["desc"]],
                    "primary_category": item["category"],
                    "category_paths": paths,
                    "attributes": [
                        {"key": "brand", "value": item["brand"]},
                        {"key": "color", "value": item["color"]},
                        {"key": "category", "value": cat_parts[-1]},
                    ],
                },
            }
        )
        price_records.append(
            {
                "resolution_key": pid,
                "source_version": version,
                "payload": {
                    "prices": [
                        {
                            "price_group": "default",
                            "currency": "USD",
                            "list_price": item["price"],
                            "sale_price": item["sale"],
                        }
                    ]
                },
            }
        )
        inv_records.append(
            {
                "resolution_key": pid,
                "source_version": version,
                "payload": {
                    "status": "in_stock",
                    "inventory_total": item["stock"],
                },
            }
        )
        media_records.append(
            {
                "resolution_key": pid,
                "source_version": version,
                "payload": {
                    "images": [
                        {
                            "url": item["img"],
                            "role": "hero",
                            "alt_text": item["title"],
                        }
                    ]
                },
            }
        )

    ing = svc.ingest()
    r_cat = ing.ingest(TENANT, "pim", Domain.CATALOG, f"qs-cat-{version}", catalog_records)
    r_prc = ing.ingest(TENANT, "erp", Domain.PRICE, f"qs-prc-{version}", price_records)
    r_inv = ing.ingest(TENANT, "wms", Domain.INVENTORY, f"qs-inv-{version}", inv_records)
    r_med = ing.ingest(TENANT, "pim", Domain.MEDIA, f"qs-med-{version}", media_records)
    print(
        f"  ingested {r_cat.projected} bilingual products "
        f"(prices={r_prc.accepted}, stock={r_inv.accepted}, media={r_med.accepted})"
    )

    subprocess.run([sys.executable, str(ROOT / "ops/bin/seed-demo.py")], check=True)
    print("==> Quickstart catalog & merchandising ready!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
