# Release Signing & Notarization Guide

AI Media Studio ships with an ad-hoc signature by default so local builds run without an Apple Developer account. To publish a Gatekeeper-clean commercial DMG (no right-click → Open prompt), sign with a **Developer ID Application** certificate and notarize via `notarytool`.

## 1. Store Apple Notary Credentials (one-time)

Using an App Store Connect API key (recommended for CI and local release builds):

```bash
xcrun notarytool store-credentials "ai-media-studio-notary" \
  --key /path/to/AuthKey_XXXXXXXXXX.p8 \
  --key-id "XXXXXXXXXX" \
  --issuer "00000000-0000-0000-0000-000000000000"
```

Confirm your Developer ID identity name:

```bash
security find-identity -v -p codesigning
```

## 2. Build, Sign, Notarize & Staple the DMG

`macos_app/build_dmg.sh` strips the local `StudioDevCheckoutPath` key from the staged `.app`, signs with hardened runtime + timestamp, checks that no personal developer paths leaked into the bundle, notarizes, and staples the DMG in one command:

```bash
APP_VERSION=1.5.1 \
SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)" \
NOTARY_PROFILE="ai-media-studio-notary" \
/bin/bash macos_app/build_dmg.sh
```

Output: `dist/AI-Media-Studio-1.5.1-arm64.dmg` (with SHA-256 printed at the end, plus a `.sha256` sidecar file).

## 3. Verify Gatekeeper Acceptance

```bash
xcrun stapler validate dist/AI-Media-Studio-1.5.1-arm64.dmg
hdiutil attach dist/AI-Media-Studio-1.5.1-arm64.dmg -nobrowse -readonly -mountpoint /tmp/ams_verify
spctl -a -vvv -t exec "/tmp/ams_verify/AI Media Studio.app"
hdiutil detach /tmp/ams_verify
```

Expected: `accepted` with `source=Notarized Developer ID`.
