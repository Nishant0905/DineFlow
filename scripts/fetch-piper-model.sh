#!/usr/bin/env bash
# Fetch one pinned Piper English voice into a folder: model.onnx, tokens.txt and voice.json (name + the espeak-ng
# phonemizer accent the acoustic model was trained on). Used by the Dockerfile and for host development.
#   scripts/fetch-piper-model.sh [dir] [alba|jenny|us]
# alba (en_GB-alba-medium, CC BY 4.0) is the approved default; jenny (en_GB-jenny_dioco-medium, attribution
# "Jenny (Dioco)") the selectable alternative; us (en_US-ljspeech-medium, public-domain data) the earlier voice.
set -euo pipefail
dineflow_dir="${1:-models/piper}"
dineflow_voice="${2:-alba}"

case "$dineflow_voice" in
  alba)  name=en_GB-alba-medium;        locale=en-gb-x-rp; sha=fcd45962906933eec4431d3688f7d74aaac8713c87c6717f91fd3b23463aa1a1 ;;
  jenny) name=en_GB-jenny_dioco-medium; locale=en-gb-x-rp; sha=a0888024569bafbefc05a4b48ddf8419d8dbbf3205f4af37cf7c6f1a87cc20c5 ;;
  us)    name=en_US-ljspeech-medium;    locale=en-us;      sha=3dfb4b759d8be032a4903a9538d128b0fda2a06ab1de6cbc2d93a97e2dd83dba ;;
  *) printf 'Unknown Piper voice %s (use alba, jenny or us)\n' "$dineflow_voice" >&2; exit 2 ;;
esac

if [ -f "$dineflow_dir/model.onnx" ] && [ -f "$dineflow_dir/tokens.txt" ] && grep -q "\"$dineflow_voice\"" "$dineflow_dir/voice.json" 2>/dev/null; then
  exit 0
fi

digest() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }

workdir=$(mktemp -d)
trap 'rm -rf "$workdir"' EXIT
curl -fSL --retry 3 "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-$name.tar.bz2" -o "$workdir/piper.tar.bz2"
if [ "$(digest "$workdir/piper.tar.bz2")" != "$sha" ]; then
  printf 'Checksum mismatch for the Piper voice archive %s\n' "$name" >&2
  exit 1
fi
tar xjf "$workdir/piper.tar.bz2" -C "$workdir" "vits-piper-$name/$name.onnx" "vits-piper-$name/tokens.txt"
mkdir -p "$dineflow_dir"
mv "$workdir/vits-piper-$name/$name.onnx" "$dineflow_dir/model.onnx"
mv "$workdir/vits-piper-$name/tokens.txt" "$dineflow_dir/tokens.txt"
printf '{"voice": "%s", "model": "%s", "locale": "%s"}\n' "$dineflow_voice" "$name" "$locale" > "$dineflow_dir/voice.json"
