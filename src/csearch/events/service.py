"""The boundary where a raw identifier becomes a subject_id, and where consent
decides whether anything is recorded at all.

Everything about behavioural capture that has legal weight happens HERE, in one
place, so there is one thing to audit and one thing to get right.
"""

from datetime import UTC, datetime

from csearch.events.model import Consent, Event, EventType, pseudonymise
from csearch.events.store import PostgresEventStore


class EventService:
    """Capture, export and erasure.

    The pepper is held here and nowhere else. It never reaches the store, the
    model, a log line or an export -- so a database dump, on its own, cannot be
    walked back to people.
    """

    def __init__(self, store: PostgresEventStore, pepper: str, now=None) -> None:
        self._store = store
        self._pepper = pepper
        self._now = now or (lambda: datetime.now(UTC))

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
            # placeholder would create a fake shared subject that no DSAR could
            # ever untangle.
            return False

        event = Event(
            tenant_id=tenant_id,
            site_id=site_id,
            # The ONLY place the raw identifier is touched. It is not stored,
            # not logged, and does not leave this frame.
            subject_id=pseudonymise(raw_subject, tenant_id, self._pepper),
            event_type=event_type,
            at=self._now(),
            query=query,
            doc_id=doc_id,
            position=position,
        )
        return self._store.record(event)

    # --- subject rights, keyed by the identifier the PERSON knows ------------

    def export_subject(self, tenant_id: str, raw_subject: str) -> list[dict]:
        """A DSAR arrives naming a person, not a hash.

        Recomputing the subject_id from the identifier they gave is the whole
        reason pseudonymisation is deterministic. With a random per-session id
        this request would be unanswerable.
        """
        return self._store.export_subject(
            tenant_id, pseudonymise(raw_subject, tenant_id, self._pepper)
        )

    def erase_subject(self, tenant_id: str, raw_subject: str) -> int:
        """GDPR Art. 17 / DPDP erasure. Returns how many rows were removed.

        ⚠️ If the pepper is ever rotated, previously written subject_ids become
        unreachable by this method -- the same person now hashes differently, and
        their old rows can no longer be found by their identifier. Rotating the
        pepper therefore ORPHANS existing data and breaks erasure for it.
        Retention is what bounds that; `docs/PRIVACY.md` says so plainly.
        """
        return self._store.erase_subject(
            tenant_id, pseudonymise(raw_subject, tenant_id, self._pepper)
        )
