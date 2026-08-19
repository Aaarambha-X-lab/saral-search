"""The evidence harness is what every other functional test depends on, so it gets
tested first and directly. Its pure half lives in tests/evidence.py precisely so it
CAN be tested without driving pytest recursively."""

import pytest
from tests.evidence import (
    SpecAssertion,
    build_evidence_document,
    missing_requirements,
    spec_assertion,
)


def test_spec_assertion_attaches_metadata_to_the_function():
    @spec_assertion(requirement="R99", assertion="the sky is blue", capability="cms")
    def some_test():
        pass

    assert some_test.__spec_assertion__ == SpecAssertion(
        requirement="R99", capability="cms", assertion="the sky is blue"
    )


def test_spec_assertion_returns_the_original_function_unchanged():
    """A decorator that WRAPPED the function would break fixture injection: pytest
    reads the signature to decide which fixtures to pass."""

    def some_test(tmp_path):
        return tmp_path

    decorated = spec_assertion(requirement="R99", assertion="x")(some_test)
    assert decorated is some_test


def test_build_evidence_document_records_observed_values_not_just_status():
    doc = build_evidence_document(
        git_sha="abc1234",
        timestamp="2026-08-18T00:00:00Z",
        entries=[
            {
                "nodeid": "tests/x.py::test_y",
                "meta": SpecAssertion(
                    requirement="R12",
                    capability="rerank",
                    assertion="rerank trips under load",
                ),
                "outcome": "passed",
                "observed": {"latency_delta_ms": 154, "order": ["c", "a", "b"]},
            }
        ],
    )

    assert doc["git_sha"] == "abc1234"
    entry = doc["assertions"][0]
    assert entry["requirement"] == "R12"
    assert entry["capability"] == "rerank"
    assert entry["assertion"] == "rerank trips under load"
    assert entry["status"] == "passed"
    # The point of the artifact: the numbers, not the word "passed".
    assert entry["evidence"] == {"latency_delta_ms": 154, "order": ["c", "a", "b"]}


def test_build_evidence_document_is_deterministic_for_a_stable_diff():
    """Two identical runs must produce byte-identical JSON, or the artifact is
    useless in a diff and noisy in a commit."""
    entries = [
        {
            "nodeid": "b",
            "meta": SpecAssertion("R2", None, "b"),
            "outcome": "passed",
            "observed": {"z": 1, "a": 2},
        },
        {
            "nodeid": "a",
            "meta": SpecAssertion("R1", None, "a"),
            "outcome": "passed",
            "observed": {},
        },
    ]
    first = build_evidence_document("sha", "ts", entries)
    second = build_evidence_document("sha", "ts", list(reversed(entries)))
    assert first == second
    assert [e["nodeid"] for e in first["assertions"]] == ["a", "b"]


def test_observations_fixture_is_a_plain_dict_the_test_can_write_into(observations):
    observations["measured"] = 42
    assert observations == {"measured": 42}


def test_requirements_without_a_decorated_test_are_reported():
    """R35 says a requirement with no decorated test fails a coverage check. The
    check is a pure set difference, so it is tested as one."""
    assert missing_requirements(declared={"R1", "R2", "R3"}, covered={"R1", "R3"}) == [
        "R2"
    ]


@pytest.mark.parametrize("bad", ["", "  ", None])
def test_spec_assertion_rejects_an_empty_requirement_id(bad):
    """An empty id would produce an unattributable evidence row."""
    with pytest.raises(ValueError):
        spec_assertion(requirement=bad, assertion="x")


@pytest.mark.parametrize("bad", ["", "   "])
def test_spec_assertion_rejects_an_empty_assertion(bad):
    """A row with no prose says nothing to an auditor."""
    with pytest.raises(ValueError):
        spec_assertion(requirement="R1", assertion=bad)
