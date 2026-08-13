#!/usr/bin/env bash
set -euo pipefail

# Convert a cross-encoder reranker to ONNX from the licensed upstream.
#
# Same rule as fetch-models.sh: community ONNX re-uploads on the Hub declare NO
# license, and "no license" legally means all rights reserved. We convert the
# Apache-2.0 upstream ourselves.
#
# WHY THIS MODEL FIRST. It is 22M parameters and English-only -- not the model
# to ship. It answers the only question that gates the decision: does the
# cross-encoder ARCHITECTURE beat fusion RRF (0.537 nDCG@10) on THIS corpus?
# The judged set is ESCI US, entirely English, so a multilingual 568M model
# would cost 25x the parameters for capability this measurement cannot see.
# If 22M moves nDCG, a bigger model will move it further and the download is an
# informed decision. If it does not, retrieval is the bottleneck and we learned
# that in an afternoon.

MODEL="${1:-cross-encoder/ms-marco-MiniLM-L6-v2}"
OUT="${PWD}/models/$(basename "$MODEL")-onnx"

# NOTE: this used to `exit 0` when the fp32 model existed, which also skipped
# the quantization step below -- a short-circuit that silently skipped the step
# after it. Each step now guards itself.
if [ -f "${OUT}/model.onnx" ]; then
  echo "fp32 already present at ${OUT}"
else
  mkdir -p "${OUT}"
  echo "Converting ${MODEL} to ONNX (downloads torch, dev-only)..."
  # text-classification: a cross-encoder is a sequence-pair classifier whose
  # single logit IS the relevance score.
  uv run --with "optimum-onnx" --with torch --with onnx --with onnxruntime -- \
    optimum-cli export onnx --model "${MODEL}" --task text-classification "${OUT}"
  test -f "${OUT}/model.onnx"    || { echo "ERROR: no model.onnx"; exit 1; }
  test -f "${OUT}/tokenizer.json" || { echo "ERROR: no tokenizer.json"; exit 1; }
  echo "OK: ${OUT}"
fi

# --- int8 dynamic quantization -------------------------------------------
# The reranker is the model in this stack that genuinely needs this. The
# embedder is 118M and runs ONCE per query (2.4 ms); the reranker runs 25 times
# per query, so a 2x saving here is worth ~50x what it is worth there.
#
# Dynamic (not static) quantization: weights become int8, activations are
# quantized on the fly. No calibration dataset needed, and for transformer
# encoders the accuracy cost is usually small -- but "usually" is not a
# measurement, so eval_rerank.py re-runs against the judged set afterwards.
QUANT="${OUT%-onnx}-onnx-int8"
if [ ! -f "${QUANT}/model.onnx" ]; then
  mkdir -p "${QUANT}"
  cp "${OUT}"/*.json "${OUT}"/vocab.txt "${QUANT}/" 2>/dev/null || true
  uv run --with onnxruntime --with onnx -- python - "$OUT" "$QUANT" <<'PY'
import sys, pathlib
from onnxruntime.quantization import quantize_dynamic, QuantType
src = pathlib.Path(sys.argv[1]) / "model.onnx"
dst = pathlib.Path(sys.argv[2]) / "model.onnx"
quantize_dynamic(str(src), str(dst), weight_type=QuantType.QInt8)
print(f"int8: {src.stat().st_size/1e6:.0f} MB -> {dst.stat().st_size/1e6:.0f} MB")
PY
fi
ls -la "${QUANT}" | tail -3
