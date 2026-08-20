"""The subject ledger: one level of indirection, so erasure survives rotation.

The scheme this replaces stamped `HMAC(pepper, tenant || raw_id)` directly onto
every event row. It was deterministic, tenant-scoped and un-reversible, all of
which was right -- and it had one flaw that could not be repaired after the
fact: **rotating the pepper orphaned every existing row**. A subject asking for
erasure hashed to a value matching nothing, so the erasure reported success and
deleted none of their data. A compliance failure that returns 200.

Here the identifier maps to a RANDOM uuid, and events carry only the uuid:

    subject_ledger:   HMAC(pepper, tenant || raw_id)  ->  random subject_uuid
    events:           subject_uuid only

Erasure deletes ONE ledger row. The history stays, attached to a uuid that no
identifier maps to any more -- crypto-shredding. Nothing rewrites a
multi-gigabyte partition, which matters because a DSAR has a legal clock on it.

🔴 The lookup key is HMAC-with-pepper and NOT a bare SHA-256. The consult that
proposed this indirection keyed the ledger on `sha256(tenant || raw_id)`, which
reintroduces exactly the attack `events/model.py:57-61` documents: an email
address or a phone number is a small enough space to brute-force from a database
dump, and this is the ONE table that maps to a human. The two mechanisms are
orthogonal and both are needed --

    HMAC-with-pepper  defeats offline enumeration of the lookup key
    random uuid       defeats the rotation-orphan trap

⚠️ Pseudonymisation is not anonymisation. While the ledger row exists the events
are still personal data and DSARs still apply. What shredding buys is that after
erasure they are not.
"""

import uuid

from sqlalchemy import (
    Column,
    DateTime,
    Engine,
    String,
    Table,
    delete,
    func,
    select,
)

from csearch.events.model import pseudonymise
from csearch.fragments.schema import metadata

# Postgres only, like every other table in this module -- see events/store.py
# for why behavioural data is never projected into Solr.
subject_ledger = Table(
    "subject_ledger",
    metadata,
    # The HMAC of (tenant, raw identifier). Never the identifier itself: this is
    # the table an attacker wants, because it is the only one that maps to a
    # person.
    Column("lookup_key", String, primary_key=True),
    Column("tenant_id", String, nullable=False),
    # Random. NOT derived from the identifier -- if it were, deleting the row
    # would shred nothing, because anyone holding the identifier could recompute
    # the uuid and re-link the history.
    Column("subject_uuid", String, nullable=False),
    # Which pepper produced `lookup_key`. Rotation cannot be done in bulk -- the
    # ledger has no raw identifiers to recompute keys from, by design -- so it is
    # done lazily, one subject at a time, at the only moment the identifier is in
    # hand: the next time that shopper appears.
    Column("pepper_version", String, nullable=False, server_default="1"),
    Column("created_at", DateTime(timezone=True), nullable=False,
           server_default=func.now()),
)


