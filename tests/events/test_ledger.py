"""The subject ledger — the indirection that makes erasure survive key rotation.

These tests have legal weight. Each asserts a property a DSAR response relies on.

The design being tested exists because the one it replaces was broken in a way
that could not be repaired after the fact:

    subject_id = HMAC(pepper, tenant || raw_id), stamped on EVERY event row

Rotate the pepper -- because it leaked, because an operator rotates credentials
on a schedule, because someone left -- and every historical row is orphaned. A
subject asking for erasure hashes to a value that matches nothing, so the
erasure silently succeeds while deleting none of their data. That is a
compliance failure that reports success.

The fix is one level of indirection: a ledger maps the identifier to a RANDOM
uuid, and events carry only the uuid. Erasure deletes the ledger row, and the
history becomes permanently unlinkable without touching an event partition.

🔴 The ledger's own lookup key is still HMAC-with-pepper, NOT a bare SHA-256.
The consult that proposed this design used a bare hash, and a bare hash of an
email address or a phone number is brute-forceable from a database dump -- on
the ONE table that maps to a real human. Both mechanisms are needed and they
defeat different attacks.
"""

import pytest

from csearch.events.ledger import SubjectLedger
from csearch.events.store import events  # noqa: F401  -- registers the table

pytestmark = pytest.mark.live

PEPPER = "test-pepper-not-a-real-secret"
OTHER_PEPPER = "a-different-pepper-after-rotation"


@pytest.fixture()
def ledger(db) -> SubjectLedger:
    return SubjectLedger(db, pepper=PEPPER)


def test_the_same_identifier_always_resolves_to_the_same_uuid(ledger):
    """Erasure and export are both lookups by identifier, so resolution must be
    stable. A fresh uuid per call would make a DSAR unanswerable."""
    first = ledger.resolve("acme", "user@example.com")
    second = ledger.resolve("acme", "user@example.com")
    assert first == second


def test_different_identifiers_get_different_uuids(ledger):
    assert ledger.resolve("acme", "a@example.com") != ledger.resolve(
        "acme", "b@example.com"
    )


def test_the_same_person_at_two_tenants_is_two_subjects(ledger):
    """Without tenant scoping, a breach of one customer's data would let someone
    correlate shoppers across every customer we have."""
    assert ledger.resolve("acme", "user@example.com") != ledger.resolve(
        "globex", "user@example.com"
    )


def test_the_uuid_is_not_derived_from_the_identifier(ledger):
    """The uuid must be RANDOM, not a hash of the input.

    If it were derived, deleting the ledger row would not shred anything: anyone
    holding the identifier could recompute the uuid and re-link the history. The
    whole erasure story depends on the link existing ONLY in the ledger row.
    """
    subject = ledger.resolve("acme", "user@example.com")
    same_inputs_fresh_ledger = SubjectLedger(ledger.engine, pepper=PEPPER)
    # A second ledger over the same database finds the STORED row, so it agrees.
    assert same_inputs_fresh_ledger.resolve("acme", "user@example.com") == subject
    # But with the row gone, the uuid is unrecoverable -- see the erasure test.


def test_erasure_deletes_the_link_and_the_uuid_becomes_unrecoverable(ledger):
    """Crypto-shredding. This is the assertion a DSAR response rests on."""
    subject = ledger.resolve("acme", "user@example.com")

    assert ledger.forget("acme", "user@example.com") is True

    # The identifier no longer resolves to anything.
    assert ledger.lookup("acme", "user@example.com") is None

    # And resolving again mints a DIFFERENT subject: the old history is now
    # attached to a uuid that no identifier maps to, by anyone, ever.
    assert ledger.resolve("acme", "user@example.com") != subject


def test_forgetting_an_unknown_subject_reports_false_and_does_not_raise(ledger):
    """A DSAR for someone who never shopped is a normal event, not an error."""
    assert ledger.forget("acme", "never-seen@example.com") is False


def test_rotating_the_pepper_does_not_orphan_existing_subjects(ledger, db):
    """🔴 THE POINT OF THE WHOLE DESIGN.

    Under the old scheme this was impossible: the subject_id WAS the HMAC, so a
    new pepper meant a new id and every historical row became unreachable. Here
    the pepper protects only the LOOKUP KEY, and the uuid on the events never
    moves.

    ⚠️ Rotation is LAZY, and it has to be. Writing this test first asserted a
    bulk `rekey_from()`, which is not implementable: re-keying means recomputing
    HMAC(new_pepper, tenant ‖ raw_id), and the ledger deliberately does not
    store raw_id. The only moment the identifier is in hand is the next time
    that shopper appears -- so that is when the row is re-stamped.
    """
    subject = ledger.resolve("acme", "user@example.com")

    rotated = SubjectLedger(
        db, pepper=OTHER_PEPPER, version="2", previous=(PEPPER, "1")
    )
    assert rotated.pending_rekey() == 1

    # The dormant subject is still reachable under the old pepper.
    assert rotated.lookup("acme", "user@example.com") == subject

    # Seeing them again re-stamps the row, and the uuid is carried over -- so
    # every event already written is still theirs.
    assert rotated.resolve("acme", "user@example.com") == subject
    assert rotated.pending_rekey() == 0

    # And erasure still finds them afterwards.
    assert rotated.forget("acme", "user@example.com") is True


def test_erasure_after_rotation_finds_a_subject_never_seen_again(ledger, db):
    """The case the lazy scheme could most easily get wrong.

    A shopper who has not returned since the rotation is still keyed under the
    OLD pepper. "We could not find you" is not an answer a DSAR accepts, so
    forget() must try both.
    """
    ledger.resolve("acme", "dormant@example.com")
    rotated = SubjectLedger(
        db, pepper=OTHER_PEPPER, version="2", previous=(PEPPER, "1")
    )
    assert rotated.forget("acme", "dormant@example.com") is True
    assert rotated.lookup("acme", "dormant@example.com") is None


def test_a_lookup_under_the_wrong_pepper_finds_nothing(ledger, db):
    """The pepper is a secret and must actually be load-bearing. If a wrong
    pepper still resolved, it would not be protecting the lookup key at all.

    No `previous` here: this is a wrong pepper, not a rotated one.
    """
    ledger.resolve("acme", "user@example.com")
    wrong = SubjectLedger(db, pepper=OTHER_PEPPER)
    assert wrong.lookup("acme", "user@example.com") is None


def test_an_empty_pepper_is_refused(db):
    """An empty pepper silently degrades the lookup key to a bare hash, and
    nothing downstream would look any different. Refuse rather than default --
    the same stance events/model.py:73 already takes."""
    with pytest.raises(ValueError, match="pepper"):
        SubjectLedger(db, pepper="")


def test_the_raw_identifier_is_never_stored(ledger, db):
    """A ledger holding raw emails would defeat its own purpose: it is the one
    table that maps to a human, so it is the one an attacker wants."""
    from sqlalchemy import text

    ledger.resolve("acme", "user@example.com")
    with db.connect() as conn:
        rows = conn.execute(text("SELECT * FROM subject_ledger")).mappings().all()
    assert rows, "nothing was written"
    blob = " ".join(str(v) for row in rows for v in row.values())
    assert "user@example.com" not in blob
    assert "example.com" not in blob
