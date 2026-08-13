"""Issuing, verifying and revoking keys, against a real database."""

from datetime import UTC, datetime, timedelta

import pytest

from csearch.auth.model import Scope
from csearch.auth.schema import api_keys  # noqa: F401 -- registers the table
from csearch.auth.service import (
    AuthenticationError,
    AuthorizationError,
    AuthService,
    bearer_token,
    require,
)
from csearch.auth.store import PostgresApiKeyStore

pytestmark = pytest.mark.live

NOW = datetime(2026, 8, 13, 12, 0, tzinfo=UTC)


@pytest.fixture()
def svc(db) -> AuthService:
    return AuthService(PostgresApiKeyStore(db), now=lambda: NOW)


def test_an_issued_key_authenticates(svc):
    _, secret = svc.issue("acme", [Scope.SEARCH])
    principal = svc.authenticate(secret)
    assert principal.tenant_id == "acme"
    assert principal.allows(Scope.SEARCH)


def test_the_plaintext_is_returned_once_and_never_stored(svc):
    """A store that could re-display a key is one where database access yields
    every key."""
    key, secret = svc.issue("acme", [Scope.SEARCH])
    assert secret not in key.key_hash
    assert key.key_hash != secret


def test_a_wrong_secret_is_refused(svc):
    _, secret = svc.issue("acme", [Scope.SEARCH])
    with pytest.raises(AuthenticationError):
        svc.authenticate(secret + "tampered")


def test_an_unknown_key_and_a_wrong_secret_are_INDISTINGUISHABLE(svc):
    """Different responses would be a discovery oracle: an attacker could
    enumerate which key_ids exist by watching which error came back."""
    _, secret = svc.issue("acme", [Scope.SEARCH])

    with pytest.raises(AuthenticationError) as wrong_secret:
        svc.authenticate(secret + "x")
    with pytest.raises(AuthenticationError) as unknown:
        svc.authenticate("sk_live_ffffffffffff_" + "z" * 43)

    assert type(wrong_secret.value) is type(unknown.value)


@pytest.mark.parametrize("bad", [None, "", "garbage", "sk_live_nope", "Bearer x"])
def test_missing_or_malformed_credentials_are_refused(svc, bad):
    with pytest.raises(AuthenticationError):
        svc.authenticate(bad)


def test_a_revoked_key_stops_working(svc):
    key, secret = svc.issue("acme", [Scope.SEARCH])
    assert svc.authenticate(secret)
    assert svc.revoke(key.key_id) is True
    with pytest.raises(AuthenticationError):
        svc.authenticate(secret)


def test_revoking_twice_reports_that_nothing_was_live(svc):
    """So an operator can tell 'revoked it' from 'there was nothing to revoke'."""
    key, _ = svc.issue("acme", [Scope.SEARCH])
    assert svc.revoke(key.key_id) is True
    assert svc.revoke(key.key_id) is False


def test_revocation_keeps_the_row_for_the_audit(svc, db):
    """A deleted key leaves no evidence it ever existed -- which is exactly what
    an audit needs -- and frees the id for reuse."""
    key, _ = svc.issue("acme", [Scope.SEARCH])
    svc.revoke(key.key_id)
    assert PostgresApiKeyStore(db).get(key.key_id) is not None


def test_an_expired_key_stops_working(svc):
    _, secret = svc.issue(
        "acme", [Scope.SEARCH], expires_at=NOW - timedelta(seconds=1)
    )
    with pytest.raises(AuthenticationError):
        svc.authenticate(secret)


def test_a_key_expiring_in_the_future_still_works(svc):
    _, secret = svc.issue("acme", [Scope.SEARCH], expires_at=NOW + timedelta(days=1))
    assert svc.authenticate(secret).tenant_id == "acme"


def test_the_principal_carries_the_keys_tenant_NOT_a_requested_one(svc):
    """The whole point. Tenancy comes from the credential and there is no input
    that can change it."""
    _, secret = svc.issue("globex", [Scope.SEARCH])
    assert svc.authenticate(secret).tenant_id == "globex"


def test_two_tenants_keys_do_not_cross(svc):
    _, acme = svc.issue("acme", [Scope.SEARCH])
    _, globex = svc.issue("globex", [Scope.SEARCH])
    assert svc.authenticate(acme).tenant_id == "acme"
    assert svc.authenticate(globex).tenant_id == "globex"


def test_last_used_is_recorded(svc, db):
    key, secret = svc.issue("acme", [Scope.SEARCH])
    assert PostgresApiKeyStore(db).get(key.key_id).last_used_at is None
    svc.authenticate(secret)
    assert PostgresApiKeyStore(db).get(key.key_id).last_used_at is not None


def test_listing_includes_revoked_keys(svc, db):
    """An operator auditing access needs to see keys that WERE live."""
    key, _ = svc.issue("acme", [Scope.SEARCH], label="old")
    svc.revoke(key.key_id)
    svc.issue("acme", [Scope.ADMIN], label="new")
    labels = {k.label for k in PostgresApiKeyStore(db).list_for_tenant("acme")}
    assert labels == {"old", "new"}


# --- authorisation -----------------------------------------------------------


def test_a_search_key_cannot_administer(svc):
    """The storefront key is the most exposed credential in the system and must
    not be able to rewrite merchandising."""
    _, secret = svc.issue("acme", [Scope.SEARCH])
    principal = svc.authenticate(secret)
    require(principal, Scope.SEARCH)
    with pytest.raises(AuthorizationError):
        require(principal, Scope.ADMIN)


def test_a_site_outside_the_key_is_403_not_an_empty_result(svc):
    """An empty result reads as 'no products matched' and sends a customer to
    debug their catalogue instead of their credential."""
    _, secret = svc.issue("acme", [Scope.SEARCH], sites=["US"])
    principal = svc.authenticate(secret)
    require(principal, Scope.SEARCH, site_id="US")
    with pytest.raises(AuthorizationError):
        require(principal, Scope.SEARCH, site_id="MX")


def test_a_key_with_no_sites_may_act_on_any(svc):
    _, secret = svc.issue("acme", [Scope.SEARCH])
    require(svc.authenticate(secret), Scope.SEARCH, site_id="anything")


# --- header parsing ----------------------------------------------------------


@pytest.mark.parametrize(
    "header,expected",
    [
        ("Bearer abc", "abc"),
        ("bearer abc", "abc"),  # RFC 7235: the scheme is case-insensitive
        ("BEARER abc", "abc"),
        ("Bearer  abc  ", "abc"),
        (None, None),
        ("", None),
        ("abc", None),  # no scheme
        ("Basic abc", None),  # wrong scheme
        ("Bearer", None),
        ("Bearer   ", None),
    ],
)
def test_bearer_parsing(header, expected):
    assert bearer_token(header) == expected
