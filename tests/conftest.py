import os
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, text

TEST_DSN = os.environ.get(
    "CSEARCH_TEST_DSN", "postgresql+psycopg://localhost/csearch_test"
)
SOLR_URL = os.environ.get("CSEARCH_SOLR_URL", "http://localhost:8983/solr")


@pytest.fixture(scope="session")
def engine():
    """Live Postgres. Run ./ops/bin/start-dev.sh first."""
    eng = create_engine(TEST_DSN, future=True)
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"Postgres not available at {TEST_DSN}: {exc}")
    return eng


# NOTE: live-DB tests are NOT parallel-safe — drop_all/create_all would race across
# workers. Do not add pytest-xdist (-n) without redesigning this fixture.
@pytest.fixture()
def db(engine):
    """The application schema, created fresh and dropped afterwards.

    EVERY schema module is imported before create_all, for the same reason
    ops/bin/init-db.sh does it: rules/schema.py and experience/schema.py add
    their tables to fragments/schema.py's MetaData when imported, so importing
    only one creates half the schema.

    Without these imports the fixture created whichever tables the current test
    session happened to have imported already -- so `pages` existed when a test
    module touched csearch.experience and did not otherwise. That makes the
    suite order-dependent, and the symptom is a missing relation in a test that
    has nothing to do with the module that stopped importing.

    drop_all removes only tables on THIS MetaData. Django's and Wagtail's tables
    live in the same database (see csearch/workbench/settings.py) and must
    survive; tests/workbench/test_shared_test_database.py asserts that they do.
    """
    import csearch.audit.schema  # noqa: F401 -- registers `audit_log`
    import csearch.auth.schema  # noqa: F401 -- registers `api_keys`
    import csearch.capability.schema  # noqa: F401 -- registers `tenant_capability`
    import csearch.events.impressions  # noqa: F401 -- registers `query_impressions`
    import csearch.events.ledger  # noqa: F401 -- registers `subject_ledger`
    import csearch.events.store  # noqa: F401 -- registers `events`
    import csearch.experience.schema  # noqa: F401 -- registers `pages`
    import csearch.feed.schema  # noqa: F401 -- registers fast_lane_watermarks + bundle_dependencies
    import csearch.observe.querylog  # noqa: F401 -- registers `query_log`
    import csearch.registry.schema  # noqa: F401 -- registers `attribute_registry`
    import csearch.registry.type_schema  # noqa: F401 -- registers `attribute_type_ledger`
    import csearch.rules.schema  # noqa: F401 -- registers `rules` + `synonyms`
    from csearch.fragments.schema import metadata

    metadata.drop_all(engine)
    metadata.create_all(engine)

    # `query_impressions` is RANGE-partitioned, and a partitioned parent with no
    # matching child REJECTS every insert. create_all makes the parent only, so
    # without this the impression tests fail with "no partition of relation
    # found" -- and any OTHER test that happens to run a search would silently
    # log nothing. Same call ops/bin/init-db.sh makes, for the same reason.
    #
    # WIDE window on purpose: tests use fixed dates in 2026, and retention tests
    # write rows 400 days in the past against the real clock. A row with no
    # covering partition is REJECTED, and both stores swallow that into a
    # counter -- so too narrow a window here shows up as a retention test that
    # purges 0 rows, which reads like a broken purge.
    from csearch.events.retention import PARTITIONED, ensure_partitions

    for _table in PARTITIONED:
        ensure_partitions(
            engine, around=datetime(2025, 1, 1, tzinfo=UTC), months_ahead=48, table=_table
        )
        ensure_partitions(engine, months_ahead=3, table=_table)

    yield engine
    metadata.drop_all(engine)


@pytest.fixture(scope="session")
def solr_url():
    import httpx

    try:
        r = httpx.get(f"{SOLR_URL}/admin/info/system", timeout=5.0)
        r.raise_for_status()
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"Solr not available at {SOLR_URL}: {exc}")
    return SOLR_URL


