"""A declared endpoint that does not exist is a lie in GET /capabilities.

Driven by the app's OWN route table, the same technique as
tests/api/test_isolation_boundary.py -- which is how a new endpoint is forced to
declare its tenancy proof. A hand-maintained list of routes would drift the moment
someone added one.

🔴 Lives in tests/api/ because the `client` fixture is defined in
tests/api/conftest.py, and pytest applies a conftest only to its own directory and
below. Placed in tests/capability/ it errored with "fixture 'client' not found" --
the same trap tests/api/test_isolation_boundary.py already sits here to avoid.

🔴 Reaches the app through `client.app`. Constructing a second FastAPI app here
would be trap #10 in a new costume: the test would pass against a route table
nobody serves.
"""

import pytest
from tests.evidence import spec_assertion

from csearch.capability.declare import CAPABILITIES


@pytest.fixture()
def route_paths(client) -> set[str]:
    return {r.path for r in client.app.routes if hasattr(r, "path")}


def _served(endpoint: str, paths: set[str]) -> bool:
    """Declared endpoints are PREFIXES: /rules covers /rules/{rule_id}."""
    stem = endpoint.rstrip("/")
    return any(p == endpoint or p.startswith(stem + "/") for p in paths)


@spec_assertion(
    requirement="R26",
    assertion="every endpoint a capability declares is served by the app",
)
def test_every_declared_endpoint_is_a_real_route(route_paths, observations):
    missing = [
        f"{cap.name} declares {ep!r}, which nothing serves"
        for cap in CAPABILITIES.values()
        for ep in cap.endpoints
        if not _served(ep, route_paths)
    ]
    observations["route_count"] = len(route_paths)
    observations["declared_endpoints"] = sorted(
        ep for c in CAPABILITIES.values() for ep in c.endpoints
    )
    assert not missing, "Misspelled or unserved endpoints:\n  " + "\n  ".join(missing)


@spec_assertion(
    requirement="R26", assertion="the endpoint matcher rejects a nonexistent path"
)
def test_the_endpoint_matcher_discriminates(route_paths):
    """Trap #9: a test that cannot fail is not a test. This proves the matcher above
    would actually reject a typo."""
    assert not _served("/definitely-not-a-route-xyz", route_paths)


@spec_assertion(
    requirement="R26",
    assertion="at least one capability declares endpoints, so the check has work",
)
def test_the_check_is_not_vacuous():
    """If every capability declared no endpoints, the main test would pass over an
    empty loop and prove nothing."""
    assert any(c.endpoints for c in CAPABILITIES.values())
