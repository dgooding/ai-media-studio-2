#!/usr/bin/env bash
set -euo pipefail

STUDIO_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$STUDIO_DIR"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

# Pinned upstream engine commits (override via LTX_REF / SHARP_REF if desired)
LTX_PIN_COMMIT="${LTX_REF:-09df30a36c42d67145067b93da53b24e5faf270c}"
SHARP_PIN_COMMIT="${SHARP_REF:-aed6527499ef91cba3b54c18d49a870f25947190}"

# Pinned to the versions verified in venvs (mirror macos_app/update_app.sh).
# HANDOFF constraint: mlx must NOT exceed 0.32.5.
CORE_PKGS="fastapi==0.168.0 uvicorn==0.56.0 python-multipart==0.0.34 huggingface_hub==2.7.0 hf-xet==1.8.2 mcp==2.3.0 httpx==0.29.0 psutil==7.2.2 pillow==13.0.0 imageio-ffmpeg==0.8.2"
MLXGEN_PKGS="mlx-gen==0.41.1 mlx==0.32.5 opencv-python==4.14.0.94 numpy==2.5.5 pillow==13.0.0"
SHARP_PKGS="click imageio imageio-ffmpeg matplotlib numpy pillow pillow-heif plyfile scipy timm torch torchvision huggingface-hub"

SETUP_FORCE="${SETUP_FORCE:-0}"
REQUESTED=""

while [ $# -gt 0 ]; do
  case "$1" in
    --core)
      REQUESTED="core"
      shift
      ;;
    --all)
      REQUESTED="core,mlxgen,ltx,sharp,room360"
      shift
      ;;
    --only)
      if [ $# -lt 2 ] || [ -z "${2:-}" ]; then
        echo "Error: --only requires a comma-separated list (core,mlxgen,ltx,sharp,room360,all)." >&2
        exit 2
      fi
      REQUESTED="$2"
      shift 2
      ;;
    --force)
      SETUP_FORCE=1
      shift
      ;;
    -h|--help)
      echo "Usage: $0 [--core | --all | --only core,mlxgen,ltx,sharp,room360] [--force]"
      exit 0
      ;;
    *)
      echo "Error: Unknown argument '$1'." >&2
      echo "Usage: $0 [--core | --all | --only core,mlxgen,ltx,sharp,room360] [--force]" >&2
      exit 2
      ;;
  esac
done

if [ -z "$REQUESTED" ]; then
  REQUESTED="core,mlxgen,ltx,sharp"
fi

SELECTED=()
add_component() {
  local name="$1"
  local existing
  for existing in "${SELECTED[@]+"${SELECTED[@]}"}"; do
    [ "$existing" = "$name" ] && return 0
  done
  SELECTED+=("$name")
}

IFS=',' read -r -a RAW_ITEMS <<< "$REQUESTED"
for raw in "${RAW_ITEMS[@]}"; do
  item="$(printf '%s' "$raw" | tr -d '[:space:]')"
  case "$item" in
    core|mlxgen|ltx|sharp|room360)
      add_component "$item"
      ;;
    all)
      add_component "core"
      add_component "mlxgen"
      add_component "ltx"
      add_component "sharp"
      add_component "room360"
      ;;
    "")
      ;;
    *)
      echo "Error: Unknown component '$item'. Valid: core, mlxgen, ltx, sharp, room360, all." >&2
      exit 2
      ;;
  esac
done

if [ "${#SELECTED[@]}" -eq 0 ]; then
  echo "Error: No components selected." >&2
  exit 2
fi

echo "=== AI Media Studio · Apple Silicon MLX Setup ==="

# Exclusive lock (stale-PID safe)
LOCK_DIR="$STUDIO_DIR/.setup.lock"
LOCK_ACQUIRED=0
cleanup_lock() {
  if [ "$LOCK_ACQUIRED" -eq 1 ] && [ -d "$LOCK_DIR" ]; then
    rm -rf "$LOCK_DIR"
  fi
}
trap cleanup_lock EXIT INT TERM

