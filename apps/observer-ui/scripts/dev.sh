#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

# Resolve dependencies before launching either service.
uv sync --project backend --locked

uv run --project backend --locked --no-sync python -m uvicorn backend.main:app --host 127.0.0.1 --port "${API_PORT:-8000}" &
api_pid=$!
node node_modules/vite/bin/vite.js --strictPort --port "${UI_PORT:-5173}" &
ui_pid=$!

cleanup() {
    kill "$api_pid" "$ui_pid" 2>/dev/null || true
    wait "$api_pid" "$ui_pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

wait -n "$api_pid" "$ui_pid"
