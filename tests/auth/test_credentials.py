"""Key generation, parsing and hashing.

Pure functions, so these need no database. The security properties they encode
are the ones worth stating as tests rather than as comments.
"""

from datetime import UTC, datetime, timedelta

import pytest

from csearch.auth.credentials import (
    MalformedKeyError,
    generate_key,
    hash_secret,
    parse_key,
    verify_secret,
)
from csearch.auth.model import ApiKey, Scope


def test_a_generated_key_carries_a_recognisable_prefix():
    """Leaking a credential is inevitable; being greppable is the mitigation.
    A secret scanner can only catch what it can recognise."""
    key = generate_key()
    assert key.secret_value.startswith("sk_live_")


def test_the_key_id_is_recoverable_from_the_credential():
    """Verification must be ONE indexed row read. Without a public id it would
    have to hash the candidate against every stored key -- O(keys) per request,
    and a timing signal."""
    key = generate_key()
    assert parse_key(key.secret_value)[0] == key.key_id


def test_two_generated_keys_never_collide():
    keys = {generate_key().secret_value for _ in range(200)}
    assert len(keys) == 200


def test_the_secret_carries_at_least_256_bits():
    """A 256-bit random key cannot be brute-forced, which is the entire argument
    for using a fast hash instead of a slow KDF (spec D3). If this shrinks, that
    argument stops holding and bcrypt becomes necessary."""
    _, secret = parse_key(generate_key().secret_value)
    # base64url without padding: 43 chars carries 258 bits.
    assert len(secret) >= 43


def test_the_stored_hash_is_not_the_secret():
    """Stating the obvious as a test, because the failure is catastrophic and
    silent: a store that kept the plaintext would pass every other test here."""
    key = generate_key()
    _, secret = parse_key(key.secret_value)
    assert key.key_hash != secret
    assert secret not in key.key_hash


def test_hashing_is_deterministic_so_verification_works():
    assert hash_secret("abc") == hash_secret("abc")
    assert hash_secret("abc") != hash_secret("abd")


def test_verify_accepts_the_right_secret_and_rejects_a_wrong_one():
    key = generate_key()
    _, secret = parse_key(key.secret_value)
    assert verify_secret(secret, key.key_hash)
    assert not verify_secret(secret + "x", key.key_hash)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "not-a-key",
        "sk_live_",
        "sk_live_onlyid",
        "Bearer sk_live_a_b",
        "sk_test_abc_def",  # wrong environment prefix
    ],
)
def test_malformed_credentials_are_refused_rather_than_guessed(bad):
    """A parser that shrugged and returned a partial result would turn a
    malformed credential into a lookup for some other key."""
    with pytest.raises(MalformedKeyError):
        parse_key(bad)


# --- the model's own rules ---------------------------------------------------


def _key(**over) -> ApiKey:
    fields = dict(
        key_id="abc123def456",
        key_hash=hash_secret("s"),
        tenant_id="acme",
        sites=[],
        scopes=[Scope.SEARCH],
        label="test",
        created_at=datetime(2026, 8, 13, tzinfo=UTC),
    )
    fields.update(over)
    return ApiKey(**fields)


NOW = datetime(2026, 8, 13, 12, 0, tzinfo=UTC)


def test_a_live_key_is_usable():
    assert _key().is_usable_at(NOW)


def test_a_revoked_key_is_not():
    assert not _key(revoked_at=NOW - timedelta(days=1)).is_usable_at(NOW)


def test_an_expired_key_is_not():
    assert not _key(expires_at=NOW - timedelta(seconds=1)).is_usable_at(NOW)


def test_a_key_with_no_expiry_does_not_expire():
    assert _key(expires_at=None).is_usable_at(NOW + timedelta(days=3650))


def test_a_key_expiring_later_is_still_usable():
    assert _key(expires_at=NOW + timedelta(days=1)).is_usable_at(NOW)


def test_a_key_with_no_scopes_is_refused_at_construction():
    """A scopeless key can do nothing but looks configured -- the same failure
    as a boost of factor 1.0."""
    with pytest.raises(ValueError):
        _key(scopes=[])


def test_scope_checks_are_explicit():
    assert _key(scopes=[Scope.SEARCH]).allows(Scope.SEARCH)
    assert not _key(scopes=[Scope.SEARCH]).allows(Scope.ADMIN)
    assert _key(scopes=[Scope.ADMIN]).allows(Scope.ADMIN)


def test_admin_does_NOT_silently_imply_search():
    """Deliberate: a key's grants are exactly what was written on it. An implied
    scope is a grant nobody reviewed, and 'admin implies everything' is how a
    key ends up with more access than its label claims."""
    assert not _key(scopes=[Scope.ADMIN]).allows(Scope.SEARCH)


def test_an_empty_site_list_means_every_site():
    """What a single-site deployment wants, without ceremony."""
    assert _key(sites=[]).allows_site("US")
    assert _key(sites=[]).allows_site("anything")


def test_a_named_site_list_is_a_restriction():
    assert _key(sites=["US"]).allows_site("US")
    assert not _key(sites=["US"]).allows_site("MX")


def test_a_secret_containing_UNDERSCORES_still_parses():
    """A real bug, found in development, that only appeared ~1 key in 12.

    The secret is base64url, whose alphabet includes `_`. The parser originally
    split on the LAST underscore, so a secret ending in something like
    "...M__KE" put the split in the wrong place and the key failed to
    authenticate -- at random, for some keys and not others, with a 401 that
    looked like a bad credential.

    Constructed deliberately rather than left to chance, because a generated
    fixture reproduces it only sometimes -- and a test that fails one run in
    twelve gets rerun until it passes.
    """
    key_id = "a1b2c3d4e5f6"
    secret = "PUkfPHqyD84OQsM1foId3FG9xNsyArMw-F0zn0M__KE"
    parsed_id, parsed_secret = parse_key(f"sk_live_{key_id}_{secret}")
    assert parsed_id == key_id
    assert parsed_secret == secret


def test_the_generated_key_id_can_never_contain_the_separator():
    """The property the parser depends on. If key_id ever goes back to
    base64url, this fails here rather than intermittently in production."""
    for _ in range(200):
        assert "_" not in generate_key().key_id


def test_a_generated_key_round_trips_through_the_parser():
    """Generation and parsing must agree. They did not, once."""
    for _ in range(200):
        key = generate_key()
        parsed_id, parsed_secret = parse_key(key.secret_value)
        assert parsed_id == key.key_id
        assert verify_secret(parsed_secret, key.key_hash)
