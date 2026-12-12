#!/usr/bin/env bash
set -euo pipefail

STUDIO_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$STUDIO_DIR"

echo "=== AI Media Studio · Apple Silicon MLX Setup ==="

for tool in uv ffmpeg git; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Missing required tool: $tool (install via Homebrew, e.g. 'brew install $tool')"
    exit 1
  fi
done

mkdir -p models outputs engines

echo "[1/3] Creating studio + FastMCP venv (.venv, Python 3.12)..."
uv venv --python 3.12 "$STUDIO_DIR/.venv"
uv pip install --python "$STUDIO_DIR/.venv/bin/python" \
  fastapi uvicorn python-multipart huggingface_hub hf-xet mcp httpx psutil pillow

echo "[2/3] Creating isolated mlx-gen venv (.venv-mlxgen, Python 3.12)..."
uv venv --python 3.12 "$STUDIO_DIR/.venv-mlxgen"
if ! uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" mlx-gen; then
  uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" "git+https://github.com/lpalbou/mlx-gen.git"
fi

echo "[3/3] Cloning and syncing dgrauet/ltx-2-mlx into engines/ltx-2-mlx..."
if [ ! -d "$STUDIO_DIR/engines/ltx-2-mlx/.git" ]; then
  git clone --depth 1 https://github.com/dgrauet/ltx-2-mlx.git "$STUDIO_DIR/engines/ltx-2-mlx"
fi
(cd "$STUDIO_DIR/engines/ltx-2-mlx" && uv sync --python 3.12)

echo ""
echo "Setup complete! Start the studio anytime with:"
echo "  ./start_studio.sh"
