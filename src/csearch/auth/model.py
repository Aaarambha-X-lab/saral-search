import enum
from datetime import datetime

from pydantic import BaseModel, Field, model_validator


class Scope(enum.StrEnum):
    """What a key may do.

    Two, deliberately. The storefront key is the most exposed credential in the
    system -- it lives in an application that talks to the public internet -- and
    it must not be able to rewrite merchandising or reindex the catalogue.

    A StrEnum so a scope round-trips through JSONB as its own name rather than
    as an integer nobody can read in a database row.
    """

    SEARCH = "search"
    ADMIN = "admin"


class ApiKey(BaseModel):
    """A machine credential, stored as a HASH.

    The plaintext exists exactly once, at creation, and is never persisted. A
    system that can re-display a key is a system where anyone with database
    access has every key.
    """

    key_id: str = Field(min_length=8)
    key_hash: str = Field(min_length=16)
    tenant_id: str = Field(min_length=1)
    # Empty means EVERY site in the tenant -- what a single-site deployment
    # wants without ceremony. A named list is a restriction.
    sites: list[str] = Field(default_factory=list)
    scopes: list[Scope] = Field(min_length=1)
    label: str = ""
    created_at: datetime
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    # Best-effort, for answering "is this key still in use?" before rotating it.
    last_used_at: datetime | None = None

    @model_validator(mode="after")
    def _must_grant_something(self) -> "ApiKey":
        if not self.scopes:
            raise ValueError(
                "a key with no scopes can do nothing but looks configured; "
                f"give it at least one of: {', '.join(s.value for s in Scope)}"
            )
        return self

    def is_usable_at(self, when: datetime) -> bool:
        """Revocation is checked before expiry, though either alone is
        disqualifying -- the order only affects which reason an operator sees
        first when debugging."""
        if self.revoked_at is not None:
            return False
        if self.expires_at is not None and when >= self.expires_at:
            return False
        return True

    def allows(self, scope: Scope) -> bool:
        """Exactly what was written on the key.

        ADMIN does NOT imply SEARCH. An implied scope is a grant nobody
        reviewed, and "admin implies everything" is how a key quietly ends up
        with more access than its label claims. A key that needs both carries
        both.
        """
        return scope in self.scopes

    def allows_site(self, site_id: str) -> bool:
        return not self.sites or site_id in self.sites


class Principal(BaseModel):
    """Who is making this request, as the rest of the system should see it.

    The API depends on THIS, never on the key. It keeps the endpoints free of
    credential handling, and it is the seam where OIDC (item 1b) will arrive:
    a human's token will produce a Principal too, and nothing downstream will
    change.
    """

    tenant_id: str
    sites: list[str] = Field(default_factory=list)
    scopes: list[Scope]
    key_id: str | None = None

    def allows(self, scope: Scope) -> bool:
        return scope in self.scopes

    def allows_site(self, site_id: str) -> bool:
        return not self.sites or site_id in self.sites
