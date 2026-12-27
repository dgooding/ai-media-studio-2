#!/usr/bin/env bash
set -euo pipefail

STUDIO_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$STUDIO_DIR"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

echo "=== AI Media Studio · Apple Silicon MLX Setup ==="

if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv package manager to ~/.local/bin..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

mkdir -p models outputs engines

if [ ! -x "$STUDIO_DIR/.venv/bin/python" ]; then
  echo "[1/4] Creating studio venv (.venv, Python 3.12)..."
  uv venv --python 3.12 "$STUDIO_DIR/.venv"
else
  echo "[1/4] Studio venv already present; ensuring packages..."
fi
uv pip install --python "$STUDIO_DIR/.venv/bin/python" \
  fastapi uvicorn python-multipart huggingface_hub hf-xet mcp httpx psutil pillow imageio-ffmpeg
"$STUDIO_DIR/.venv/bin/python" - <<'PY'
import os, pathlib, imageio_ffmpeg
src = pathlib.Path(imageio_ffmpeg.get_ffmpeg_exe())
dst = pathlib.Path(".venv/bin/ffmpeg")
if dst.exists() or dst.is_symlink():
    dst.unlink()
os.symlink(src, dst)
PY

if [ ! -x "$STUDIO_DIR/.venv-mlxgen/bin/mlxgen" ]; then
  echo "[2/4] Creating isolated mlx-gen venv (.venv-mlxgen, Python 3.12)..."
  uv venv --python 3.12 "$STUDIO_DIR/.venv-mlxgen"
  if ! uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" mlx-gen opencv-python-headless numpy pillow; then
    uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" "git+https://github.com/lpalbou/mlx-gen.git" opencv-python-headless numpy pillow
  fi
else
  echo "[2/4] mlx-gen venv already present; ensuring image deps..."
  uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" opencv-python-headless numpy pillow >/dev/null
fi

if [ ! -f "$STUDIO_DIR/engines/ltx-2-mlx/pyproject.toml" ]; then
  echo "[3/4] Fetching dgrauet/ltx-2-mlx into engines/ltx-2-mlx..."
  mkdir -p "$STUDIO_DIR/engines/ltx-2-mlx"
  if command -v git >/dev/null 2>&1; then
    git clone --depth 1 https://github.com/dgrauet/ltx-2-mlx.git "$STUDIO_DIR/engines/ltx-2-mlx"
  else
    curl -LsSf https://github.com/dgrauet/ltx-2-mlx/archive/refs/heads/main.tar.gz \
      | tar -xz --strip-components=1 -C "$STUDIO_DIR/engines/ltx-2-mlx"
  fi
else
  echo "[3/4] ltx-2-mlx repo already present; syncing..."
fi
if [ ! -x "$STUDIO_DIR/engines/ltx-2-mlx/.venv/bin/ltx-2-mlx" ]; then
  (cd "$STUDIO_DIR/engines/ltx-2-mlx" && uv sync --python 3.12)
else
  echo "[3/4] ltx-2-mlx runtime already ready."
fi

if [ ! -f "$STUDIO_DIR/engines/ml-sharp/pyproject.toml" ]; then
  echo "[4/4] Fetching apple/ml-sharp (Single-Photo 3D Gaussian Splatting)..."
  mkdir -p "$STUDIO_DIR/engines/ml-sharp"
  if command -v git >/dev/null 2>&1; then
    git clone --depth 1 https://github.com/apple/ml-sharp.git "$STUDIO_DIR/engines/ml-sharp"
  else
    curl -LsSf https://github.com/apple/ml-sharp/archive/refs/heads/main.tar.gz \
      | tar -xz --strip-components=1 -C "$STUDIO_DIR/engines/ml-sharp"
  fi
fi
if [ ! -x "$STUDIO_DIR/engines/ml-sharp/.venv/bin/python" ]; then
  echo "[4/4] Creating isolated ml-sharp venv (.venv, Python 3.12, zero CUDA)..."
  uv venv --python 3.12 "$STUDIO_DIR/engines/ml-sharp/.venv"
  uv pip install --python "$STUDIO_DIR/engines/ml-sharp/.venv/bin/python" \
    click imageio imageio-ffmpeg matplotlib numpy pillow pillow-heif plyfile scipy timm torch torchvision huggingface-hub
  uv pip install --python "$STUDIO_DIR/engines/ml-sharp/.venv/bin/python" -e "$STUDIO_DIR/engines/ml-sharp" --no-deps
else
  echo "[4/4] ml-sharp runtime already ready."
fi

echo ""
echo "Setup complete! Download any model inside the app's Easy or Models tab."