acquire_lock() {
  if mkdir "$LOCK_DIR" 2>/dev/null; then
    echo "$$" > "$LOCK_DIR/pid"
    LOCK_ACQUIRED=1
    return 0
  fi
  local old_pid=""
  if [ -f "$LOCK_DIR/pid" ]; then
    old_pid="$(tr -d '[:space:]' < "$LOCK_DIR/pid" 2>/dev/null || true)"
  fi
  if [ -n "$old_pid" ] && kill -0 "$old_pid" 2>/dev/null; then
    echo "Another setup is already running (PID $old_pid)." >&2
    exit 1
  fi
  echo "Removing stale setup lock..."
  rm -rf "$LOCK_DIR"
  if mkdir "$LOCK_DIR" 2>/dev/null; then
    echo "$$" > "$LOCK_DIR/pid"
    LOCK_ACQUIRED=1
    return 0
  fi
  echo "Could not acquire setup lock at $LOCK_DIR." >&2
  exit 1
}

acquire_lock

retry_cmd() {
  local max_attempts="$1"
  shift
  local attempt=1
  local delay=2
  while true; do
    if "$@"; then
      return 0
    fi
    if [ "$attempt" -ge "$max_attempts" ]; then
      echo "Command failed after $attempt attempts: $*" >&2
      return 1
    fi
    echo "Attempt $attempt/$max_attempts failed; retrying in ${delay}s..."
    sleep "$delay"
    attempt=$((attempt + 1))
    case "$attempt" in
      2) delay=5 ;;
      *) delay=10 ;;
    esac
  done
}

STATE_DIR="$STUDIO_DIR/.setup-state"
mkdir -p models outputs engines "$STATE_DIR"

compute_stamp() {
  printf '%s' "$1" | shasum -a 256 | awk '{print $1}'
}

is_stamped() {
  local comp="$1"
  local expected="$2"
  local req_exec="$3"
  [ "$SETUP_FORCE" = "1" ] && return 1
  [ -x "$req_exec" ] || return 1
  local stamp_file="$STATE_DIR/${comp}.stamp"
  [ -f "$stamp_file" ] || return 1
  local current
  current="$(tr -d '[:space:]' < "$stamp_file" 2>/dev/null || true)"
  [ "$current" = "$expected" ]
}

write_stamp() {
  local comp="$1"
  local hash="$2"
  local stamp_file="$STATE_DIR/${comp}.stamp"
  local tmp_file="${stamp_file}.tmp.$$"
  printf '%s\n' "$hash" > "$tmp_file"
  mv "$tmp_file" "$stamp_file"
}

fetch_pinned_repo() {
  local dest="$1"
  local repo_url="$2"
  local archive_base="$3"
  local pin_sha="$4"

  mkdir -p "$dest"
  if command -v git >/dev/null 2>&1; then
    if [ ! -d "$dest/.git" ]; then
      git -C "$dest" init -q
      git -C "$dest" remote add origin "$repo_url"
    else
      git -C "$dest" remote set-url origin "$repo_url" 2>/dev/null || git -C "$dest" remote add origin "$repo_url"
    fi
    if retry_cmd 3 git -C "$dest" fetch --depth 1 origin "$pin_sha"; then
      git -C "$dest" checkout -q --detach FETCH_HEAD
      return 0
    fi
    echo "Shallow commit fetch unavailable; falling back to full clone/fetch..."
    if retry_cmd 3 git -C "$dest" fetch origin && git -C "$dest" checkout -q --detach "$pin_sha"; then
      return 0
    fi
  fi
  retry_cmd 3 bash -c "curl -LsSf '${archive_base}/${pin_sha}.tar.gz' | tar -xz --strip-components=1 -C '$dest'"
}

ensure_uv() {
  if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv package manager to ~/.local/bin..."
    retry_cmd 3 bash -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'
    export PATH="$HOME/.local/bin:$PATH"
  fi
}

TOTAL="${#SELECTED[@]}"
STEP=0

install_core() {
  local spec="py=3.12|$CORE_PKGS"
  local hash
  hash="$(compute_stamp "$spec")"
  if is_stamped "core" "$hash" "$STUDIO_DIR/.venv/bin/python"; then
    echo "[$STEP/$TOTAL] Studio core venv up to date (stamp verified)."
    return 0
  fi
  ensure_uv
  if [ ! -x "$STUDIO_DIR/.venv/bin/python" ]; then
    echo "[$STEP/$TOTAL] Creating studio venv (.venv, Python 3.12)..."
    retry_cmd 3 uv venv --python 3.12 "$STUDIO_DIR/.venv"
  else
    echo "[$STEP/$TOTAL] Updating studio venv packages..."
  fi
  # shellcheck disable=SC2086
  retry_cmd 3 uv pip install --python "$STUDIO_DIR/.venv/bin/python" $CORE_PKGS
  "$STUDIO_DIR/.venv/bin/python" - <<'PY'
import os, pathlib, imageio_ffmpeg
src = pathlib.Path(imageio_ffmpeg.get_ffmpeg_exe())
dst = pathlib.Path(".venv/bin/ffmpeg")
if dst.exists() or dst.is_symlink():
    dst.unlink()
os.symlink(src, dst)
PY
  write_stamp "core" "$hash"
}

