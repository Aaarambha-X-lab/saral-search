"""Every table in the schema is classified as health-critical or not.

MEASURED ON PRODUCTION 2026-08-13: `pages` existed in the schema, was read by
PageStage, and was absent from VPS3's database — and `/health` answered
all-green for a day. PipelineRunner records a stage exception in `diag` and
keeps going, by design, so the only symptom was that merchandising quietly did
nothing.

The fix for that one table is easy. The fix for the PATTERN is this test: a new
table must be deliberately placed in one bucket or the other, so the sixth table
cannot be forgotten the way the fifth was.
"""

from csearch.api.app import HEALTH_OPTIONAL_TABLES, HEALTH_REQUIRED_TABLES


def _all_tables() -> set[str]:
    # Import order matters: rules/ and experience/ register their tables on
    # fragments' MetaData when imported, so importing only one sees half the
    # schema. Same reason ops/bin/init-db.sh imports all three.
    import csearch.audit.schema  # noqa: F401
    import csearch.auth.schema  # noqa: F401
    import csearch.events.store  # noqa: F401
    import csearch.experience.schema  # noqa: F401
    import csearch.feed.schema  # noqa: F401
    import csearch.observe.querylog  # noqa: F401
    import csearch.registry.schema  # noqa: F401
    import csearch.rules.schema  # noqa: F401
    from csearch.fragments.schema import metadata

    return set(metadata.tables)


def test_every_table_is_classified():
    unclassified = _all_tables() - HEALTH_REQUIRED_TABLES - HEALTH_OPTIONAL_TABLES
    assert not unclassified, (
        f"these tables are in neither health bucket: {sorted(unclassified)}. "
        "Add each to HEALTH_REQUIRED_TABLES if a query stage reads it — a missing "
        "one then produces SILENCE, because PipelineRunner swallows stage errors "
        "into diag — or to HEALTH_OPTIONAL_TABLES with the reason it is safe."
    )


def test_the_buckets_do_not_overlap():
    assert not (HEALTH_REQUIRED_TABLES & HEALTH_OPTIONAL_TABLES)


def test_the_buckets_name_only_real_tables():
    """A required table that no longer exists would make /health permanently
    unhealthy, and the message would name a table nobody can create."""
    tables = _all_tables()
    phantom = (HEALTH_REQUIRED_TABLES | HEALTH_OPTIONAL_TABLES) - tables
    assert not phantom, f"health names tables that are not in the schema: {sorted(phantom)}"


def test_pages_is_required():
    """The specific regression. Pinned by name so a future refactor that drops
    it back out fails here rather than on a customer's deployment."""
    assert "pages" in HEALTH_REQUIRED_TABLES