class InMemoryPageRepository:
    """A PageRepository that is not Postgres.

    Lives in conftest so both the protocol tests and the PageStage tests can use
    it: `tests` is not a package, so one test module cannot import another.

    Not a mock -- it is a real, working store. Having two genuine
    implementations of PageRepository from day one is the only way to find out
    whether the interface was drawn in the right place.
    """

    def __init__(self) -> None:
        self._pages: dict[tuple[str, str, str], object] = {}
        # What was written and by whom, so a test can assert the actor reached
        # the store without needing Postgres.
        self.audited: list = []

    def put(self, page, actor=None) -> None:
        self.audited.append(("put", page.trigger.key(), actor))
        self._pages[(page.tenant_id, page.site_id, page.trigger.key())] = page

    def get_by_trigger(self, tenant_id: str, site_id: str, trigger):
        return self._pages.get((tenant_id, site_id, trigger.key()))

    def list_active(self, tenant_id: str, site_id: str) -> list:
        return sorted(
            (
                page
                for (tenant, site, _), page in self._pages.items()
                if tenant == tenant_id and site == site_id and page.status.value == "active"
            ),
            key=lambda p: p.trigger.key(),
        )

    def list_all(self, tenant_id: str, site_id: str) -> list:
        return sorted(
            (
                page
                for (tenant, site, _), page in self._pages.items()
                if tenant == tenant_id and site == site_id
            ),
            key=lambda p: p.trigger.key(),
        )

    def delete(self, tenant_id: str, site_id: str, trigger, actor=None) -> None:
        self.audited.append(("delete", trigger.key(), actor))
        self._pages.pop((tenant_id, site_id, trigger.key()), None)


@pytest.fixture()
def pages_repo() -> InMemoryPageRepository:
    return InMemoryPageRepository()


# ── test-evidence capture (R35, R36) ──────────────────────────────────────────
# The accumulator and the document builder live in tests/evidence.py so they can
# be unit-tested directly. Only the pytest WIRING lives here -- because pytest
# discovers fixtures from conftest.py and registered plugins only, never from an
# arbitrary imported module. A fixture defined in tests/evidence.py is invisible.
from tests.evidence import OBSERVED as _OBSERVED  # noqa: E402


@pytest.fixture()
def observations(request: pytest.FixtureRequest) -> dict:
    """A dict a test writes measured values into, which land in the artifact.

    Keyed by nodeid so the session-end hook can pair observations with outcomes.
    """
    bucket: dict = {}
    _OBSERVED[request.node.nodeid] = bucket
    return bucket


# ── evidence artifact: the session hooks (R36) ─────────────────────────────────
import json as _json  # noqa: E402
import pathlib as _pathlib  # noqa: E402
import subprocess as _subprocess  # noqa: E402
from datetime import UTC as _UTC  # noqa: E402
from datetime import datetime as _datetime  # noqa: E402

from tests.evidence import OUTCOMES as _OUTCOMES  # noqa: E402
from tests.evidence import build_evidence_document as _build_evidence_document  # noqa: E402


def pytest_runtest_logreport(report):
    """Record the outcome of the CALL phase only.

    Setup and teardown also produce reports; taking the last one would let a
    teardown error overwrite a genuine pass -- or, worse, a genuine failure.
    """
    if report.when == "call":
        _OUTCOMES[report.nodeid] = report.outcome


def pytest_sessionfinish(session, exitstatus):
    """Write artifacts/test_evidence.json, if anything in this run was decorated.

    Only decorated tests appear. An artifact holding every test would be a second,
    noisier copy of the pass count rather than evidence of a specific claim.
    """
    entries = []
    for item in getattr(session, "items", []):
        meta = getattr(getattr(item, "obj", None), "__spec_assertion__", None)
        if meta is None:
            continue
        entries.append(
            {
                "nodeid": item.nodeid,
                "meta": meta,
                "outcome": _OUTCOMES.get(item.nodeid, "not-run"),
                "observed": _OBSERVED.get(item.nodeid, {}),
            }
        )
    if not entries:
        return

    try:
        sha = _subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:
        sha = "unknown"

    doc = _build_evidence_document(
        git_sha=sha,
        timestamp=_datetime.now(_UTC).isoformat(),
        entries=entries,
    )
    out = _pathlib.Path(
        os.environ.get("CSEARCH_EVIDENCE_PATH", "artifacts/test_evidence.json")
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(_json.dumps(doc, indent=2, sort_keys=True) + "\n")
