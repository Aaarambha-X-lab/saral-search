from sqlalchemy import Boolean, Column, DateTime, String, Table, func
from sqlalchemy.dialects.postgresql import JSONB

from csearch.fragments.schema import metadata

# Reusing fragments' MetaData is DELIBERATE, exactly as rules/schema.py does:
# the `db` test fixture calls metadata.create_all() on that one object, and a
# second MetaData here would leave this table uncreated with no error until the
# first query.
attribute_registry = Table(
    "attribute_registry",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("key", String, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("enabled", Boolean, nullable=False, default=True),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

__all__ = ["attribute_registry", "metadata"]
