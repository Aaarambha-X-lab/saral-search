from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()

fragments = Table(
    "fragments",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("resolution_key", String, primary_key=True),
    Column("source_id", String, primary_key=True),
    Column("domain", String, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("source_version", BigInteger, nullable=False),
    Column("content_hash", String, nullable=True),
    Column("received_at", DateTime(timezone=True), server_default=func.now()),
)

orphans = Table(
    "orphan_fragments",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("resolution_key", String, primary_key=True),
    Column("source_id", String, primary_key=True),
    Column("domain", String, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("source_version", BigInteger, nullable=False),
    Column("received_at", DateTime(timezone=True), server_default=func.now()),
)
