from datetime import datetime

from sqlalchemy import Engine, select, update

from csearch.auth.model import ApiKey
from csearch.auth.schema import api_keys


class PostgresApiKeyStore:
    """API keys in Postgres.

    Named for its backing store rather than as "the" key store, matching
    PostgresPageStore: a deployment fronted by a customer's own secret manager
    is a plausible second implementation.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def put(self, key: ApiKey) -> None:
        payload = key.model_dump(mode="json")
        with self._engine.begin() as conn:
            conn.execute(api_keys.insert().values(**payload))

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

    def revoke(self, key_id: str, when: datetime) -> bool:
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
            return conn.execute(stmt).rowcount > 0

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
        except Exception:  # pragma: no cover -- exercised by database failure
            pass
