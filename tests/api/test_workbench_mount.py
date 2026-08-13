"""The workbench is mounted inside the FastAPI process (spec D3).

One process, one port, one systemd unit. These tests pin the claim that made
that possible: Starlette's Mount sets root_path, Django reads it as SCRIPT_NAME,
and reverse() therefore emits /workbench/... unaided.
"""

import pytest
from fastapi.testclient import TestClient

from csearch.api.app import create_app

# django_db, NOT the `db` fixture: tests/conftest.py defines its own `db` (a
# SQLAlchemy engine) which shadows pytest-django's. Wagtail's login page reads
# wagtail_site, so it needs database access.
pytestmark = pytest.mark.django_db


def _client(**kw) -> TestClient:
    return TestClient(create_app(), **kw)


def _authenticated_client(user) -> TestClient:
    """A TestClient carrying a real Django session for `user`.

    The session is built server-side rather than by POSTing the login form. A
    form login through the mount has to carry a CSRF token AND its cookie, and
    when that is got subtly wrong the response is the login page again -- which
    contains none of the strings this test looks for, so every negative
    assertion passes for the wrong reason. Building the session removes that
    failure mode entirely.
    """
    from importlib import import_module

    from django.conf import settings as django_settings
    from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY

    store = import_module(django_settings.SESSION_ENGINE).SessionStore()
    store[SESSION_KEY] = str(user.pk)
    store[BACKEND_SESSION_KEY] = "django.contrib.auth.backends.ModelBackend"
    store[HASH_SESSION_KEY] = user.get_session_auth_hash()
    store.save()

    client = _client()
    client.cookies.set(django_settings.SESSION_COOKIE_NAME, store.session_key)
    return client


def test_the_workbench_is_mounted_and_is_behind_a_login():
    """Not 404, and not 200 either. A 200 here would mean an authoring surface
    answering anonymously in the same process that serves the public API."""
    response = _client(follow_redirects=False).get("/workbench/")
    assert response.status_code in (301, 302, 403), response.status_code


def test_wagtails_login_page_renders():
    response = _client().get("/workbench/admin/login/")
    assert response.status_code == 200
    assert "csrfmiddlewaretoken" in response.text


def test_django_reverses_urls_under_the_MOUNT_PREFIX():
    """The load-bearing claim of the one-process design.

    Django derives its script prefix from the ASGI scope's root_path, which
    Starlette's Mount sets. If that ever stopped working, every link and form
    action in the admin would point at the FastAPI app instead -- a page that
    renders perfectly and whose every button 404s.

    Asserting on the FORM ACTION rather than merely on the string "/workbench"
    appearing somewhere: a static asset path would satisfy the weaker check
    without proving reverse() works at all.
    """
    body = _client().get("/workbench/admin/login/").text
    assert 'action="/workbench/admin/login/' in body or "action='/workbench/admin/login/" in body


def test_static_assets_are_served_from_under_the_mount():
    """Mounted BEFORE the Django app, because Starlette matches in declaration
    order and /workbench would otherwise swallow /workbench/static."""
    response = _client().get("/workbench/static/workbench/workbench.css")
    assert response.status_code == 200
    assert "--ink" in response.text


def test_the_mount_does_not_shadow_the_api():
    client = _client()
    assert client.get("/health").status_code == 200
    # The search console still answers at the root.
    assert client.get("/").status_code == 200


def test_the_api_still_requires_ITS_OWN_credential():
    """Adding Django sessions to the process must not have introduced an
    alternative way to be authenticated to the API.

    The workbench and the API authenticate DIFFERENTLY on purpose -- a session
    cookie for humans, a bearer key for machines -- and a Django login must not
    become an API credential by accident.
    """
    assert _client().get("/pages?site_id=US").status_code == 401


@pytest.mark.django_db(transaction=True)
def test_screen_links_and_form_actions_carry_the_MOUNT_PREFIX(django_user_model):
    """Green tests, dead buttons — this is the failure this test exists for.

    transaction=True is required, not incidental: TestClient runs the ASGI app in
    a SEPARATE THREAD, which gets its own database connection. Inside the default
    transaction-wrapped test that thread cannot see the session row this test
    writes, so the request arrives unauthenticated and lands on the login page.

    tests/workbench/test_views.py drives Django's test client, which talks to the
    URLconf DIRECTLY at "/inspector/". The real deployment serves everything
    under "/workbench/". So hard-coded paths in a template pass every view test
    and 404 on every click in the browser. That happened; it was found by driving
    a real browser, not by the suite.

    This test closes that gap by going through the MOUNT, which is the only way
    the prefix is exercised at all.
    """
    from csearch.workbench.models import WorkbenchProfile

    user = django_user_model.objects.create_user("mountuser", password="x", is_staff=True)
    WorkbenchProfile.objects.create(user=user, tenant="acme", sites=["US"])
    client = _authenticated_client(user)

    body = client.get("/workbench/inspector/").text
    # Guard against the whole test being vacuous: if the session did not take we
    # would be reading Wagtail's login page, which contains none of the strings
    # below and would make every negative assertion pass for the wrong reason.
    assert "Resolution Inspector" in body, "not logged in — this test proves nothing"
    assert "/workbench/tree/" in body, "tree link lost the mount prefix"
    assert "/workbench/editor/" in body, "editor link lost the mount prefix"
    # And nothing points at the un-prefixed path, which would 404.
    assert 'href="/tree/' not in body
    assert 'href="/inspector/' not in body

    editor = client.get("/workbench/editor/?nav_state=mens").text
    assert 'action="/workbench/editor/save/' in editor, "save action lost the mount prefix"
    assert 'action="/editor/save/' not in editor
