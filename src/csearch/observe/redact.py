"""Strip the personal data shoppers type into a search box.

`query_log` carries no user, session or IP column and a test enforces that. The
query STRING was the hole: shoppers routinely type their own email address, a
phone number, an order reference or a card number into a search field, and every
one of those lands verbatim in a table a merchandiser can read and a backup can
outlive. Retention shortens the exposure; it does not remove it.

This runs in the WRITE PATH, so a redacted query is the only version that ever
reaches storage. Redacting on read would leave the raw value in the table, which
is the thing that matters in a breach.

⚠️ Scoped honestly: this catches the FORMATTED identifiers -- addresses, phone
numbers, card numbers. It cannot catch "jane smith montreal", because that is
indistinguishable from a brand and a place, and a redactor aggressive enough to
catch it would eat half the real traffic. Retention and access control carry the
rest; see docs/PRIVACY.md.
"""

import re

# Order is load-bearing. A 16-digit card also matches a permissive phone
# pattern, so cards run FIRST -- otherwise the phone rule eats part of the
# number and leaves the remainder in the log, which looks redacted and is not.
#
# Card: 13-19 digits in groups, optionally separated by spaces or hyphens. No
# Luhn check: the goal is to keep the number out of the log, and a mistyped card
# is every bit as sensitive as a valid one.
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")

# Email: deliberately permissive on the local part -- plus-addressing, dots and
# hyphens are all common and all still identify a person.
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")

# Phone: an optional country code and 7-15 digits with the usual separators.
# Requires at least one separator or a leading +, so a bare 7-digit part number
# is not swallowed -- `part no 5550123` is a real query and must survive.
_PHONE = re.compile(
    r"(?:\+\d{1,3}[ .-]?)?"
    r"(?:\(\d{2,4}\)[ .-]?|\d{2,4}[ .-])"
    r"\d{2,4}[ .-]?\d{2,4}(?:[ .-]?\d{2,4})?"
)

_RULES = ((_CARD, "[CARD]"), (_EMAIL, "[EMAIL]"), (_PHONE, "[PHONE]"))

# Already-redacted text must survive a second pass unchanged. A retry, or two
# call sites both doing the right thing, must not produce [EMAIL][EMAIL].
_PLACEHOLDER = re.compile(r"\[(?:CARD|EMAIL|PHONE)\]")


def redact(text: str | None) -> str:
    """Return `text` with formatted personal identifiers replaced.

    Never raises: this sits on the telemetry write path, and a shopper's search
    must not fail because a redaction pattern met an input it disliked.
    """
    if not text:
        return ""
    # Protect existing placeholders so the phone rule cannot chew on them.
    parts = _PLACEHOLDER.split(text)
    kept = _PLACEHOLDER.findall(text)
    cleaned = []
    for part in parts:
        for pattern, replacement in _RULES:
            part = pattern.sub(replacement, part)
        cleaned.append(part)
    out = cleaned[0]
    for placeholder, part in zip(kept, cleaned[1:], strict=True):
        out += placeholder + part
    return out
