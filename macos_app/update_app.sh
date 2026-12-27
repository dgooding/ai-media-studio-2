#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
STUDIO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$STUDIO_DIR"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

echo "=== Updating AI Media Studio & MLX Engines ==="

if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

# [1/4] App source (only fast-forward when clean)
if [ -d "$STUDIO_DIR/.git" ]; then
  if git diff --quiet && git diff --cached --quiet; then
    echo "[1/4] Pulling latest app source..."
    git pull --ff-only || echo "Warning: git pull skipped (offline or diverged branch)."
  else
    echo "[1/4] Local edits detected — skipping git pull (engines will still update)."
  fi
else
  echo "[1/4] Portable install — keeping bundled app source."
fi

# [2/4] Studio backend venv
if [ -x "$STUDIO_DIR/.venv/bin/python" ]; then
  echo "[2/4] Updating studio backend packages..."
  uv pip install --python "$STUDIO_DIR/.venv/bin/python" -U \
    fastapi uvicorn python-multipart huggingface_hub hf-xet mcp httpx psutil pillow imageio-ffmpeg
  "$STUDIO_DIR/.venv/bin/python" - <<'PY'
import os, pathlib, imageio_ffmpeg
src = pathlib.Path(imageio_ffmpeg.get_ffmpeg_exe())
dst = pathlib.Path(".venv/bin/ffmpeg")
if dst.exists() or dst.is_symlink():
    dst.unlink()
os.symlink(src, dst)
PY
else
  echo "[2/4] Studio venv missing; running setup.sh..."
  /bin/bash "$STUDIO_DIR/setup.sh"
  exit 0
fi

# [3/4] mlx-gen engine
if [ -x "$STUDIO_DIR/.venv-mlxgen/bin/python" ]; then
  echo "[3/4] Updating mlx-gen engine..."
  uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" -U \
    mlx-gen opencv-python-headless numpy pillow
else
  echo "[3/4] mlx-gen venv missing — skipping."
fi

# [4/4] ltx-2-mlx engine
if [ -d "$STUDIO_DIR/engines/ltx-2-mlx/.git" ]; then
  echo "[4/4] Updating ltx-2-mlx engine..."
  (
    cd "$STUDIO_DIR/engines/ltx-2-mlx" \
      && git fetch --depth 1 origin main \
      && git reset --hard FETCH_HEAD \
      && uv sync --python 3.12
  )
elif [ -f "$STUDIO_DIR/engines/ltx-2-mlx/pyproject.toml" ]; then
  echo "[4/4] Updating ltx-2-mlx engine from tarball (no git required)..."
  TMP_LTX="$(mktemp -d)"
  curl -LsSf https://github.com/dgrauet/ltx-2-mlx/archive/refs/heads/main.tar.gz \
    | tar -xz --strip-components=1 -C "$TMP_LTX"
  rsync -a --exclude='.venv' "$TMP_LTX/" "$STUDIO_DIR/engines/ltx-2-mlx/"
  rm -rf "$TMP_LTX"
  (cd "$STUDIO_DIR/engines/ltx-2-mlx" && uv sync --python 3.12)
else
  echo "[4/4] ltx-2-mlx repo missing — skipping."
fi

# [5/5] apple/ml-sharp engine (3D Gaussian Splatting)
if [ -d "$STUDIO_DIR/engines/ml-sharp/.git" ]; then
  echo "[5/5] Updating apple/ml-sharp engine..."
  (
    cd "$STUDIO_DIR/engines/ml-sharp" \
      && git fetch --depth 1 origin main \
      && git reset --hard FETCH_HEAD
  )
  uv pip install --python "$STUDIO_DIR/engines/ml-sharp/.venv/bin/python" -e "$STUDIO_DIR/engines/ml-sharp" --no-deps >/dev/null || true
elif [ -f "$STUDIO_DIR/engines/ml-sharp/pyproject.toml" ]; then
  echo "[5/5] Updating apple/ml-sharp from tarball..."
  TMP_SHARP="$(mktemp -d)"
  curl -LsSf https://github.com/apple/ml-sharp/archive/refs/heads/main.tar.gz \
    | tar -xz --strip-components=1 -C "$TMP_SHARP"
  rsync -a --exclude='.venv' "$TMP_SHARP/" "$STUDIO_DIR/engines/ml-sharp/"
  rm -rf "$TMP_SHARP"
  uv pip install --python "$STUDIO_DIR/engines/ml-sharp/.venv/bin/python" -e "$STUDIO_DIR/engines/ml-sharp" --no-deps >/dev/null || true
fi

echo ""
"$STUDIO_DIR/.venv-mlxgen/bin/python" -c "import importlib.metadata as m; print('mlx-gen:', m.version('mlx-gen'), '| mlx:', m.version('mlx'))" 2>/dev/null || true
grep -m1 '^version' "$STUDIO_DIR/engines/ltx-2-mlx/pyproject.toml" 2>/dev/null | sed 's/^/ltx-2-mlx /' || true
echo "Update complete. Restart AI Media Studio to apply any app updates."
