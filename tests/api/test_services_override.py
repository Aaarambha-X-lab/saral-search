"""The test fixture's Services override must actually take effect.

When the process-wide Services moved from api/app.py into api/deps.py -- so the
mounted workbench could share one engine and one ONNX session -- the fixture in
tests/api/conftest.py went on assigning `app_module._services`, an attribute
nothing read any more.

Every API test stayed green, because the ambient Services was built from the
same dev defaults the fixture asked for. So the suite was not exercising the
fixture's configuration at all: point it at a different collection and the tests
would still have queried the old one, and nothing would have said so.

These tests use a DELIBERATELY WRONG value, because an override that is a no-op
and an override that works are indistinguishable when both produce the right
answer.
"""

from csearch.api import deps
from csearch.api.config import Settings
from csearch.api.deps import Services


def test_the_override_is_what_the_app_sees():
    """The `services` fixture is not used here on purpose -- this test is ABOUT
    the mechanism that fixture depends on."""
    from csearch.api.app import services as app_services

    sentinel = Services(Settings(collection="a-collection-that-does-not-exist"))
    deps.set_services(sentinel)
    try:
        assert app_services() is sentinel
        assert app_services().settings.collection == "a-collection-that-does-not-exist"
    finally:
        deps.reset_services()


def test_the_workbench_sees_the_same_override():
    """One process, one Services. If the workbench built its own, a test could
    configure the API and leave the admin screens pointed elsewhere."""
    from csearch.workbench.services import services as workbench_services

    sentinel = Services(Settings(collection="a-collection-that-does-not-exist"))
    deps.set_services(sentinel)
    try:
        assert workbench_services() is sentinel
    finally:
        deps.reset_services()


def test_reset_restores_environment_defaults():
    """A leaked override would make every later test in the session run against
    a collection that does not exist -- a failure whose cause is in a different
    file."""
    sentinel = Services(Settings(collection="a-collection-that-does-not-exist"))
    deps.set_services(sentinel)
    deps.reset_services()
    assert deps.get_services() is not sentinel
    assert deps.get_services().settings.collection == Settings().collection
