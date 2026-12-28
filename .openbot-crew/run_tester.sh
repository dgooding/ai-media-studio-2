#!/usr/bin/env bash
set -euo pipefail

CYCLE="${1:-001}"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_DIR"

HOST="${STUDIO_HOST:-127.0.0.1}"
PORT="${STUDIO_PORT:-7860}"
URL="http://${HOST}:${PORT}"
SCREEN_DIR=".openbot-crew/screenshots"
DESKTOP_PNG="${SCREEN_DIR}/cycle-${CYCLE}-desktop-1440.png"
NARROW_PNG="${SCREEN_DIR}/cycle-${CYCLE}-narrow-880.png"

mkdir -p "$SCREEN_DIR"

echo "=== [1/6] PYTHON COMPILE ==="
.venv/bin/python -m py_compile backend.py studio_core/*.py tests/*.py
echo "PY_COMPILE_OK"

echo "=== [2/6] NODE SYNTAX CHECK ==="
node --check web/theme.js web/tooltips.js web/splat_viewer.js web/splat_sort_worker.js web/app.js
echo "NODE_CHECK_OK"

echo "=== [3/6] BASH SYNTAX CHECK ==="
bash -n setup.sh macos_app/update_app.sh macos_app/build_app.sh macos_app/build_dmg.sh .openbot-crew/run_tester.sh
echo "BASH_CHECK_OK"

echo "=== [4/6] 0px SHARP-CORNER INVARIANT ==="
if grep -nE "border-radius:[[:space:]]*[^0[:space:];]" web/styles.css; then
  echo "ERROR: non-zero border-radius found in web/styles.css" >&2
  exit 1
fi
echo "ZERO_NONZERO_BORDER_RADIUS_OK"

echo "=== [5/6] OFFLINE UNITTEST SUITE ==="
TEST_OUT="$(mktemp)"
cleanup() {
  rm -f "$TEST_OUT"
  if [[ -n "${SERVER_PID:-}" ]]; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT
.venv/bin/python -W default -m unittest discover -s tests -v >"$TEST_OUT" 2>&1
tail -n 10 "$TEST_OUT"

echo "=== [6/6] UI SCREENSHOTS (DESKTOP 1440x900 + NARROW 880x900) ==="
SERVER_PID=""
if ! curl -sf --max-time 1 "${URL}/api/status" >/dev/null 2>&1; then
  .venv/bin/python -m uvicorn backend:app --host "$HOST" --port "$PORT" >/tmp/openbot-studio-test.log 2>&1 &
  SERVER_PID="$!"
  READY=0
  for _ in $(seq 1 30); do
    if curl -sf --max-time 1 "${URL}/api/status" >/dev/null 2>&1; then
      READY=1
      break
    fi
    sleep 0.5
  done
  if [[ "$READY" -ne 1 ]]; then
    echo "ERROR: AI Media Studio failed to start at ${URL}" >&2
    cat /tmp/openbot-studio-test.log >&2 || true
    exit 1
  fi
fi

node .openbot-crew/capture_ui.mjs "$URL" "$DESKTOP_PNG" "$NARROW_PNG"
echo "TESTER_ALL_OK cycle=${CYCLE}"
