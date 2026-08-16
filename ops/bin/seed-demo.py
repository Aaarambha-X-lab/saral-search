#!/usr/bin/env python
"""Seed a realistic merchandising configuration for demos and screenshots.

    uv run python ops/bin/seed-demo.py

The dev database carries no merchandising data -- the test fixture drops its
tables at teardown -- so every workbench screen renders empty. Empty screens
demonstrate nothing, and a document illustrated with them says the product does
not exist.

The catalogue itself is real: 4,998 Amazon ESCI products already in Solr. Only
the MERCHANDISING layer is seeded here, and the product ids below are genuine
documents from that index, not invented ones.

The category tree is shaped deliberately so the resolution inspector shows
EVERY verdict it can produce:

    home > bath > ventilation   no page          -> absent
    home > bath                 page, but DRAFT  -> draft
    home                        ACTIVE           -> matched
    (root)                                       -> never-reached

A tree where everything resolves cleanly would prove the screen renders; it
would not show what the screen is FOR.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from csearch.api.config import Settings  # noqa: E402
from csearch.audit.model import Actor  # noqa: E402
from csearch.experience.model import Page, PageStatus  # noqa: E402
from csearch.experience.trigger import PageTrigger  # noqa: E402
from csearch.rules.model import Condition, Effect, Rule, SynonymSet  # noqa: E402

TENANT, SITE = "acme", "US"
ACTOR = Actor.system("seed-demo")
NOW = datetime.now(UTC)

# Real documents from the ESCI index. Verified present before use.
FAN_QUIET = "acme!US!B001E6DMKY"     # Broan Very Quiet Ceiling Bathroom Exhaust Fan
FAN_AERO = "acme!US!B00MARNO5Y"      # Aero Pure Super Quiet 80 CFM Recessed Fan/Light
FAN_BROAN = "acme!US!B001PO9I58"     # Broan-Nutone Exhaust Fan and Light
FAN_CEILING = "acme!US!B096W1Q216"   # Modern Ceiling Fan with Light, Remote Control
SHOE_ASICS = "acme!US!B07JH5LBRZ"    # ASICS Gel-Venture 7
SHOE_JSLEAP = "acme!US!B08FY583NX"   # JSLEAP Mens Running Shoes
COFFEE_MR = "acme!US!B002YI2IG0"     # Mr. Coffee 12-Cup
COFFEE_ADIR = "acme!US!B01N7853IC"   # ADIRchef Single Serve


def banner(headline, cta_label=None, cta_url=None):
    w = {"type": "banner", "headline": headline}
    if cta_label:
        w |= {"cta_label": cta_label, "cta_url": cta_url}
    return w


def carousel(title, doc_ids):
    return {"type": "product_carousel", "title": title, "doc_ids": doc_ids}


def rich(html):
    return {"type": "rich_text", "html": html}


def page(nav, zones, *, status=PageStatus.ACTIVE, page_type="category",
         profile=None, start=None, end=None):
    return Page(
        tenant_id=TENANT, site_id=SITE, status=status, zones=zones,
        start_time=start, end_time=end,
        trigger=PageTrigger(page_type=page_type, nav_state=nav, profile=profile),
    )


PAGES = [
    # --- the walk the inspector will be screenshotted on -----------------
    page(("home",), {
        "hero": [banner("Everything for the home", "Shop home", "/home")],
        "main": [carousel("Quiet ventilation, top rated",
                          [FAN_QUIET, FAN_AERO, FAN_BROAN, FAN_CEILING])],
    }),
    # Authored but never published -- the verdict that is most often confused
    # with "not configured", and the reason the inspector separates them.
    page(("home", "bath"), {
        "hero": [banner("Bath & ventilation")],
    }, status=PageStatus.DRAFT),
    # home > bath > ventilation is deliberately ABSENT.

    # --- the rest of the tree, so the tree screen looks like a real site --
    page(("home", "kitchen"), {
        "hero": [banner("Kitchen essentials", "Shop kitchen", "/home/kitchen")],
        "main": [carousel("Coffee, every way", [COFFEE_MR, COFFEE_ADIR])],
    }),
    # Same navigation path, different audience. NOT a sibling in the tree --
    # a variant on the same node, which is why the tree counts variants.
    page(("home", "kitchen"), {
        "hero": [banner("Members: 20% off small appliances", "See offer", "/loyalty")],
    }, profile="loyalty"),
    page(("footwear",), {
        "hero": [banner("Footwear")],
        "main": [carousel("Running picks", [SHOE_ASICS, SHOE_JSLEAP])],
    }),
    # A campaign with both bounds, so the schedule timeline has something to
    # draw and the "not yet / expired" verdicts are reachable.
    page(("outdoor",), {
        "hero": [banner("Summer outdoor event", "Shop the event", "/outdoor")],
        "main": [rich("<p>Free delivery on outdoor orders over $75.</p>")],
    }, start=NOW - timedelta(days=6), end=NOW + timedelta(days=12)),
    page(("seasonal",), {
        "hero": [banner("Winter clearance")],
    }, status=PageStatus.ARCHIVED),
    # The search results page itself is a page like any other.
    page((), {
        "hero": [banner("Search results")],
    }, page_type="search"),
]

RULES = [
    Rule(
        rule_id="pin-asics-running", tenant_id=TENANT, priority=10,
        conditions=[Condition(kind="query_contains", value="running")],
        effects=[Effect(kind="pin", doc_ids=[SHOE_ASICS])],
    ),
    Rule(
        rule_id="boost-quiet-ventilation", tenant_id=TENANT, priority=20,
        conditions=[Condition(kind="query_contains", value="quiet")],
        effects=[Effect(kind="boost", field="attr_s_brand", value="Broan", factor=1.6)],
    ),
    Rule(
        rule_id="bury-discontinued-fan", tenant_id=TENANT, priority=30,
        conditions=[Condition(kind="query_contains", value="fan")],
        effects=[Effect(kind="bury", doc_ids=[FAN_CEILING])],
    ),
    Rule(
        rule_id="redirect-sale", tenant_id=TENANT, priority=5,
        conditions=[Condition(kind="query_is", value="sale")],
        effects=[Effect(kind="redirect", target="/promotions/clearance")],
    ),
    Rule(
        rule_id="banner-on-fan-queries", tenant_id=TENANT, priority=40,
        conditions=[Condition(kind="query_contains", value="fan")],
        effects=[Effect(kind="content", zone="hero", style="banner",
                        payload={"type": "banner",
                                 "headline": "Ventilation buying guide",
                                 "cta_label": "Read the guide",
                                 "cta_url": "/guides/ventilation"})],
    ),
    Rule(
        rule_id="filter-in-stock-clearance", tenant_id=TENANT, priority=50,
        enabled=False,  # authored, switched off -- a real state in every deployment
        conditions=[Condition(kind="query_contains", value="clearance")],
        effects=[Effect(kind="filter", field="availability_s", value="in_stock")],
    ),
]

SYNONYMS = [
    SynonymSet(set_id="trainers", tenant_id=TENANT,
               terms=["trainers", "sneakers", "running shoes"], source="search log"),
    SynonymSet(set_id="extractor-fan", tenant_id=TENANT,
               terms=["extractor fan", "exhaust fan", "ventilation fan"],
               source="merchandiser"),
    SynonymSet(set_id="couch", tenant_id=TENANT, terms=["couch", "sofa", "settee"]),
    SynonymSet(set_id="hob", tenant_id=TENANT, terms=["hob", "cooktop"],
               expansion="one_way", source="UK vocabulary"),
]


def seed_csearch() -> None:
    from csearch.api.deps import get_services

    s = get_services()
    for p in PAGES:
        s.page_service.save(p, ACTOR)
    for r in RULES:
        s.rules.put(r, ACTOR)
    for syn in SYNONYMS:
        s.synonyms.put(syn, ACTOR)
    print(f"  pages     {len(PAGES)}")
    print(f"  rules     {len(RULES)}")
    print(f"  synonyms  {len(SYNONYMS)}")


def seed_workbench_user() -> None:
    """A login bound to the tenant. Without a WorkbenchProfile every screen is
    403, because the tenant comes from the session and never from the URL."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "csearch.workbench.settings")
    import django

    django.setup()
    from django.contrib.auth import get_user_model

    from csearch.workbench.models import WorkbenchProfile

    User = get_user_model()
    user, made = User.objects.get_or_create(
        username="demo", defaults={"is_staff": True, "is_superuser": True}
    )
    user.set_password("demo-anvi-2026")
    user.is_staff = user.is_superuser = True
    user.save()
    WorkbenchProfile.objects.update_or_create(
        user=user, defaults={"tenant": TENANT, "sites": [SITE]}
    )
    print(f"  workbench login  demo / demo-anvi-2026  ({'created' if made else 'updated'})")


if __name__ == "__main__":
    print(f"seeding demo merchandising for tenant {TENANT!r} site {SITE!r}")
    print(f"  dsn {Settings().dsn.rsplit('@', 1)[-1]}")
    seed_csearch()
    seed_workbench_user()
    print("done")
