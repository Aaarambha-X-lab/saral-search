"""Behavioural events, and the privacy machinery that has to exist first.

This is the module that turns Anvi from "processes no personal data" into
"processes personal data on the customer's behalf". Every control below was
designed in rather than added later, because retro-fitting them once events are
in two stores costs several times more -- by then there is no way to find one
person's rows.

🔴 PSEUDONYMISATION IS NOT ANONYMISATION. Under GDPR (Recital 26) and India's
DPDP Act, a pseudonymised record is STILL PERSONAL DATA: the mapping exists, so
the person remains identifiable to whoever holds the key. What it buys is risk
reduction and breach containment, not exemption. Anyone who reads this module and
concludes "we can ignore DSARs now" has read it wrong -- which is exactly why
`erase_subject` and `export_subject` exist.
"""

import enum
import hashlib
import hmac
from datetime import datetime

from pydantic import BaseModel, Field, model_validator


class EventType(enum.StrEnum):
    """What a shopper did.

    Deliberately small. Each value must be something a merchandiser can act on;
    an event nobody analyses is personal data held for no purpose, which is the
    thing every privacy regime asks you to justify.
    """

    SEARCH = "search"
    IMPRESSION = "impression"
    CLICK = "click"
    ADD_TO_CART = "add_to_cart"


class Consent(enum.StrEnum):
    """Whether this shopper permitted behavioural tracking.

    An INPUT, never an assumption. The caller -- the customer's storefront, which
    is the party with the consent banner and the lawful basis -- states it. We
    are not in a position to infer it and must not try.
    """

    GRANTED = "granted"
    DENIED = "denied"
    # The storefront did not say. Treated as DENIED, because consent is
    # opt-in under GDPR and DPDP: silence is not permission.
    UNKNOWN = "unknown"


def pseudonymise(raw_subject: str, tenant_id: str, pepper: str) -> str:
    """Map a real identifier to a stable, opaque `subject_id`.

    HMAC-SHA256, not a bare hash. A bare `sha256(user_id)` is trivially reversed
    for any small identifier space -- email addresses, sequential user ids, phone
    numbers -- by hashing candidates until one matches. The pepper is the secret
    that makes that infeasible, so it must live outside the database: an attacker
    with a database dump and no pepper has no way back.

    Scoped by tenant, so the SAME person shopping at two of our customers gets
    two unrelated subject_ids. Without that, a breach of one customer's data
    would let someone correlate shoppers across all of them.

    Deterministic, and that is a requirement rather than a convenience: a DSAR
    says "delete everything about this person", and answering it means being able
    to recompute their subject_id from the identifier they gave. A random id per
    session would make erasure impossible -- which is a compliance failure
    dressed up as a privacy feature.
    """
    if not pepper:
        # Refused rather than defaulted. An empty pepper silently degrades this
        # to a plain hash, and nothing downstream would look any different.
        raise ValueError(
            "a pepper is required: without it pseudonymisation is a bare hash and "
            "reversible for any small identifier space"
        )
    message = f"{tenant_id}\x00{raw_subject}".encode()
    return hmac.new(pepper.encode(), message, hashlib.sha256).hexdigest()


class Event(BaseModel):
    """One recorded interaction.

    Carries `subject_id` and NEVER the raw identifier. Pseudonymisation happens
    at the boundary (`events/service.py`), so nothing downstream -- no store, no
    log, no future export -- is ever in a position to leak it.
    """

    tenant_id: str = Field(min_length=1)
    site_id: str = Field(min_length=1)
    subject_id: str = Field(min_length=16)
    event_type: EventType
    at: datetime
    # What was searched. Free text, so it can contain personal data the shopper
    # typed -- which is why retention applies to this table too.
    query: str = ""
    doc_id: str = ""
    # 1-based rank of the document when clicked. The whole point of collecting
    # clicks: position bias cannot be corrected without knowing the position.
    position: int | None = None
    # Which SEARCH produced this interaction. The join key to query_impressions,
    # and the reason a click is trainable at all -- without it the rendered set
    # is unknown and the position above cannot be corrected for.
    #
    # Optional because not every interaction comes from a search: a click on a
    # category page has no impression. Requiring it would either lose those
    # events or tempt an integrator into inventing an id, which is worse.
    query_id: str | None = None

    @model_validator(mode="after")
    def _must_carry_what_its_type_needs(self) -> "Event":
        """A click with no document, or an impression with no position, is a row
        that will be dropped by whatever tries to learn from it -- but only after
        it has been stored and retained. Refuse it now."""
        if self.event_type in (EventType.CLICK, EventType.ADD_TO_CART) and not self.doc_id:
            raise ValueError(f"{self.event_type.value} must name a doc_id")
        if self.event_type is EventType.CLICK and self.position is None:
            raise ValueError(
                "a click must record its position; without it position bias "
                "cannot be corrected and the data cannot train anything"
            )
        return self

    @model_validator(mode="after")
    def _must_not_look_like_raw_pii(self) -> "Event":
        """A last line of defence, not the mechanism.

        Pseudonymisation at the boundary is what keeps raw identifiers out. This
        catches a caller that bypassed it and passed an email or a bare user id
        as `subject_id` -- which would otherwise be stored, retained, and
        indistinguishable from a real hash to every later reader.
        """
        if "@" in self.subject_id or " " in self.subject_id:
            raise ValueError(
                "subject_id looks like a raw identifier; it must be the output of "
                "pseudonymise(), never an email, username or user id"
            )
        return self
