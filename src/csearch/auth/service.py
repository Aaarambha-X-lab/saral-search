"""Issuing and verifying API keys.

The one place a credential becomes a Principal. Everything downstream depends on
Principal and never touches a key, which is what will let OIDC (item 1b) arrive
without changing a single endpoint.
"""

from datetime import UTC, datetime

from csearch.auth.credentials import (
    MalformedKeyError,
    generate_key,
    verify_secret,
)
from csearch.auth.model import ApiKey, Principal, Scope


class AuthenticationError(Exception):
    """The credential is missing, malformed, unknown, wrong, expired or revoked.

    ONE type for all of those, deliberately. Distinguishing them to the caller
    would let an attacker enumerate valid key_ids: "unknown key" and "wrong
    secret" arriving as different responses is a discovery oracle.

    `reason` is for OUR logs, never for the response body.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class AuthorizationError(Exception):
    """The credential is genuine; the permission is not.

    Separate from AuthenticationError because the distinction is real and
    actionable: 401 means "your credential is bad", 403 means "your credential
    is fine but cannot do this". Collapsing them sends a customer to rotate a
    key that was never the problem.
    """


class AuthService:
    """Issue, verify and revoke keys."""

    def __init__(self, store, now=None) -> None:
        self._store = store
        # Injected so expiry is testable without freezing the system clock --
        # the same arrangement PageStage uses for schedules.
        self._now = now or (lambda: datetime.now(UTC))

    def issue(
        self,
        tenant_id: str,
        scopes: list[Scope],
        sites: list[str] | None = None,
        label: str = "",
        expires_at: datetime | None = None,
        actor=None,
    ) -> tuple[ApiKey, str]:
        """Mint a key. Returns the record AND the plaintext, once.

        The caller must show the plaintext to a human immediately and then
        forget it. It is not recoverable: only the hash is stored.
        """
        generated = generate_key()
        key = ApiKey(
            key_id=generated.key_id,
            key_hash=generated.key_hash,
            tenant_id=tenant_id,
            sites=list(sites or []),
            scopes=list(scopes),
            label=label,
            created_at=self._now(),
            expires_at=expires_at,
        )
        self._store.put(key, actor=actor)
        return key, generated.secret_value

    def authenticate(self, credential: str | None) -> Principal:
        """Credential in, Principal out. Raises AuthenticationError otherwise.

        Every failure path raises the SAME exception with no detail reaching the
        caller, so "no such key" and "wrong secret" are indistinguishable from
        outside.
        """
        if not credential:
            raise AuthenticationError("no credential presented")

        try:
            key_id, secret = self._parse(credential)
        except MalformedKeyError as exc:
            raise AuthenticationError(f"malformed credential: {exc}") from exc

        key = self._store.get(key_id)
        if key is None:
            raise AuthenticationError(f"no key with id {key_id!r}")

        # Constant-time inside verify_secret. Compared BEFORE the usability
        # check so that a revoked key and a wrong secret cost the same work --
        # returning early on revocation would make revoked ids detectable by
        # timing.
        secret_ok = verify_secret(secret, key.key_hash)
        usable = key.is_usable_at(self._now())
        if not secret_ok:
            raise AuthenticationError(f"bad secret for key {key_id!r}")
        if not usable:
            raise AuthenticationError(f"key {key_id!r} is expired or revoked")

        self._store.touch(key_id, self._now())
        return Principal(
            tenant_id=key.tenant_id,
            sites=list(key.sites),
            scopes=list(key.scopes),
            key_id=key.key_id,
        )

    def revoke(self, key_id: str, actor=None) -> bool:
        return self._store.revoke(key_id, self._now(), actor=actor)

    @staticmethod
    def _parse(credential: str) -> tuple[str, str]:
        from csearch.auth.credentials import parse_key

        return parse_key(credential)


def bearer_token(header_value: str | None) -> str | None:
    """Pull the credential out of an `Authorization: Bearer ...` header.

    Case-insensitive on the scheme, because RFC 7235 says the scheme is
    case-insensitive and clients genuinely differ. Returns None rather than
    raising: "no credential" is the caller's 401 to produce, not a parse error.
    """
    if not header_value:
        return None
    scheme, _, token = header_value.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def require(principal: Principal, scope: Scope, site_id: str | None = None) -> None:
    """Authorise, or raise AuthorizationError.

    Site is checked here rather than being filtered silently: a request for a
    site the key may not touch is a 403, NOT an empty result set. An empty
    result looks like "no products matched" and would send a customer debugging
    their catalogue instead of their credential.
    """
    if not principal.allows(scope):
        raise AuthorizationError(
            f"this key does not carry the {scope.value!r} scope"
        )
    if site_id is not None and not principal.allows_site(site_id):
        raise AuthorizationError(f"this key may not act on site {site_id!r}")
