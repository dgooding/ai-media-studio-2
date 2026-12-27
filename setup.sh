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

for tool in ffmpeg git; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Missing required tool: $tool (install via Homebrew: 'brew install $tool')"
    exit 1
  fi
done

mkdir -p models outputs engines

if [ ! -x "$STUDIO_DIR/.venv/bin/python" ]; then
  echo "[1/3] Creating studio venv (.venv, Python 3.12)..."
  uv venv --python 3.12 "$STUDIO_DIR/.venv"
else
  echo "[1/3] Studio venv already present; ensuring packages..."
fi
uv pip install --python "$STUDIO_DIR/.venv/bin/python" \
  fastapi uvicorn python-multipart huggingface_hub hf-xet mcp httpx psutil pillow

if [ ! -x "$STUDIO_DIR/.venv-mlxgen/bin/mlxgen" ]; then
  echo "[2/3] Creating isolated mlx-gen venv (.venv-mlxgen, Python 3.12)..."
  uv venv --python 3.12 "$STUDIO_DIR/.venv-mlxgen"
  if ! uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" mlx-gen opencv-python-headless numpy pillow; then
    uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" "git+https://github.com/lpalbou/mlx-gen.git" opencv-python-headless numpy pillow
  fi
else
  echo "[2/3] mlx-gen venv already present; ensuring image deps..."
  uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" opencv-python-headless numpy pillow >/dev/null
fi

if [ ! -d "$STUDIO_DIR/engines/ltx-2-mlx/.git" ]; then
  echo "[3/3] Cloning dgrauet/ltx-2-mlx into engines/ltx-2-mlx..."
  git clone --depth 1 https://github.com/dgrauet/ltx-2-mlx.git "$STUDIO_DIR/engines/ltx-2-mlx"
else
  echo "[3/3] ltx-2-mlx repo already present; syncing..."
fi
if [ ! -x "$STUDIO_DIR/engines/ltx-2-mlx/.venv/bin/ltx-2-mlx" ]; then
  (cd "$STUDIO_DIR/engines/ltx-2-mlx" && uv sync --python 3.12)
else
  echo "[3/3] ltx-2-mlx runtime already ready."
fi

echo ""
echo "Setup complete! Download any model inside the app's Easy or Models tab."
