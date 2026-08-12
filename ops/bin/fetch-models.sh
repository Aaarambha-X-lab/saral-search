#!/usr/bin/env bash
set -euo pipefail

# intfloat/multilingual-e5-small is MIT. Community ONNX re-uploads declare NO
# license, so we convert the upstream model ourselves.
MODEL="intfloat/multilingual-e5-small"
OUT="${PWD}/models/multilingual-e5-small-onnx"

if [ -f "${OUT}/model.onnx" ]; then
  echo "model already present at ${OUT}"
  exit 0
fi

mkdir -p "${OUT}"
echo "Converting ${MODEL} to ONNX (downloads torch, dev-only, ~2GB)..."
# NOTE: as of optimum==2.3.0 the `exporters` extra no longer exists — the ONNX
# export CLI moved to the separate `optimum-onnx` package. This CLI also no
# longer accepts `--revision`; it resolves the model's default branch (main).
# `onnx`+`onnxruntime` are required directly too: the exporter's dynamic-axes
# fixup step imports them itself rather than pulling them in transitively.
uv run --with "optimum-onnx" --with torch --with onnx --with onnxruntime -- \
  optimum-cli export onnx \
    --model "${MODEL}" \
    --task feature-extraction \
    "${OUT}"

test -f "${OUT}/model.onnx" || { echo "ERROR: conversion produced no model.onnx"; exit 1; }
test -f "${OUT}/tokenizer.json" || { echo "ERROR: no tokenizer.json"; exit 1; }
echo "OK: ${OUT}"
ls -la "${OUT}"
