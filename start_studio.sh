#!/usr/bin/env bash
set -euo pipefail

STUDIO_DIR="$(cd "$(dirname "$0")" && pwd)"
HOST="${STUDIO_HOST:-127.0.0.1}"
PORT="${STUDIO_PORT:-7860}"
URL="http://${HOST}:${PORT}"

cd "$STUDIO_DIR"

if curl -s --max-time 1 "${URL}/api/status" >/dev/null 2>&1; then
  echo "AI Media Studio already running at ${URL}"
  if [[ "${1:-}" != "--no-open" ]]; then
    open "$URL"
  fi
  exit 0
fi

echo "Starting AI Media Studio (100% Local · Apple Silicon MLX) at ${URL}"
if [[ "${1:-}" != "--no-open" ]]; then
  (sleep 1.5 && open "$URL") &
fi

exec "$STUDIO_DIR/.venv/bin/python" -m uvicorn backend:app --host "$HOST" --port "$PORT"
