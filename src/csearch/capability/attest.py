"""GET /architecture — a machine-readable attestation, not a dashboard.

The claim is narrow and checkable: this is what the running process is composed of
RIGHT NOW. Everything is read from the live objects rather than described, for the
same reason capability/contract.py executes the mapper instead of documenting it.

⚠️ It states what it does NOT know. An attestation that invents a green test result
is worse than no attestation.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
from typing import Any

# NOTE there is no git_commit() here. Reading it means shelling out, and
# tests/capability/test_no_dynamic_lookup.py forbids `subprocess` across this whole
# package -- a rule worth more as an ABSOLUTE than with an exemption carved out for
# one convenience. The composition root passes the commit in; it is allowed to know
# about the environment, and this module is not.


def model_provenance(model_dir: pathlib.Path) -> dict[str, Any]:
    """Name, size and SHA-256 of the ONNX graph, plus its execution provider.

    Hashing a ~130MB file is not free, so callers cache this per process. It is
    computed rather than declared because a declared hash is a hash of what someone
    believed was deployed.
    """
    onnx = model_dir / "model.onnx"
    if not onnx.exists():
        return {"present": False, "path": str(onnx)}
    digest = hashlib.sha256()
    with onnx.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return {
        "present": True,
        "name": model_dir.name,
        "bytes": onnx.stat().st_size,
        "sha256": digest.hexdigest(),
        "execution_provider": "CPUExecutionProvider",
    }


def evidence_summary(path: pathlib.Path) -> dict[str, Any]:
    """The test-evidence artifact, or an honest statement that there is none."""
    if not path.exists():
        return {
            "present": False,
            "detail": "no artifact; run the suite to generate it",
        }
    try:
        doc = json.loads(path.read_text())
    except Exception as exc:
        return {"present": False, "detail": f"unreadable: {type(exc).__name__}"}
    assertions = doc.get("assertions", [])
    return {
        "present": True,
        "git_sha": doc.get("git_sha"),
        "timestamp": doc.get("timestamp"),
        "assertions": len(assertions),
        "requirements": sorted({a["requirement"] for a in assertions}),
        "failed": [a["nodeid"] for a in assertions if a.get("status") != "passed"],
    }
