"""Generating, parsing and hashing API keys.

Pure functions with no I/O, so the security properties can be tested without a
database and reasoned about without reading the store.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass

# Recognisable on sight, in a log line, a git diff or a screenshot. Leaking a
# credential is eventually inevitable; being greppable is what lets a secret
# scanner catch it before someone else does.
PREFIX = "sk_live_"

# key_id is HEX, not base64url, and that is load-bearing. The separator is `_`,
# and base64url's alphabet CONTAINS `_` -- so a base64url key_id made the
# credential ambiguous to split, and roughly one key in twelve failed to
# authenticate at random depending on where the underscores happened to fall.
# Hex cannot contain the separator, so splitting on the FIRST `_` is exact.
_KEY_ID_BYTES = 6   # 12 hex chars
_SECRET_BYTES = 32  # 256 bits -- see the KDF argument below


class MalformedKeyError(ValueError):
    """The credential is not shaped like one of ours.

    A distinct type, and raised rather than shrugged off: a parser that returned
    a partial result would turn a malformed credential into a lookup for some
    other key.
    """


@dataclass(frozen=True)
class GeneratedKey:
    """What key creation returns.

    `secret_value` is the ONLY time the full credential exists. It is shown once
    and never stored -- only `key_hash` is persisted.
    """

    key_id: str
    key_hash: str
    secret_value: str


def hash_secret(secret: str) -> str:
    """SHA-256. Deliberately NOT bcrypt or argon2.

    An API key is 256 bits of random, not a human password. The slow-KDF
    argument does not apply: stretching exists because a password carries
    perhaps 30 bits of entropy and is guessable, whereas a 256-bit random secret
    cannot be brute-forced however fast the hash runs.

    Using bcrypt here would be actively harmful. It is deliberately ~100 ms and
    this runs on EVERY search request, so it would multiply p50 latency roughly
    fifty-fold -- against a pipeline currently answering in ~159 ms -- while
    adding no security at all.

    ⚠️ This reasoning is specific to high-entropy machine credentials. If a
    PASSWORD is ever stored anywhere in this system, it does not transfer.
    """
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def verify_secret(candidate: str, expected_hash: str) -> bool:
    """Constant-time comparison.

    `==` on hex digests leaks, through timing, how many leading characters
    matched -- which is enough to reconstruct a hash byte by byte given enough
    requests.
    """
    return hmac.compare_digest(hash_secret(candidate), expected_hash)


def generate_key() -> GeneratedKey:
    """Mint a credential: `sk_live_<key_id>_<secret>`.

    The key_id is PUBLIC and indexed, so verification is one row read. Without
    it, verification would have to hash the candidate against every stored key
    -- O(keys) per request, and a timing signal that reveals how many keys
    exist.
    """
    key_id = secrets.token_hex(_KEY_ID_BYTES)
    secret = secrets.token_urlsafe(_SECRET_BYTES)
    return GeneratedKey(
        key_id=key_id,
        key_hash=hash_secret(secret),
        secret_value=f"{PREFIX}{key_id}_{secret}",
    )


def parse_key(credential: str) -> tuple[str, str]:
    """Split a credential into (key_id, secret). Raises on anything else.

    Splits on the FIRST underscore, which is exact because key_id is hex and
    therefore cannot contain one. The secret is base64url and freely may.

    This was originally the other way round -- a base64url key_id split from the
    right -- and it silently mis-split whenever an underscore landed near the end
    of the secret, so roughly one key in twelve failed to authenticate at random.
    Neither direction is safe unless one side is guaranteed separator-free.
    """
    if not isinstance(credential, str) or not credential.startswith(PREFIX):
        raise MalformedKeyError("credential does not carry the expected prefix")

    body = credential[len(PREFIX) :]
    key_id, sep, secret = body.partition("_")
    if not sep or not key_id or not secret:
        raise MalformedKeyError("credential is not <key_id>_<secret>")
    return key_id, secret
