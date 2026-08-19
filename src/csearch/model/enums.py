from enum import StrEnum
from typing import Literal


class RecordType(StrEnum):
    SIMPLE = "simple"
    VARIANT = "variant"
    PARENT = "parent"
    BUNDLE = "bundle"
    KIT = "kit"
    CONFIGURABLE = "configurable"
    SUBSCRIPTION = "subscription"
    DIGITAL = "digital"
    SERVICE = "service"
    GIFT_CARD = "gift_card"


class Domain(StrEnum):
    """Fragment store partitions. One source owns one domain for one record."""

    CATALOG = "catalog"
    PRICE = "price"
    INVENTORY = "inventory"
    REVIEWS = "reviews"
    CONTENT = "content"
    MEDIA = "media"
    ENTITLEMENT = "entitlement"


class Availability(StrEnum):
    IN_STOCK = "in_stock"
    OUT_OF_STOCK = "out_of_stock"
    BACKORDER = "backorder"
    PREORDER = "preorder"
    DISCONTINUED = "discontinued"
    EOL = "eol"


# Which KIND of page a request is for. Lives here rather than in experience/
# because model/ must import NOTHING -- and until 2026-08-18 model/context.py
# imported it from csearch.experience.trigger, which made the purest core module
# depend on an optional capability. experience/ imports it back from here.
PageType = Literal["search", "plp", "pdp", "category", "typeahead"]
