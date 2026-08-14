"""Solr credentials reach the HTTP client.

Solr ships with no authentication: anything reaching :8983 can read every
tenant's catalogue and delete every collection. These tests are about the
adapter carrying credentials when it has them -- turning enforcement ON is
ops/bin/enable-solr-auth.sh, which is a deployment step, not a code path.
"""

from csearch.index.solr import SolrAdapter


def test_credentials_are_attached_when_supplied():
    adapter = SolrAdapter("http://localhost:8983/solr", user="csearch", password="s3cret")
    assert adapter.authenticated
    assert adapter._client.auth is not None


def test_no_credentials_means_no_auth_header():
    """A dev machine runs Solr without auth. Requiring credentials there would
    make every contributor configure a password to run the tests."""
    adapter = SolrAdapter("http://localhost:8983/solr")
    assert not adapter.authenticated
    assert adapter._client.auth is None


def test_a_HALF_configured_credential_is_treated_as_absent():
    """A username with no password is a misconfiguration, not a credential.
    Sending `("csearch", None)` would make httpx raise deep inside the first
    query -- a 500 on a shopper's search, blamed on Solr."""
    assert not SolrAdapter("http://x/solr", user="csearch").authenticated
    assert not SolrAdapter("http://x/solr", password="s3cret").authenticated


def test_the_settings_carry_solr_credentials(monkeypatch):
    from csearch.api.config import Settings

    monkeypatch.setenv("CSEARCH_SOLR_USER", "csearch")
    monkeypatch.setenv("CSEARCH_SOLR_PASSWORD", "s3cret")
    settings = Settings()
    assert settings.solr_user == "csearch" and settings.solr_password == "s3cret"


def test_empty_env_vars_are_treated_as_unset(monkeypatch):
    """An empty string in a .env is how a half-finished rotation looks, and it
    must not produce a credential of ("", "")."""
    from csearch.api.config import Settings

    monkeypatch.setenv("CSEARCH_SOLR_USER", "")
    monkeypatch.setenv("CSEARCH_SOLR_PASSWORD", "")
    settings = Settings()
    assert settings.solr_user is None and settings.solr_password is None
