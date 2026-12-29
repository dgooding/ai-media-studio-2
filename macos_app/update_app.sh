#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
STUDIO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$STUDIO_DIR"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

# --- Version pins -----------------------------------------------------------
# setup.sh installs CORE_PKGS / MLXGEN_PKGS unpinned, so these pins record the
# versions currently installed in .venv / .venv-mlxgen (read via
# importlib.metadata). Keep them in sync with setup.sh when it starts pinning.
# HANDOFF constraint: mlx must NOT exceed 0.32.5 — pinned explicitly below.
CORE_PKG_PINS=(
  "fastapi==0.168.0"
  "uvicorn==0.56.0"
  "python-multipart==0.0.34"
  "huggingface_hub==2.7.0"
  "hf-xet==1.8.2"
  "mcp==2.3.0"
  "httpx==0.29.0"
  "psutil==7.2.2"
  "pillow==13.0.0"
  "imageio-ffmpeg==0.8.2"
)
MLXGEN_PKG_PINS=(
  "mlx-gen==0.41.1"
  "mlx==0.32.5"
  "opencv-python==4.14.0.94"
  "numpy==2.5.5"
  "pillow==13.0.0"
)
# Engine refs — identical defaults/overrides to setup.sh (LTX_REF / SHARP_REF).
LTX_PIN_COMMIT="${LTX_REF:-09df30a36c42d67145067b93da53b24e5faf270c}"
SHARP_PIN_COMMIT="${SHARP_REF:-aed6527499ef91cba3b54c18d49a870f25947190}"

echo "=== Updating AI Media Studio & MLX Engines ==="

# Share exclusive lock with setup.sh (stale-PID safe)
LOCK_DIR="$STUDIO_DIR/.setup.lock"
LOCK_ACQUIRED=0
cleanup_lock() {
  if [ "$LOCK_ACQUIRED" -eq 1 ] && [ -d "$LOCK_DIR" ]; then
    rm -rf "$LOCK_DIR"
  fi
}
trap cleanup_lock EXIT INT TERM

if mkdir "$LOCK_DIR" 2>/dev/null; then
  echo "$$" > "$LOCK_DIR/pid"
  LOCK_ACQUIRED=1
else
  old_pid=""
  [ -f "$LOCK_DIR/pid" ] && old_pid="$(tr -d '[:space:]' < "$LOCK_DIR/pid" 2>/dev/null || true)"
  if [ -n "$old_pid" ] && kill -0 "$old_pid" 2>/dev/null; then
    echo "Another setup or update is already running (PID $old_pid)." >&2
    exit 1
  fi
  echo "Removing stale setup lock..."
  rm -rf "$LOCK_DIR"
  mkdir "$LOCK_DIR"
  echo "$$" > "$LOCK_DIR/pid"
  LOCK_ACQUIRED=1
fi

invalidate_stamp() {
  rm -f "$STUDIO_DIR/.setup-state/${1}.stamp"
}

if ! command -v uv >/dev/null 2>&1; then
  echo "ERROR: 'uv' was not found on PATH." >&2
  echo "Install uv from https://astral.sh/uv (official installer), then re-run this updater." >&2
  echo "Refusing to pipe a remote install script into the shell." >&2
  exit 1
fi

# [1/5] App source (only fast-forward when clean)
if [ -d "$STUDIO_DIR/.git" ]; then
  if git diff --quiet && git diff --cached --quiet; then
    echo "[1/5] Pulling latest app source..."
    git pull --ff-only || echo "Warning: git pull skipped (offline or diverged branch)."
  else
    echo "[1/5] Local edits detected — skipping git pull (engines will still update)."
  fi
else
  echo "[1/5] Portable install — keeping bundled app source."
fi

# [2/5] Studio backend venv
if [ -x "$STUDIO_DIR/.venv/bin/python" ]; then
  echo "[2/5] Updating studio backend packages (pinned)..."
  uv pip install --python "$STUDIO_DIR/.venv/bin/python" "${CORE_PKG_PINS[@]}"
  "$STUDIO_DIR/.venv/bin/python" - <<'PY'
import os, pathlib, imageio_ffmpeg
src = pathlib.Path(imageio_ffmpeg.get_ffmpeg_exe())
dst = pathlib.Path(".venv/bin/ffmpeg")
if dst.exists() or dst.is_symlink():
    dst.unlink()
os.symlink(src, dst)
PY
  invalidate_stamp "core"
else
  echo "[2/5] Studio venv missing; running setup.sh --core..."
  cleanup_lock
  LOCK_ACQUIRED=0
  /bin/bash "$STUDIO_DIR/setup.sh" --core
  exit 0
fi

# [3/5] mlx-gen engine
if [ -x "$STUDIO_DIR/.venv-mlxgen/bin/python" ]; then
  echo "[3/5] Updating mlx-gen engine (pinned)..."
  uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" "${MLXGEN_PKG_PINS[@]}"
  invalidate_stamp "mlxgen"
else
  echo "[3/5] mlx-gen venv missing — skipping."
fi

