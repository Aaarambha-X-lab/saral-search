from enum import StrEnum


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
