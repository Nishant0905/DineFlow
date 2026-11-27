#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
[[ -x .venv/bin/python ]] || python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
npm --prefix frontend ci
(cd backend && exec "$root/.venv/bin/python" -m uvicorn app.main:app --host 127.0.0.1 --port 3000 --reload --no-access-log) &
api_pid=$!
trap 'kill "$api_pid" 2>/dev/null || true' EXIT
npm --prefix frontend run dev -- --host 127.0.0.1
