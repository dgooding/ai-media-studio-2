#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
STUDIO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VERSION="${APP_VERSION:-1.5.0}"
SIGN_IDENTITY="${SIGN_IDENTITY:--}"
NOTARY_PROFILE="${NOTARY_PROFILE:-}"
APP_PATH="${APP_PATH:-/Applications/AI Media Studio.app}"
DIST_DIR="${DIST_DIR:-$STUDIO_DIR/dist}"
DMG_PATH="${DMG_PATH:-$DIST_DIR/AI-Media-Studio-${VERSION}-arm64.dmg}"
STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT

# 1. Build fresh portable .app
chmod +x "$SCRIPT_DIR/build_app.sh"
APP_VERSION="$VERSION" APP_PATH="$APP_PATH" SIGN_IDENTITY="$SIGN_IDENTITY" "$SCRIPT_DIR/build_app.sh"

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

if [ -n "$NOTARY_PROFILE" ]; then
  echo "=== Notarizing and stapling .app with profile: $NOTARY_PROFILE ==="
  APP_ZIP="$STAGE_DIR/AI-Media-Studio-app.zip"
  ditto -c -k --keepParent "$STAGED_APP" "$APP_ZIP"
  xcrun notarytool submit "$APP_ZIP" --keychain-profile "$NOTARY_PROFILE" --wait
  xcrun stapler staple "$STAGED_APP"
  rm -f "$APP_ZIP"
fi

if grep -R -q "/Users/aiserver" "$STAGED_APP"; then
  echo "ERROR: Personal developer path leaked into staged DMG app:"
  grep -R -n "/Users/aiserver" "$STAGED_APP" | head -n 10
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

if [ -n "$NOTARY_PROFILE" ]; then
  echo "=== Notarizing and stapling DMG with profile: $NOTARY_PROFILE ==="
  xcrun notarytool submit "$DMG_PATH" --keychain-profile "$NOTARY_PROFILE" --wait
  xcrun stapler staple "$DMG_PATH"
fi

echo "=== DMG Created ==="
ls -lh "$DMG_PATH"
shasum -a 256 "$DMG_PATH" | tee "${DMG_PATH}.sha256"
