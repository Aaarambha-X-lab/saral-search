from sqlalchemy import Column, DateTime, String, Table, func
from sqlalchemy.dialects.postgresql import JSONB

from csearch.fragments.schema import metadata

# Reusing fragments' MetaData, the same as rules/schema.py and
# experience/schema.py: `init-db.sh` and the `db` test fixture call create_all on
# that one object, so a second MetaData here would leave this table uncreated
# and every auth test would fail on a missing relation.
api_keys = Table(
    "api_keys",
    metadata,
    # PUBLIC and indexed. Verification is one row read by this id, then a
    # constant-time hash comparison -- never a scan across every key.
    Column("key_id", String, primary_key=True),
    # sha256 of the secret. The plaintext is shown once at creation and is not
    # stored: a system that can re-display a key is one where database access
    # yields every key.
    Column("key_hash", String, nullable=False),
    Column("tenant_id", String, nullable=False, index=True),
    # Empty list means every site in the tenant.
    Column("sites", JSONB, nullable=False, default=list),
    Column("scopes", JSONB, nullable=False),
    Column("label", String, nullable=False, default=""),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("expires_at", DateTime(timezone=True)),
    Column("revoked_at", DateTime(timezone=True)),
    # Best-effort. Lets an operator answer "is this key still used?" before
    # rotating it; a failure to write it must never fail the request.
    Column("last_used_at", DateTime(timezone=True)),
)

__all__ = ["api_keys", "metadata"]
