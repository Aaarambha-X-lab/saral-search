"""Runtime probes: can this capability ACTUALLY run on this box, right now.

⚠️ A probe must EXECUTE, not stat. `api/deps.py:126` checks
`(model_dir / "model.onnx").exists()`, which a zero-byte file passes. This repo's
history is explicit about the difference: a 2-element vector fixture hid a 414 on
every semantic query behind 77 green tests, and a present-but-broken artifact reads
as healthy to anything that only looks at the filesystem.
"""

from __future__ import annotations

import pathlib
from dataclasses import dataclass


@dataclass(frozen=True)
class ProbeResult:
    ok: bool
    detail: str


def probe_model_dir(model_dir: pathlib.Path) -> ProbeResult:
    """Load the ONNX graph.

    Loading is the cheapest operation that proves the file is a MODEL rather than a
    file with the right name, and it is what the real embedder does at construction
    anyway -- so a probe that passes here cannot fail later for a reason the probe
    could have seen.
    """
    onnx = model_dir / "model.onnx"
    if not onnx.exists():
        return ProbeResult(False, f"model not found at {onnx}")
    try:
        import onnxruntime as ort

        session = ort.InferenceSession(
            str(onnx), providers=["CPUExecutionProvider"]
        )
        inputs = [i.name for i in session.get_inputs()]
    except Exception as exc:
        return ProbeResult(False, f"failed to load {onnx.name}: {type(exc).__name__}")
    if not inputs:
        return ProbeResult(False, f"{onnx.name} loaded but declares no inputs")
    return ProbeResult(True, f"loaded {onnx.name}, inputs={inputs}")


def probe_pepper(pepper: str | None) -> ProbeResult:
    """⚠️ NEVER echo the value.

    This detail reaches GET /capabilities for an admin caller, and from there every
    log that carries the response.
    """
    if not pepper:
        return ProbeResult(False, "CSEARCH_EVENT_PEPPER is unset")
    return ProbeResult(True, f"pepper set ({len(pepper)} chars)")
