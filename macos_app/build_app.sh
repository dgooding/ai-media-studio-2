#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
STUDIO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VERSION="${APP_VERSION:-1.6.0}"  # mirror APP_VERSION in studio_core/config.py
BUILD_NUMBER="${BUILD_NUMBER:-$(git -C "$STUDIO_DIR" rev-list --count HEAD 2>/dev/null || echo 1)}"
SIGN_IDENTITY="${SIGN_IDENTITY:--}"
RELEASE_BUILD="${RELEASE_BUILD:-0}"
# Accept RELEASE=1 as an alias for RELEASE_BUILD=1 (release gating)
RELEASE_MODE="${RELEASE:-$RELEASE_BUILD}"
APP_PATH="${APP_PATH:-/Applications/AI Media Studio.app}"
CONTENTS_DIR="$APP_PATH/Contents"
MACOS_DIR="$CONTENTS_DIR/MacOS"
RESOURCES_DIR="$CONTENTS_DIR/Resources"
STUDIO_BUNDLE_DIR="$RESOURCES_DIR/studio"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "=== Building AI Media Studio.app (portable, zero models bundled) ==="

# 0. Release gating: never silently ship ad-hoc/unnotarized release builds
if [ "$RELEASE_MODE" = "1" ] && [ "$SIGN_IDENTITY" = "-" ]; then
  echo "ERROR: RELEASE=1 but SIGN_IDENTITY is ad-hoc ('-')." >&2
  echo "ERROR: Release builds require a Developer ID Application identity." >&2
  echo "ERROR: Set SIGN_IDENTITY='Developer ID Application: ...' (see: security find-identity -v -p codesigning)." >&2
  exit 1
fi
if [ "$RELEASE_MODE" != "1" ] && [ "$SIGN_IDENTITY" = "-" ]; then
  echo "WARNING: Building with ad-hoc signature (no Developer ID). This build will trigger" >&2
  echo "WARNING: Gatekeeper prompts on other Macs and must NOT be distributed as a release." >&2
fi

# 1. Generate sharp monochrome + signal-accent AppIcon.icns
ICONSET_DIR="$TMP_DIR/AppIcon.iconset"
mkdir -p "$ICONSET_DIR"

"$STUDIO_DIR/.venv/bin/python" - "$ICONSET_DIR" <<'PY'
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

out_dir = Path(sys.argv[1])
master_size = 1024
img = Image.new("RGBA", (master_size, master_size), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)

pad = 64
draw.rectangle([pad, pad, master_size - pad, master_size - pad], fill=(13, 13, 15, 255), outline=(58, 58, 68, 255), width=14)
inset = 108
draw.rectangle([inset, inset, master_size - inset, master_size - inset], fill=(20, 20, 23, 255), outline=(39, 39, 45, 255), width=4)
draw.rectangle([master_size - inset - 210, inset, master_size - inset, inset + 42], fill=(10, 132, 255, 255))

