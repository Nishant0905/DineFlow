#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
DINEFLOW_PYTHON="${DINEFLOW_PYTHON:-$root/.venv/bin/python}"
test -f .env.example
test -f frontend/package-lock.json
docker compose config --quiet
(cd backend && "$DINEFLOW_PYTHON" -m pytest -q)
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend audit
if [[ "${1:-}" == "--live" ]]; then
  ./scripts/smoke-test.sh
  npm --prefix frontend test
fi
