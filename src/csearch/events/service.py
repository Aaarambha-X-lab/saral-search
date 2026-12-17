"""The boundary where a raw identifier becomes a subject_id, and where consent
decides whether anything is recorded at all.

Everything about behavioural capture that has legal weight happens HERE, in one
place, so there is one thing to audit and one thing to get right.
"""

from datetime import UTC, datetime

from csearch.events.ledger import SubjectLedger
from csearch.events.model import Consent, Event, EventType
from csearch.events.store import PostgresEventStore


class EventService:
    """Capture, export and erasure.

    The pepper is held here and in the ledger, and nowhere else. It never
    reaches the store, the model, a log line or an export -- so a database dump,
    on its own, cannot be walked back to people.

    🔴 `subject_id` on an event is the ledger's random UUID, NOT the HMAC. It
    used to be the HMAC, and that had one flaw which could not be repaired after
    the fact: rotating the pepper orphaned every existing row, so an erasure
    request found nothing and reported success. See events/ledger.py.

    That change was free to make only because capture has never been switched on
    in production -- there is no historical data keyed the old way. Making it
    after the first design partner had six months of events would have required
    exactly the migration the old scheme made impossible.
    """

    def __init__(
        self,
        store: PostgresEventStore,
        pepper: str,
        now=None,
        ledger: SubjectLedger | None = None,
    ) -> None:
        self._store = store
        self._pepper = pepper
        self._now = now or (lambda: datetime.now(UTC))
        # Built here when not injected so a caller cannot accidentally construct
        # the service with capture enabled and no ledger to resolve subjects.
        self._ledger = ledger or (
            SubjectLedger(store.engine, pepper=pepper) if pepper else None
        )

    @property
    def enabled(self) -> bool:
        """Capture is OFF unless a pepper is configured.

        Deliberately opt-in at the deployment level as well as the shopper
        level: a customer who has not thought about consent should not begin
        collecting behavioural data because they upgraded.
        """
        return bool(self._pepper)

    def capture(
        self,
        *,
        tenant_id: str,
        site_id: str,
        raw_subject: str,
        consent: Consent,
        event_type: EventType,
        query: str = "",
        doc_id: str = "",
        position: int | None = None,
        query_id: str | None = None,
    ) -> bool:
        """Record an interaction, if consent allows. Returns whether it was.

        `False` is a NORMAL outcome, not an error: no consent means no row, and
        the caller's search still works completely. Raising here would tempt a
        storefront to stop sending consent rather than handle the exception.

        UNKNOWN is treated as DENIED. Consent is opt-in under GDPR and DPDP, so
        silence is not permission -- and a default of "record it" is the one
        mistake that cannot be undone after the fact.
        """
        if not self.enabled:
            return False
        if consent is not Consent.GRANTED:
            return False
        if not raw_subject:
            # No identifier means nothing to pseudonymise. Recording it under a
            # synthetic shared key would create a fake shared subject that no DSAR
            # could ever untangle.
            return False

        event = Event(
            tenant_id=tenant_id,
            site_id=site_id,
            # The ONLY place the raw identifier is touched. It is not stored,
            # not logged, and does not leave this frame -- the ledger turns it
            # into a random uuid and keeps only an HMAC of it as the lookup key.
            subject_id=self._ledger.resolve(tenant_id, raw_subject),
            event_type=event_type,
            at=self._now(),
            query=query,
            doc_id=doc_id,
            position=position,
            query_id=query_id,
        )
        return self._store.record(event)

    # --- subject rights, keyed by the identifier the PERSON knows ------------

    def export_subject(self, tenant_id: str, raw_subject: str) -> list[dict]:
        """A DSAR arrives naming a person, not a hash.

        Resolving the identifier they gave back to their subject uuid is the
        whole reason the ledger is deterministic. With a random per-session id
        this request would be unanswerable.

        Returns nothing once the subject has been erased -- the ledger row is
        gone, so the identifier resolves to nothing and the remaining event rows
        belong to no one.
        """
        subject = self._ledger.lookup(tenant_id, raw_subject) if self._ledger else None
        if subject is None:
            return []
        return self._store.export_subject(tenant_id, subject)

    def erase_subject(self, tenant_id: str, raw_subject: str) -> int:
        """GDPR Art. 17 / DPDP erasure. Returns how many rows were removed.

        Two things happen, and both are deliberate:

          1. The event rows are DELETED. Strongest outcome, and cheap while a
             subject's history is small and the column is indexed.
          2. The ledger row is SHREDDED. This is what makes the guarantee hold
             for data we cannot reach -- a partition already dropped to cold
             storage, a backup taken last week. Those rows survive, and after
             the shred no identifier maps to them, by anyone, ever.

        🟢 Rotation no longer breaks this. Under the old scheme the subject_id
        WAS the HMAC, so a rotated pepper made a person unfindable and their
        erasure silently deleted nothing. The ledger keeps the previous pepper
        readable and erases under both.
        """
        if self._ledger is None:
            return 0
        subject = self._ledger.lookup(tenant_id, raw_subject)
        if subject is None:
            return 0
        removed = self._store.erase_subject(tenant_id, subject)
        self._ledger.forget(tenant_id, raw_subject)
        return removed