install_mlxgen() {
  local spec="py=3.12|$MLXGEN_PKGS"
  local hash
  hash="$(compute_stamp "$spec")"
  if is_stamped "mlxgen" "$hash" "$STUDIO_DIR/.venv-mlxgen/bin/mlxgen"; then
    echo "[$STEP/$TOTAL] mlx-gen venv up to date (stamp verified)."
    return 0
  fi
  ensure_uv
  if [ ! -x "$STUDIO_DIR/.venv-mlxgen/bin/mlxgen" ]; then
    echo "[$STEP/$TOTAL] Creating isolated mlx-gen venv (.venv-mlxgen, Python 3.12)..."
    retry_cmd 3 uv venv --python 3.12 "$STUDIO_DIR/.venv-mlxgen"
    # shellcheck disable=SC2086
    if ! retry_cmd 3 uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" $MLXGEN_PKGS; then
      retry_cmd 3 uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" "git+https://github.com/lpalbou/mlx-gen.git" "opencv-python==4.14.0.94" "numpy==2.5.5" "pillow==13.0.0"
    fi
  else
    echo "[$STEP/$TOTAL] Ensuring mlx-gen image deps..."
    retry_cmd 3 uv pip install --python "$STUDIO_DIR/.venv-mlxgen/bin/python" "opencv-python==4.14.0.94" "numpy==2.5.5" "pillow==13.0.0" >/dev/null
  fi
  write_stamp "mlxgen" "$hash"
}

install_ltx() {
  local spec="py=3.12|ltx=$LTX_PIN_COMMIT"
  local hash
  hash="$(compute_stamp "$spec")"
  if is_stamped "ltx" "$hash" "$STUDIO_DIR/engines/ltx-2-mlx/.venv/bin/ltx-2-mlx"; then
    echo "[$STEP/$TOTAL] ltx-2-mlx runtime up to date (stamp verified)."
    return 0
  fi
  ensure_uv
  if [ ! -f "$STUDIO_DIR/engines/ltx-2-mlx/pyproject.toml" ]; then
    echo "[$STEP/$TOTAL] Fetching dgrauet/ltx-2-mlx (${LTX_PIN_COMMIT:0:12})..."
    fetch_pinned_repo \
      "$STUDIO_DIR/engines/ltx-2-mlx" \
      "https://github.com/dgrauet/ltx-2-mlx.git" \
      "https://github.com/dgrauet/ltx-2-mlx/archive" \
      "$LTX_PIN_COMMIT"
  else
    echo "[$STEP/$TOTAL] ltx-2-mlx repo already present; syncing..."
  fi
  if [ ! -x "$STUDIO_DIR/engines/ltx-2-mlx/.venv/bin/ltx-2-mlx" ] || [ "$SETUP_FORCE" = "1" ]; then
    (cd "$STUDIO_DIR/engines/ltx-2-mlx" && retry_cmd 3 uv sync --python 3.12)
  else
    echo "[$STEP/$TOTAL] ltx-2-mlx runtime already ready."
  fi
  write_stamp "ltx" "$hash"
}

install_sharp() {
  local spec="py=3.12|sharp=$SHARP_PIN_COMMIT|$SHARP_PKGS"
  local hash
  hash="$(compute_stamp "$spec")"
  if is_stamped "sharp" "$hash" "$STUDIO_DIR/engines/ml-sharp/.venv/bin/python"; then
    echo "[$STEP/$TOTAL] ml-sharp runtime up to date (stamp verified)."
    return 0
  fi
  ensure_uv
  if [ ! -f "$STUDIO_DIR/engines/ml-sharp/pyproject.toml" ]; then
    echo "[$STEP/$TOTAL] Fetching apple/ml-sharp (${SHARP_PIN_COMMIT:0:12})..."
    fetch_pinned_repo \
      "$STUDIO_DIR/engines/ml-sharp" \
      "https://github.com/apple/ml-sharp.git" \
      "https://github.com/apple/ml-sharp/archive" \
      "$SHARP_PIN_COMMIT"
  fi
  if [ ! -x "$STUDIO_DIR/engines/ml-sharp/.venv/bin/python" ] || [ "$SETUP_FORCE" = "1" ]; then
    echo "[$STEP/$TOTAL] Creating isolated ml-sharp venv (.venv, Python 3.12, zero CUDA)..."
    retry_cmd 3 uv venv --python 3.12 "$STUDIO_DIR/engines/ml-sharp/.venv"
    # shellcheck disable=SC2086
    retry_cmd 3 uv pip install --python "$STUDIO_DIR/engines/ml-sharp/.venv/bin/python" $SHARP_PKGS
    retry_cmd 3 uv pip install --python "$STUDIO_DIR/engines/ml-sharp/.venv/bin/python" -e "$STUDIO_DIR/engines/ml-sharp" --no-deps
  else
    echo "[$STEP/$TOTAL] ml-sharp runtime already ready."
  fi
  write_stamp "sharp" "$hash"
}

