"""The artifact is written by a pytest hook, which cannot be unit-tested from inside
the same session. So this drives a REAL nested pytest run and asserts the file on
disk.

Same reasoning as trap #10: a Django test client that bypassed the ASGI mount passed
29 view tests and 404'd on every click in a browser. Testing the hook by calling it
directly would prove nothing about whether pytest calls it.

🔴 The probe gets its OWN conftest.py re-exporting ours. pytest collects conftest.py
from the test file's directory upwards to rootdir, so a probe in tmp_path never sees
tests/conftest.py -- and the run would silently lack both the `observations` fixture
and the session hooks. Found by running this before writing the hooks.
"""

import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Re-export the repo's wiring into the probe directory. `import *` brings the
# fixtures AND the pytest_* hooks into this module's namespace, and pytest inspects
# a conftest module's namespace for both.
PROBE_CONFTEST = "from tests.conftest import *  # noqa: F401,F403\n"


def _run(probe_dir, out_path):
    (probe_dir / "conftest.py").write_text(PROBE_CONFTEST)
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(probe_dir),
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        capture_output=True,
        text=True,
        cwd=REPO,
        env={**os.environ, "CSEARCH_EVIDENCE_PATH": str(out_path)},
    )


def test_a_real_pytest_run_writes_the_evidence_artifact(tmp_path):
    (tmp_path / "test_sample.py").write_text(
        "from tests.evidence import spec_assertion\n"
        "\n"
        "@spec_assertion(requirement='R00', assertion='two plus two')\n"
        "def test_arith(observations):\n"
        "    observations['sum'] = 2 + 2\n"
        "    assert 2 + 2 == 4\n"
    )
    out = tmp_path / "evidence.json"

    result = _run(tmp_path, out)

    assert result.returncode == 0, result.stdout + result.stderr
    assert out.exists(), f"artifact not written. stdout:\n{result.stdout}"

    doc = json.loads(out.read_text())
    assert len(doc["assertions"]) == 1
    entry = doc["assertions"][0]
    assert entry["requirement"] == "R00"
    assert entry["status"] == "passed"
    # The observed value survived the hook round trip. Without this assertion the
    # test passes with an empty evidence dict -- the exact failure mode.
    assert entry["evidence"] == {"sum": 4}
    assert doc["git_sha"]


def test_a_failing_test_is_recorded_as_failed_not_omitted(tmp_path):
    """An artifact that silently drops failures is worse than no artifact."""
    (tmp_path / "test_bad.py").write_text(
        "from tests.evidence import spec_assertion\n"
        "\n"
        "@spec_assertion(requirement='R00', assertion='deliberately false')\n"
        "def test_fails(observations):\n"
        "    observations['got'] = 3\n"
        "    assert 3 == 4\n"
    )
    out = tmp_path / "evidence.json"

    _run(tmp_path, out)

    doc = json.loads(out.read_text())
    assert doc["assertions"][0]["status"] == "failed"
    assert doc["assertions"][0]["evidence"] == {"got": 3}


def test_an_undecorated_test_produces_no_evidence_row(tmp_path):
    """Only decorated tests are evidence. Otherwise the artifact becomes a second,
    noisier copy of the pass count."""
    (tmp_path / "test_plain.py").write_text("def test_plain():\n    assert True\n")
    out = tmp_path / "evidence.json"

    _run(tmp_path, out)

    assert not out.exists()