font_paths = [
    "/System/Library/Fonts/SFNSMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]
font = None
for fp in font_paths:
    if Path(fp).exists():
        try:
            font = ImageFont.truetype(fp, 280)
            break
        except Exception:
            pass
if font is None:
    font = ImageFont.load_default()

text = "MLX"
bbox = draw.textbbox((0, 0), text, font=font)
tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
tx = (master_size - tw) // 2 - bbox[0]
ty = (master_size - th) // 2 - bbox[1] + 24
draw.text((tx, ty), text, fill=(243, 243, 245, 255), font=font)

sizes = [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]
for name, sz in sizes:
    resized = img.resize((sz, sz), Image.Resampling.LANCZOS)
    resized.save(out_dir / name, format="PNG")
PY

iconutil -c icns "$ICONSET_DIR" -o "$TMP_DIR/AppIcon.icns"

# 2. Create fresh bundle structure
rm -rf "$APP_PATH"
mkdir -p "$MACOS_DIR" "$RESOURCES_DIR" "$STUDIO_BUNDLE_DIR"
cp "$TMP_DIR/AppIcon.icns" "$RESOURCES_DIR/AppIcon.icns"

# 3. Bundle clean studio source (NO models, NO venvs, NO outputs, NO git)
mkdir -p "$STUDIO_BUNDLE_DIR/macos_app"
cp "$SCRIPT_DIR/update_app.sh" "$STUDIO_BUNDLE_DIR/macos_app/update_app.sh"
chmod +x "$STUDIO_BUNDLE_DIR/macos_app/update_app.sh"
cp "$STUDIO_DIR/backend.py" "$STUDIO_DIR/models.json" "$STUDIO_DIR/mcp_server.py" "$STUDIO_DIR/setup.sh" "$STUDIO_BUNDLE_DIR/"
chmod +x "$STUDIO_BUNDLE_DIR/setup.sh"
# Bundle legal notices into the .app (Contents/Resources/)
for legal_file in LICENSE THIRD_PARTY_NOTICES.md; do
  if [ -f "$STUDIO_DIR/$legal_file" ]; then
    cp "$STUDIO_DIR/$legal_file" "$RESOURCES_DIR/$legal_file"
  else
    echo "WARNING: $legal_file not found at repo root; skipping bundle copy." >&2
  fi
done
rsync -a --exclude='__pycache__' --exclude='*.pyc' --exclude='.DS_Store' "$STUDIO_DIR/web/" "$STUDIO_BUNDLE_DIR/web/"
rsync -a --exclude='__pycache__' --exclude='*.pyc' --exclude='.DS_Store' "$STUDIO_DIR/studio_core/" "$STUDIO_BUNDLE_DIR/studio_core/"

# Safety guard: ensure zero model weights leaked into the app bundle
MODEL_HITS="$(find "$APP_PATH" \( -name '*.safetensors' -o -name '*.gguf' -o -name '*.bin' \) | head -n 5 || true)"
if [ -n "$MODEL_HITS" ]; then
  echo "ERROR: Unexpected model weight files found in app bundle:"
  echo "$MODEL_HITS"
  exit 1
fi

# 4. Compile native Swift WKWebView host binary
swiftc -O \
  -framework Cocoa \
  -framework IOKit \
  -framework WebKit \
  -o "$MACOS_DIR/AIMediaStudio" \
  "$SCRIPT_DIR/main.swift"

# 5. Write Info.plist
DEV_CHECKOUT_PLIST=""
if [ "$RELEASE_MODE" != "1" ]; then
  DEV_CHECKOUT_PLIST="  <key>StudioDevCheckoutPath</key>
  <string>${STUDIO_DIR}</string>"
fi

cat > "$CONTENTS_DIR/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>AI Media Studio</string>
  <key>CFBundleDisplayName</key>
  <string>AI Media Studio</string>
  <key>CFBundleIdentifier</key>
  <string>com.local.ai-media-studio</string>
  <key>CFBundleExecutable</key>
  <string>AIMediaStudio</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>${VERSION}</string>
  <key>CFBundleVersion</key>
  <string>${BUILD_NUMBER}</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>LSMinimumSystemVersion</key>
  <string>14.0</string>
  <key>CFBundleURLTypes</key>
  <array>
    <dict>
      <key>CFBundleURLName</key>
      <string>AI Media Studio URL</string>
      <key>CFBundleURLSchemes</key>
      <array>
        <string>aimediastudio</string>
      </array>
    </dict>
  </array>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
  </dict>
${DEV_CHECKOUT_PLIST}
</dict>
</plist>
PLIST

# 6. Sign inner-out (executable first, then bundle; no deprecated --deep)
ENTITLEMENTS="$SCRIPT_DIR/entitlements.plist"
if [ "$SIGN_IDENTITY" = "-" ]; then
  codesign --force --sign - "$MACOS_DIR/AIMediaStudio"
  codesign --force --sign - "$APP_PATH"
else
  codesign --force --options runtime --timestamp --entitlements "$ENTITLEMENTS" --sign "$SIGN_IDENTITY" "$MACOS_DIR/AIMediaStudio"
  codesign --force --options runtime --timestamp --entitlements "$ENTITLEMENTS" --sign "$SIGN_IDENTITY" "$APP_PATH"
fi
codesign --verify --deep --strict "$APP_PATH"

echo "=== Installed and signed: $APP_PATH ==="
