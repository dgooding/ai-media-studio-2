#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
STUDIO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VERSION="1.0.0"
APP_PATH="/Applications/AI Media Studio.app"
DIST_DIR="$STUDIO_DIR/dist"
DMG_PATH="$DIST_DIR/AI-Media-Studio-${VERSION}-arm64.dmg"
STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT

# 1. Build fresh portable .app
chmod +x "$SCRIPT_DIR/build_app.sh"
"$SCRIPT_DIR/build_app.sh"

# 2. Stage DMG contents
mkdir -p "$DIST_DIR"
ditto "$APP_PATH" "$STAGE_DIR/AI Media Studio.app"
ln -s /Applications "$STAGE_DIR/Applications"

cat > "$STAGE_DIR/README.txt" <<'TXT'
AI Media Studio (Apple Silicon · Local MLX)
===========================================

Install
-------
1. Drag "AI Media Studio.app" into the "Applications" folder.
2. First launch: if macOS shows a warning about an unidentified developer,
   right-click "AI Media Studio.app" -> Open (one-time).

First-Time Setup
----------------
No AI models are bundled in this DMG to keep the download tiny.
- Zero Homebrew prerequisites needed (`ffmpeg` and `git` are NOT required).
  The app installs a bundled static ARM64 `ffmpeg` via `imageio-ffmpeg` and
  fetches `ltx-2-mlx` via tarball automatically when `git` is absent.
- On first launch, the app automatically installs the isolated Python/MLX
  runtimes into:
    ~/Library/Application Support/AI Media Studio/
- Once opened, click "Download Recommended Model" in the Easy tab, or open
  the Models tab to download any image, video, or enhancement model directly
  inside the app (FLUX.2 Klein 9B Uncensored, LTX-2.3 10eros + Gemma 3 12B,
  Z-Image Turbo, SeedVR2, etc.).

Quitting
--------
Press Cmd+Q (or close the window) to cleanly stop the local backend.
TXT

# 3. Create compressed read-only UDZO DMG
rm -f "$DMG_PATH"
hdiutil create \
  -volname "AI Media Studio" \
  -srcfolder "$STAGE_DIR" \
  -ov \
  -format UDZO \
  "$DMG_PATH"

echo "=== DMG Created ==="
ls -lh "$DMG_PATH"
shasum -a 256 "$DMG_PATH"
