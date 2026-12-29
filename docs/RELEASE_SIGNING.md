# Release signing — ad-hoc, no Apple Developer account

AI Media Studio ships ad-hoc signed. No Developer ID, no notarization, no Apple Developer Program enrollment required.

```sh
RELEASE=1 macos_app/build_dmg.sh
```

`RELEASE=1` only strips the dev checkout path. First launch on another Mac: right-click **AI Media Studio** → **Open** once. DMG ships with `.sha256`; updater verifies it.