# [4/5] ltx-2-mlx engine (with rollback)
if [ -d "$STUDIO_DIR/engines/ltx-2-mlx/.git" ]; then
  echo "[4/5] Updating ltx-2-mlx engine..."
  LTX_DIR="$STUDIO_DIR/engines/ltx-2-mlx"
  PREV_LTX_SHA="$(git -C "$LTX_DIR" rev-parse HEAD 2>/dev/null || true)"
  if ! (
    cd "$LTX_DIR" \
      && git fetch --depth 1 origin "$LTX_PIN_COMMIT" \
      && git reset --hard FETCH_HEAD \
      && uv sync --python 3.12
  ); then
    echo "Warning: ltx-2-mlx update failed — rolling back to ${PREV_LTX_SHA:-previous state}..." >&2
    if [ -n "$PREV_LTX_SHA" ]; then
      git -C "$LTX_DIR" reset --hard "$PREV_LTX_SHA" || true
      (cd "$LTX_DIR" && uv sync --python 3.12) || true
    fi
    exit 1
  fi
  invalidate_stamp "ltx"
elif [ -f "$STUDIO_DIR/engines/ltx-2-mlx/pyproject.toml" ]; then
  echo "[4/5] Updating ltx-2-mlx engine from tarball (no git required)..."
  LTX_DIR="$STUDIO_DIR/engines/ltx-2-mlx"
  BAK_LTX="$(mktemp -d)"
  TMP_LTX="$(mktemp -d)"
  rsync -a --exclude='.venv' "$LTX_DIR/" "$BAK_LTX/"
  if ! (
    curl -LsSf "https://github.com/dgrauet/ltx-2-mlx/archive/${LTX_PIN_COMMIT}.tar.gz" \
      | tar -xz --strip-components=1 -C "$TMP_LTX" \
      && rsync -a --exclude='.venv' "$TMP_LTX/" "$LTX_DIR/" \
      && (cd "$LTX_DIR" && uv sync --python 3.12)
  ); then
    echo "Warning: ltx-2-mlx tarball update failed — restoring backup..." >&2
    rsync -a --delete --exclude='.venv' "$BAK_LTX/" "$LTX_DIR/" || true
    (cd "$LTX_DIR" && uv sync --python 3.12) || true
    rm -rf "$TMP_LTX" "$BAK_LTX"
    exit 1
  fi
  rm -rf "$TMP_LTX" "$BAK_LTX"
  invalidate_stamp "ltx"
else
  echo "[4/5] ltx-2-mlx repo missing — skipping."
fi

# [5/5] apple/ml-sharp engine (3D Gaussian Splatting, with rollback)
if [ -d "$STUDIO_DIR/engines/ml-sharp/.git" ]; then
  echo "[5/5] Updating apple/ml-sharp engine..."
  SHARP_DIR="$STUDIO_DIR/engines/ml-sharp"
  PREV_SHARP_SHA="$(git -C "$SHARP_DIR" rev-parse HEAD 2>/dev/null || true)"
  if ! (
    cd "$SHARP_DIR" \
      && git fetch --depth 1 origin "$SHARP_PIN_COMMIT" \
      && git reset --hard FETCH_HEAD \
      && uv pip install --python "$SHARP_DIR/.venv/bin/python" -e "$SHARP_DIR" --no-deps >/dev/null
  ); then
    echo "Warning: ml-sharp update failed — rolling back to ${PREV_SHARP_SHA:-previous state}..." >&2
    if [ -n "$PREV_SHARP_SHA" ]; then
      git -C "$SHARP_DIR" reset --hard "$PREV_SHARP_SHA" || true
      uv pip install --python "$SHARP_DIR/.venv/bin/python" -e "$SHARP_DIR" --no-deps >/dev/null || true
    fi
    exit 1
  fi
  invalidate_stamp "sharp"
elif [ -f "$STUDIO_DIR/engines/ml-sharp/pyproject.toml" ]; then
  echo "[5/5] Updating apple/ml-sharp from tarball..."
  SHARP_DIR="$STUDIO_DIR/engines/ml-sharp"
  BAK_SHARP="$(mktemp -d)"
  TMP_SHARP="$(mktemp -d)"
  rsync -a --exclude='.venv' "$SHARP_DIR/" "$BAK_SHARP/"
  if ! (
    curl -LsSf "https://github.com/apple/ml-sharp/archive/${SHARP_PIN_COMMIT}.tar.gz" \
      | tar -xz --strip-components=1 -C "$TMP_SHARP" \
      && rsync -a --exclude='.venv' "$TMP_SHARP/" "$SHARP_DIR/" \
      && uv pip install --python "$SHARP_DIR/.venv/bin/python" -e "$SHARP_DIR" --no-deps >/dev/null
  ); then
    echo "Warning: ml-sharp tarball update failed — restoring backup..." >&2
    rsync -a --delete --exclude='.venv' "$BAK_SHARP/" "$SHARP_DIR/" || true
    uv pip install --python "$SHARP_DIR/.venv/bin/python" -e "$SHARP_DIR" --no-deps >/dev/null || true
    rm -rf "$TMP_SHARP" "$BAK_SHARP"
    exit 1
  fi
  rm -rf "$TMP_SHARP" "$BAK_SHARP"
  invalidate_stamp "sharp"
fi

echo ""
"$STUDIO_DIR/.venv-mlxgen/bin/python" -c "import importlib.metadata as m; print('mlx-gen:', m.version('mlx-gen'), '| mlx:', m.version('mlx'))" 2>/dev/null || true
grep -m1 '^version' "$STUDIO_DIR/engines/ltx-2-mlx/pyproject.toml" 2>/dev/null | sed 's/^/ltx-2-mlx /' || true
echo "Update complete. Restart AI Media Studio to apply any app updates."