install_room360() {
  local spec="py=3.12|room360=pycolmap+brush-arm64"
  local hash
  hash="$(compute_stamp "$spec")"
  if is_stamped "room360" "$hash" "$STUDIO_DIR/engines/room360/bin/brush" && [ -x "$STUDIO_DIR/engines/room360/.venv/bin/python" ]; then
    echo "[$STEP/$TOTAL] room360 runtime (Brush Metal + pycolmap) up to date (stamp verified)."
    return 0
  fi
  ensure_uv
  mkdir -p "$STUDIO_DIR/engines/room360/bin"
  if [ ! -x "$STUDIO_DIR/engines/room360/.venv/bin/python" ] || [ "$SETUP_FORCE" = "1" ]; then
    echo "[$STEP/$TOTAL] Creating isolated room360 SfM venv (pycolmap, Python 3.12)..."
    retry_cmd 3 uv venv --python 3.12 "$STUDIO_DIR/engines/room360/.venv"
    retry_cmd 3 uv pip install --python "$STUDIO_DIR/engines/room360/.venv/bin/python" "pycolmap==4.2.1" "pillow==13.0.0"
  fi
  if [ ! -x "$STUDIO_DIR/engines/room360/bin/brush" ] || [ "$SETUP_FORCE" = "1" ]; then
    echo "[$STEP/$TOTAL] Fetching prebuilt Apple Silicon Metal Brush binary v0.3.0 (ArthurBrussee/brush)..."
    local brush_url
    brush_url="$(curl -fsSL "https://api.github.com/repos/ArthurBrussee/brush/releases/tags/v0.3.0" \
      | grep -Eo 'https://[^"]*aarch64-apple-darwin[^"]*\.(tar\.xz|tar\.gz|zip)' | head -n 1 || true)"
    if [ -n "$brush_url" ]; then
      local tmp_dir
      tmp_dir="$(mktemp -d)"
      local archive="$tmp_dir/brush_pkg"
      if retry_cmd 3 curl -fsSL "$brush_url" -o "$archive"; then
        case "$brush_url" in
          *.tar.xz) tar -xJf "$archive" -C "$tmp_dir" ;;
          *.tar.gz) tar -xzf "$archive" -C "$tmp_dir" ;;
          *.zip) unzip -oq "$archive" -d "$tmp_dir" ;;
        esac
        local found_bin
        found_bin="$(find "$tmp_dir" -type f \( -name "brush_app" -o -name "brush" \) | head -n 1 || true)"
        if [ -n "$found_bin" ]; then
          cp "$found_bin" "$STUDIO_DIR/engines/room360/bin/brush"
          chmod +x "$STUDIO_DIR/engines/room360/bin/brush"
        fi
      fi
      rm -rf "$tmp_dir"
    fi
  fi
  if [ -x "$STUDIO_DIR/engines/room360/bin/brush" ]; then
    write_stamp "room360" "$hash"
  else
    echo "ERROR: room360 was requested but the Brush v0.3.0 binary could not be auto-fetched." >&2
    echo "ERROR: Install it manually from https://github.com/ArthurBrussee/brush/releases/tag/v0.3.0" >&2
    echo "ERROR: into $STUDIO_DIR/engines/room360/bin/brush, then re-run setup." >&2
    exit 1
  fi
}

for comp in "${SELECTED[@]}"; do
  STEP=$((STEP + 1))
  case "$comp" in
    core) install_core ;;
    mlxgen) install_mlxgen ;;
    ltx) install_ltx ;;
    sharp) install_sharp ;;
    room360) install_room360 ;;
  esac
done

echo ""
echo "Setup complete! Download any model inside the app's Easy or Models tab."
