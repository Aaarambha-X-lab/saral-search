import enum
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator


class ActorKind(enum.StrEnum):
    """WHO made a change. Kept as a kind plus an id, not one free-text string,
    so "every change made by API keys last week" is a query rather than a
    substring search."""

    API_KEY = "api_key"
    WORKBENCH = "workbench"
    # Ingestion, migrations, scheduled jobs. A real category, but one that must
    # be stated rather than used as a dumping ground for "we did not thread the
    # actor through here" -- see Actor.system().
    SYSTEM = "system"


class Action(enum.StrEnum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    REVOKE = "revoke"


class Actor(BaseModel):
    """The identity behind a change.

    There is deliberately NO default. An audit entry whose actor is unknown
    answers none of the questions an audit exists to answer, and a default would
    make "we could not determine who" indistinguishable from a real actor.
    """

    model_config = {"frozen": True}

    kind: ActorKind
    # The API key id, the Wagtail username, or the job name. Never a secret --
    # the audit log is read by more people than hold the credential.
    id: str = Field(min_length=1)

    @classmethod
    def api_key(cls, key_id: str) -> "Actor":
        return cls(kind=ActorKind.API_KEY, id=key_id)

    @classmethod
    def workbench(cls, username: str) -> "Actor":
        return cls(kind=ActorKind.WORKBENCH, id=username)

    @classmethod
    def system(cls, job: str) -> "Actor":
        """For genuinely un-attributable changes: ingestion, migrations, cron.

        The job name is required, so "system" alone can never be written. That
        is the point -- `system` is a category, not a way to avoid threading the
        real actor through.
        """
        return cls(kind=ActorKind.SYSTEM, id=job)

    def __str__(self) -> str:
        return f"{self.kind.value}:{self.id}"


class AuditEvent(BaseModel):
    """One recorded change.

    `before` and `after` are the whole payload, not a diff. Storing the diff
    would mean the log could only be read by something that understood how to
    apply it, and the first question after an incident is "what did it look like
    before?" -- which a diff answers only in combination with a state we may no
    longer have.
    """

    tenant_id: str = Field(min_length=1)
    actor_kind: ActorKind
    actor_id: str = Field(min_length=1)
    action: Action
    # What was touched: "page", "rule", "synonym_set", "api_key".
    object_type: str = Field(min_length=1)
    # Its identity within the tenant: a trigger key, a rule id, a set id.
    object_id: str = Field(min_length=1)
    at: datetime
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    # Free-text context, e.g. the site or the reason. Never a secret.
    note: str = ""

    @model_validator(mode="after")
    def _must_record_something(self) -> "AuditEvent":
        """A CREATE with no `after`, or a DELETE with no `before`, records that
        something happened while losing what it was -- which is the half of the
        answer that matters."""
        if self.action in (Action.CREATE, Action.UPDATE) and self.after is None:
            raise ValueError(f"{self.action.value} must record the resulting state")
        if self.action is Action.DELETE and self.before is None:
            raise ValueError("delete must record what was removed")
        return self

    @classmethod
    def of(
        cls,
        actor: Actor,
        tenant_id: str,
        action: Action,
        object_type: str,
        object_id: str,
        at: datetime,
        before: dict | None = None,
        after: dict | None = None,
        note: str = "",
    ) -> "AuditEvent":
        return cls(
            tenant_id=tenant_id,
            actor_kind=actor.kind,
            actor_id=actor.id,
            action=action,
            object_type=object_type,
            object_id=object_id,
            at=at,
            before=before,
            after=after,
            note=note,
        )
