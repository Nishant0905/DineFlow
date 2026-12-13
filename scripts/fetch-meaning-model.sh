#!/usr/bin/env bash
# Fetch the pinned multilingual sentence encoder used for semantic understanding (docs/SEMANTIC_UNDERSTANDING.md):
# intfloat/multilingual-e5-small (MIT), int8 ONNX export by Xenova (transformers.js), ~118 MB + 17 MB tokenizer.
#   scripts/fetch-meaning-model.sh [dir]
set -euo pipefail
dineflow_dir="${1:-models/meaning}"
revision=761b726dd34fb83930e26aab4e9ac3899aa1fa78
model_sha=f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193
tokenizer_sha=0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39
base="https://huggingface.co/Xenova/multilingual-e5-small/resolve/$revision"

digest() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }

if [ -f "$dineflow_dir/model.onnx" ] && [ "$(digest "$dineflow_dir/model.onnx")" = "$model_sha" ] \
   && [ -f "$dineflow_dir/tokenizer.json" ] && [ "$(digest "$dineflow_dir/tokenizer.json")" = "$tokenizer_sha" ]; then
  exit 0
fi
workdir=$(mktemp -d)
trap 'rm -rf "$workdir"' EXIT
curl -fSL --retry 3 "$base/onnx/model_quantized.onnx" -o "$workdir/model.onnx"
curl -fSL --retry 3 "$base/tokenizer.json" -o "$workdir/tokenizer.json"
[ "$(digest "$workdir/model.onnx")" = "$model_sha" ] || { printf 'Checksum mismatch for the meaning model\n' >&2; exit 1; }
[ "$(digest "$workdir/tokenizer.json")" = "$tokenizer_sha" ] || { printf 'Checksum mismatch for the tokenizer\n' >&2; exit 1; }
mkdir -p "$dineflow_dir"
mv "$workdir/model.onnx" "$workdir/tokenizer.json" "$dineflow_dir/"