class SubjectLedger:
    """Identifier -> subject uuid, and the subject-rights operations over it.

    `previous` keeps the pre-rotation pepper readable. Lookups try the current
    pepper first and fall back to it; `resolve` re-stamps any row it finds under
    the old one. Without that fallback, rotating would orphan every dormant
    subject -- the exact failure this class exists to prevent, reintroduced one
    level up.
    """

    def __init__(
        self,
        engine: Engine,
        pepper: str,
        version: str = "1",
        previous: tuple[str, str] | None = None,
    ) -> None:
        if not pepper:
            # Refused rather than defaulted, exactly as pseudonymise() does. An
            # empty pepper degrades the lookup key to a bare hash and nothing
            # downstream would look any different.
            raise ValueError(
                "a pepper is required: without it the ledger lookup key is a "
                "bare hash and reversible for any small identifier space"
            )
        self.engine = engine
        self._pepper = pepper
        self._version = version
        self._previous = previous  # (pepper, version)

    def _key(self, tenant_id: str, raw_subject: str) -> str:
        return pseudonymise(raw_subject, tenant_id, self._pepper)

    def _previous_key(self, tenant_id: str, raw_subject: str) -> str | None:
        if self._previous is None:
            return None
        return pseudonymise(raw_subject, tenant_id, self._previous[0])

    def _find(self, conn, tenant_id: str, raw_subject: str):
        """(subject_uuid, key_it_was_found_under, was_stale) or None."""
        key = self._key(tenant_id, raw_subject)
        row = conn.execute(
            select(subject_ledger.c.subject_uuid).where(
                subject_ledger.c.lookup_key == key
            )
        ).first()
        if row:
            return row[0], key, False
        old = self._previous_key(tenant_id, raw_subject)
        if old is None:
            return None
        row = conn.execute(
            select(subject_ledger.c.subject_uuid).where(
                subject_ledger.c.lookup_key == old
            )
        ).first()
        return (row[0], old, True) if row else None

    def lookup(self, tenant_id: str, raw_subject: str) -> str | None:
        """The subject uuid, or None if this identifier has never been seen."""
        with self.engine.connect() as conn:
            found = self._find(conn, tenant_id, raw_subject)
        return found[0] if found else None

    def resolve(self, tenant_id: str, raw_subject: str) -> str:
        """The subject uuid, minting one on first sight.

        Deterministic per identifier, which is a requirement and not a
        convenience: a DSAR says "everything about this person", and answering
        it means being able to find them again from what they gave us.
        """
        key = self._key(tenant_id, raw_subject)
        with self.engine.begin() as conn:
            found = self._find(conn, tenant_id, raw_subject)
            if found:
                subject, found_key, stale = found
                if stale:
                    # Lazy re-key. This is the ONLY moment we hold the raw
                    # identifier, so it is the only moment the new key can be
                    # computed. The uuid is deliberately carried over: every
                    # event row already carries it and none of them move.
                    conn.execute(
                        subject_ledger.update()
                        .where(subject_ledger.c.lookup_key == found_key)
                        .values(lookup_key=key, pepper_version=self._version)
                    )
                return subject
            minted = str(uuid.uuid4())
            # ON CONFLICT DO NOTHING, then re-read: two workers can race here,
            # and the loser must adopt the winner's uuid rather than overwrite
            # it. Overwriting would split one person's history across two
            # subjects, and only one of them would ever be erased.
            from sqlalchemy.dialects.postgresql import insert

            conn.execute(
                insert(subject_ledger)
                .values(
                    lookup_key=key,
                    tenant_id=tenant_id,
                    subject_uuid=minted,
                    pepper_version=self._version,
                )
                .on_conflict_do_nothing(index_elements=["lookup_key"])
            )
            settled = conn.execute(
                select(subject_ledger.c.subject_uuid).where(
                    subject_ledger.c.lookup_key == key
                )
            ).first()
        return settled[0]

    def forget(self, tenant_id: str, raw_subject: str) -> bool:
        """Crypto-shred one subject. True if there was a link to break.

        Deliberately does NOT touch the event rows. They become unlinkable, which
        is the point: rewriting history on every erasure would make a DSAR an
        O(table) operation, and the legal clock does not care how big the table
        got.
        """
        keys = [self._key(tenant_id, raw_subject)]
        old = self._previous_key(tenant_id, raw_subject)
        if old is not None:
            # Erase under BOTH peppers. A subject who has not been seen since a
            # rotation is still keyed under the old one, and "we could not find
            # you" is not an answer a DSAR accepts.
            keys.append(old)
        with self.engine.begin() as conn:
            result = conn.execute(
                delete(subject_ledger).where(subject_ledger.c.lookup_key.in_(keys))
            )
        return result.rowcount > 0

    def pending_rekey(self) -> int:
        """How many rows are still keyed under the PREVIOUS pepper.

        Rotation is complete when this reaches zero, and it only reaches zero for
        subjects who come back. Long-dormant subjects keep their old-pepper row
        until they return or their events age out of retention -- which is
        correct, and is why the old pepper cannot be destroyed on a timer.
        """
        if self._previous is None:
            return 0
        with self.engine.connect() as conn:
            return conn.execute(
                select(func.count())
                .select_from(subject_ledger)
                .where(subject_ledger.c.pepper_version != self._version)
            ).scalar_one()
