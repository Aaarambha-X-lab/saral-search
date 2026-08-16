"""Lane A steps 6 and 9: normalisation and derivation.

Deliberately NOT machine learning. `16GB` -> `16 GB` is a lookup table, and a
model here would be non-deterministic on a job that must be exact. The indexing
synthesis names three places ML genuinely belongs, and this is not one of them.

The concrete bug this closes
----------------------------
`model/context.py` defaulted the facet set to `attr_s_color` (US spelling) while
a tenant sending `colour` (UK) got a field nobody faceted. Nothing normalised
the key, so the default facet silently matched zero documents. Spelling is the
smallest case of a general problem: `16GB`, `16 GB` and `16gb` are three facet
entries for one value.
"""

from __future__ import annotations

import re
import unicodedata

# Key aliases. Deliberately a table, not a fuzzy matcher: a wrong merge is a
# silent data error, and two attributes collapsing into one is unrecoverable
# without a reindex.
_KEY_ALIASES = {
    "color": "colour",
    "colours": "colour",
    "colors": "colour",
    "size_uk": "size",
    "sizes": "size",
    "material_type": "material",
    "brand_name": "brand",
}

# Colour families, for a swatch facet that does not offer 400 shades.
_COLOUR_FAMILY = {
    "black": "black", "jet": "black", "charcoal": "black", "onyx": "black",
    "white": "white", "ivory": "white", "cream": "white", "off white": "white",
    "grey": "grey", "gray": "grey", "silver": "grey", "slate": "grey",
    "blue": "blue", "navy": "blue", "azure": "blue", "cobalt": "blue",
    "teal": "blue", "turquoise": "blue",
    "red": "red", "crimson": "red", "burgundy": "red", "maroon": "red",
    "green": "green", "olive": "green", "emerald": "green", "sage": "green",
    "yellow": "yellow", "gold": "yellow", "mustard": "yellow",
    "orange": "orange", "coral": "orange", "rust": "orange",
    "pink": "pink", "rose": "pink", "fuchsia": "pink", "blush": "pink",
    "purple": "purple", "violet": "purple", "lilac": "purple", "plum": "purple",
    "brown": "brown", "tan": "brown", "beige": "brown", "taupe": "brown",
    "khaki": "brown", "chocolate": "brown",
}

# Unit canonicalisation. Longest-first so "mb" cannot match inside "gb".
_UNITS = [
    ("terabytes", "TB"), ("terabyte", "TB"), ("tb", "TB"),
    ("gigabytes", "GB"), ("gigabyte", "GB"), ("gb", "GB"),
    ("megabytes", "MB"), ("megabyte", "MB"), ("mb", "MB"),
    ("kilograms", "kg"), ("kilogram", "kg"), ("kgs", "kg"), ("kg", "kg"),
    ("grams", "g"), ("gram", "g"),
    ("millimetres", "mm"), ("millimeters", "mm"), ("mm", "mm"),
    ("centimetres", "cm"), ("centimeters", "cm"), ("cm", "cm"),
    ("metres", "m"), ("meters", "m"),
    ("inches", "in"), ("inch", "in"),
    ("litres", "L"), ("liters", "L"),
]

_QUANTITY = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([A-Za-z]+)\s*$")


def normalise_key(key: str) -> str:
    """Canonical attribute key. Lower-cased, underscored, aliases resolved."""
    slug = re.sub(r"[\s\-]+", "_", key.strip().lower())
    return _KEY_ALIASES.get(slug, slug)


def normalise_value(value):
    """Canonical value. Non-strings pass through untouched.

    Only quantities are rewritten -- `16gb` becomes `16 GB`. Free text is left
    alone: rewriting a title would be a content change dressed as normalisation.
    """
    if not isinstance(value, str):
        return value
    text = unicodedata.normalize("NFKC", value).strip()
    m = _QUANTITY.match(text)
    if not m:
        return re.sub(r"\s+", " ", text)
    number, unit = m.group(1), m.group(2).lower()
    for candidate, canonical in _UNITS:
        if unit == candidate:
            number = number.rstrip("0").rstrip(".") if "." in number else number
            return f"{number} {canonical}"
    return re.sub(r"\s+", " ", text)


def colour_family(value: str) -> str | None:
    """Map a shade to its family, or None when it is not a colour we know.

    None rather than a guess: a swatch facet showing "unknown" for a fifth of the
    catalogue is worse than one that omits those products, and a wrong family is
    invisible to everyone except the shopper who filtered by it.
    """
    if not isinstance(value, str):
        return None
    text = re.sub(r"\s+", " ", value.strip().lower())
    if text in _COLOUR_FAMILY:
        return _COLOUR_FAMILY[text]
    # A compound shade takes the family of its LAST word: "dark forest green"
    # is green. Taking the first would make "green apple" a colour.
    words = text.split()
    for word in reversed(words):
        if word in _COLOUR_FAMILY:
            return _COLOUR_FAMILY[word]
    return None
