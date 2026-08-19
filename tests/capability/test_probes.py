"""Runtime probes must EXECUTE, not stat."""

import pathlib

import pytest
from tests.evidence import spec_assertion

from csearch.capability.probes import probe_model_dir, probe_pepper


@spec_assertion(
    requirement="R11",
    assertion="a probe EXECUTES the model rather than stat-ing the file",
)
def test_a_zero_byte_model_fails_the_probe(tmp_path, observations):
    """🔴 api/deps.py:126 today does `(model_dir / "model.onnx").exists()` -- a stat.
    A zero-byte file passes that. The repo has already paid for the difference: a
    2-element vector fixture hid a 414 on every semantic query behind 77 green
    tests."""
    (tmp_path / "model.onnx").write_bytes(b"")
    result = probe_model_dir(tmp_path)
    observations["ok"] = result.ok
    observations["detail"] = result.detail
    assert result.ok is False
    assert "failed to load" in result.detail


@spec_assertion(requirement="R11", assertion="an absent model directory fails")
def test_an_absent_directory_fails(tmp_path):
    result = probe_model_dir(tmp_path / "nope")
    assert result.ok is False
    assert "not found" in result.detail.lower()


@spec_assertion(requirement="R11", assertion="the real shipped model passes the probe")
def test_the_real_model_passes(observations):
    """Without this the probe could be returning ok=False for EVERYTHING and the
    negative tests above would still pass -- trap #9."""
    real = pathlib.Path("models/multilingual-e5-small-onnx")
    if not (real / "model.onnx").exists():
        pytest.skip("model not fetched; run ./ops/bin/fetch-models.sh")
    result = probe_model_dir(real)
    observations["detail"] = result.detail
    assert result.ok is True
    assert "inputs=" in result.detail


@spec_assertion(requirement="R11", assertion="an unset pepper fails the probe")
def test_unset_pepper_fails():
    assert probe_pepper("").ok is False
    assert probe_pepper(None).ok is False


@spec_assertion(
    requirement="R11", assertion="a set pepper passes, and is never echoed"
)
def test_a_set_pepper_passes_without_leaking_it():
    """The detail string reaches GET /capabilities for an admin. Echoing the pepper
    would put a secret in an API response and in every log that carries it."""
    result = probe_pepper("s3cr3t-value")
    assert result.ok is True
    assert "s3cr3t" not in result.detail
