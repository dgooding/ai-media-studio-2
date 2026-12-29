#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
STUDIO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VERSION="${APP_VERSION:-1.6.0}"  # mirror APP_VERSION in studio_core/config.py
SIGN_IDENTITY="${SIGN_IDENTITY:--}"
RELEASE_MODE="${RELEASE:-0}"
APP_PATH="${APP_PATH:-/Applications/AI Media Studio.app}"
DIST_DIR="${DIST_DIR:-$STUDIO_DIR/dist}"
DMG_PATH="${DMG_PATH:-$DIST_DIR/AI-Media-Studio-${VERSION}-arm64.dmg}"
STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT

# Ad-hoc distribution: no Apple Developer ID / notarization required.
# 1. Build fresh portable .app
chmod +x "$SCRIPT_DIR/build_app.sh"
APP_VERSION="$VERSION" APP_PATH="$APP_PATH" SIGN_IDENTITY="$SIGN_IDENTITY" RELEASE="$RELEASE_MODE" "$SCRIPT_DIR/build_app.sh"

# 2. Stage DMG contents (strip dev checkout key and verify zero personal paths)
mkdir -p "$DIST_DIR"
STAGED_APP="$STAGE_DIR/AI Media Studio.app"
ditto "$APP_PATH" "$STAGED_APP"
/usr/libexec/PlistBuddy -c "Delete :StudioDevCheckoutPath" "$STAGED_APP/Contents/Info.plist" 2>/dev/null || true
ENTITLEMENTS="$SCRIPT_DIR/entitlements.plist"
if [ "$SIGN_IDENTITY" = "-" ]; then
  codesign --force --sign - "$STAGED_APP/Contents/MacOS/AIMediaStudio"
  codesign --force --sign - "$STAGED_APP"
else
  codesign --force --options runtime --timestamp --entitlements "$ENTITLEMENTS" --sign "$SIGN_IDENTITY" "$STAGED_APP/Contents/MacOS/AIMediaStudio"
  codesign --force --options runtime --timestamp --entitlements "$ENTITLEMENTS" --sign "$SIGN_IDENTITY" "$STAGED_APP"
fi
codesign --verify --deep --strict "$STAGED_APP"


# Catch any personal macOS home path leak (e.g. /Users/aiserver, /Users/jdoe)
LEAK_RE="/Users/[A-Za-z0-9._-]+"
if grep -R -q -E "$LEAK_RE" "$STAGED_APP"; then
  echo "ERROR: Personal developer path leaked into staged DMG app:"
  grep -R -n -E "$LEAK_RE" "$STAGED_APP" | head -n 10 || true
  exit 1
fi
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
shasum -a 256 "$DMG_PATH" | tee "${DMG_PATH}.sha256"
