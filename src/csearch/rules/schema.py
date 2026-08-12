from sqlalchemy import Boolean, Column, DateTime, Integer, String, Table, func
from sqlalchemy.dialects.postgresql import JSONB

from csearch.fragments.schema import metadata

# Reusing fragments' MetaData is DELIBERATE. The `db` test fixture calls
# metadata.create_all() on that one object; a second MetaData here would leave
# this table uncreated and every rule test would fail on a missing relation.
rules = Table(
    "rules",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("rule_id", String, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("priority", Integer, nullable=False, default=100),
    Column("enabled", Boolean, nullable=False, default=True),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

synonyms = Table(
    "synonyms",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("set_id", String, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("enabled", Boolean, nullable=False, default=True),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

__all__ = ["metadata", "rules", "synonyms"]
