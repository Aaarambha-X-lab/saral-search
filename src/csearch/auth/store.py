import logging
from datetime import datetime

from sqlalchemy import Engine, select, update
from sqlalchemy.exc import SQLAlchemyError

from csearch.audit.log import NullAuditLog, record_change
from csearch.audit.log import now as _now
from csearch.audit.model import Action, Actor, AuditEvent
from csearch.auth.model import ApiKey
from csearch.auth.schema import api_keys


class PostgresApiKeyStore:
    """API keys in Postgres.

    Named for its backing store rather than as "the" key store, matching
    PostgresPageStore: a deployment fronted by a customer's own secret manager
    is a plausible second implementation.
    """

    def __init__(self, engine: Engine, audit=None) -> None:
        self._engine = engine
        self._audit = audit or NullAuditLog()

    def put(self, key: ApiKey, actor: Actor | None = None) -> None:
        """Issuing a key GRANTS ACCESS, so it is the most important thing in the
        trail -- more than any single page edit.

        `key_hash` is stripped from the recorded payload. The audit log is read
        by more people than hold the credential, and a trail that leaks the
        thing it is auditing is worse than no trail.
        """
        payload = key.model_dump(mode="json")
        recorded = {k: v for k, v in payload.items() if k != "key_hash"}
        with self._engine.begin() as conn:
            conn.execute(api_keys.insert().values(**payload))
            record_change(
                self._audit, conn, actor=actor, tenant_id=key.tenant_id,
                object_type="api_key", object_id=key.key_id,
                before=None, after=recorded,
                note=f"scopes={','.join(s.value for s in key.scopes)}",
            )

    def get(self, key_id: str) -> ApiKey | None:
        """One indexed row read -- the whole reason key_id is public."""
        stmt = select(api_keys).where(api_keys.c.key_id == key_id)
        with self._engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()
        return ApiKey.model_validate(dict(row)) if row else None

    def list_for_tenant(self, tenant_id: str) -> list[ApiKey]:
        """Every key, including revoked and expired ones.

        Deliberately not filtered: an operator auditing access needs to see the
        keys that WERE live, and hiding revoked ones would make the screen lie
        about what happened.
        """
        stmt = (
            select(api_keys)
            .where(api_keys.c.tenant_id == tenant_id)
            .order_by(api_keys.c.created_at.desc())
        )
        with self._engine.connect() as conn:
            return [ApiKey.model_validate(dict(r)) for r in conn.execute(stmt).mappings()]

    def revoke(self, key_id: str, when: datetime, actor: Actor | None = None) -> bool:
        """Revocation is a TIMESTAMP, not a delete.

        A deleted key leaves no evidence that it ever existed, which is exactly
        what an audit needs. It also frees the key_id for reuse, so a later key
        could inherit an old one's identity in the logs.

        Returns whether a live key was actually revoked, so a caller can tell
        "revoked" from "there was nothing to revoke".
        """
        stmt = (
            update(api_keys)
            .where(api_keys.c.key_id == key_id, api_keys.c.revoked_at.is_(None))
            .values(revoked_at=when)
        )
        with self._engine.begin() as conn:
            row = conn.execute(
                select(api_keys.c.tenant_id).where(api_keys.c.key_id == key_id)
            ).first()
            revoked = conn.execute(stmt).rowcount > 0
            if revoked and actor is not None and row is not None:
                # REVOKE rather than UPDATE: withdrawing access is a distinct
                # act, and "show me every revocation" must not require reading
                # every key edit to work out which ones removed access.
                self._audit.record(
                    conn,
                    AuditEvent.of(
                        actor=actor, tenant_id=row[0], action=Action.REVOKE,
                        object_type="api_key", object_id=key_id, at=_now(),
                        after={"revoked_at": when.isoformat()},
                    ),
                )
            return revoked

    def touch(self, key_id: str, when: datetime) -> None:
        """Record last use. BEST EFFORT -- never fails the caller.

        This runs on every authenticated request. A telemetry write is not worth
        a 500 on a shopper's search, so a failure here is swallowed: the worst
        case is an operator seeing a stale "last used" while the key works
        perfectly.
        """
        stmt = (
            update(api_keys).where(api_keys.c.key_id == key_id).values(last_used_at=when)
        )
        try:
            with self._engine.begin() as conn:
                conn.execute(stmt)
        except SQLAlchemyError as exc:  # pragma: no cover -- exercised by database failure
            logging.getLogger(__name__).warning(
                "api_key.touch_failed key_id=%s err=%s", key_id, exc
            )
