"""The observed attribute-type ledger: first-seen type wins.

Lives in registry/ because it is attribute GOVERNANCE, alongside the policy
registry -- and because index/ is forbidden from speaking SQL, so the mapper cannot
read it. The resolved ledger is passed IN, exactly as `policy` is.

Reusing fragments' MetaData is DELIBERATE (trap #12). Registered explicitly in both
ops/bin/init-db.sh and the `db` fixture, like every other schema module.
"""

from sqlalchemy import Column, DateTime, Integer, String, Table, func

from csearch.fragments.schema import metadata

attribute_type_ledger = Table(
    "attribute_type_ledger",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("attr_key", String, primary_key=True),
    # The FIRST-SEEN dynamic-field prefix: attr_i_, attr_s_, attr_f_, attr_b_.
    Column("solr_prefix", String, nullable=False),
    Column("first_seen_at", DateTime(timezone=True), server_default=func.now()),
    # Set when a later document implied a DIFFERENT type. The document is still
    # accepted and projected to the first-seen field -- losing a product because one
    # attribute disagreed would be worse than the disagreement.
    Column("conflict_saw", String, nullable=True),
    Column("conflict_count", Integer, nullable=False, default=0),
    Column("conflict_at", DateTime(timezone=True), nullable=True),
)

__all__ = ["attribute_type_ledger", "metadata"]
