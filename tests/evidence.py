"""Test-evidence capture.

The artifact this produces answers a question a pass count cannot: WHAT was
observed. `1188 passed` is not evidence that reranking reorders results; a recorded
before-and-after order is.

The pure half lives here and the pytest hooks live in conftest.py. That split is
deliberate: this module is importable and directly testable, and the hooks then
contain no logic to get wrong.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

F = TypeVar("F", bound=Callable[..., Any])


@dataclass(frozen=True)
class SpecAssertion:
    """What a test claims to prove, in the spec's vocabulary."""

    requirement: str
    capability: str | None
    assertion: str


def spec_assertion(
    requirement: str, assertion: str, capability: str | None = None
) -> Callable[[F], F]:
    """Attach spec metadata to a test WITHOUT wrapping it.

    Wrapping would change the signature pytest introspects to decide which
    fixtures to inject, so this sets an attribute and returns the original
    function.
    """
    if not requirement or not str(requirement).strip():
        raise ValueError("spec_assertion requires a non-empty requirement id")
    if not assertion or not str(assertion).strip():
        raise ValueError("spec_assertion requires a non-empty assertion")

    def decorate(fn: F) -> F:
        fn.__spec_assertion__ = SpecAssertion(  # type: ignore[attr-defined]
            requirement=requirement.strip(),
            capability=capability,
            assertion=assertion.strip(),
        )
        return fn

    return decorate


# nodeid -> observed values. Written by the `observations` fixture, which lives in
# tests/conftest.py -- NOT here. pytest discovers fixtures from conftest.py and
# registered plugins only, never from an arbitrary imported module, so a fixture
# defined here is invisible and every test requesting it errors with
# "fixture 'observations' not found". Found while implementing this file.
OBSERVED: dict[str, dict[str, Any]] = {}
# nodeid -> outcome, populated by the conftest report hook.
OUTCOMES: dict[str, str] = {}


def build_evidence_document(
    git_sha: str, timestamp: str, entries: list[dict[str, Any]]
) -> dict[str, Any]:
    """Assemble the artifact. Sorted by nodeid so two identical runs diff clean."""
    assertions = [
        {
            "nodeid": e["nodeid"],
            "requirement": e["meta"].requirement,
            "capability": e["meta"].capability,
            "assertion": e["meta"].assertion,
            "status": e["outcome"],
            "evidence": dict(sorted((e.get("observed") or {}).items())),
        }
        for e in sorted(entries, key=lambda e: e["nodeid"])
    ]
    return {"git_sha": git_sha, "timestamp": timestamp, "assertions": assertions}


def missing_requirements(declared: set[str], covered: set[str]) -> list[str]:
    """Requirement ids with no decorated test. Sorted, so the failure is stable."""
    return sorted(declared - covered)
