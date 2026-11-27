#!/usr/bin/env bash
set -euo pipefail
dineflow_dir="${1:-models/indic}"
dineflow_ref=9721eb71eea141fae0982cfcdb9dd2e3d4953c4a
dineflow_origin="https://huggingface.co/parismitaglobalsolutions/indicconformer-sherpa-onnx/resolve/$dineflow_ref"

verify() {
  python3 - "$1" "$2" <<'PY'
import hashlib
import sys
from pathlib import Path
file = Path(sys.argv[1])
if not file.is_file():
    raise SystemExit(1)
with file.open("rb") as source:
    actual = hashlib.file_digest(source, "sha256").hexdigest()
raise SystemExit(actual != sys.argv[2])
PY
}

fetch() {
  local path="$1" expected="$2" dest="$dineflow_dir/$1"
  mkdir -p "$(dirname "$dest")"
  if verify "$dest" "$expected"; then
    return
  fi
  curl -fSL --retry 2 "$dineflow_origin/$path?download=true" -o "$dest.partial"
  if ! verify "$dest.partial" "$expected"; then
    rm -f "$dest.partial"
    printf 'Checksum mismatch for %s\n' "$path" >&2
    return 1
  fi
  mv "$dest.partial" "$dest"
}
fetch tokens.txt ee60967630213f31951817ac8b402b92ec18cce80718a24a49b388e56672dfb2
fetch hi/model.int8.onnx 915c71e04dd7e5378a4057fdebb252b3a587188e4e99db6d7ce0909ad5ad05fa
fetch kn/model.int8.onnx b226ce7e4ea35b0dd66991964bd00e011b6b14b0fcdf4f7d1cccd777781c94dc
