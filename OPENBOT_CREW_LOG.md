# OpenBot Crew Log

## Environment & Safety Setup
- **Date initialized:** 2026-12-27
- **Repository:** `/Users/aiserver/ai-media-studio`
- **Branch:** `openbot-crew-20261227` (created from `studio-ui` @ `3ee2907`)
- **Backup tags:**
  - `backup/studio-ui-20261227` → `3ee2907` (clean base commit before crew branch)
  - `backup/wip-identity-lock-20261227` → `91b64a7` (snapshot commit preserving uncommitted identity-lock and WIP patches)
- **Preserved local backups (untracked, untouched):** `.models.json.lock`, `backend.py.bak-20261227-identity`, `models.json.bak-20261227-qwen2511`, `studio_core/omlx.py.bak-20261227-identity`, `studio_core/runner.py.bak-20261227-identity`, `web/app.js.bak-20261227-identity`
- **OpenBot version:** `v0.96.9` (`OpenBot-0.96.9-arm64.dmg` from `github.com/openbot-hub/openbot`, redirected from `nightly-labs/openbot`)
- **DMG SHA256 (verified):** `c7a96cb09ddbd4b80795ea212a58b2cc6129a889298b8132b45b9df8f4fd7c19`
- **Installed path:** `/Applications/OpenBot.app` (signed & notarized: `Developer ID Application: Akudama GmbH (ZTRDTUL87R)`)
- **Crew runtime:** OpenCode (`opencode-cli` v2.5.1, symlinked at `~/.local/bin/opencode`, `OPENBOT_OPENCODE_PATH` set via `launchctl`) + local oMLX `omlx/Qwen4-35B-A3B-oQ6e-mtp` (`http://127.0.0.1:8000/v1`)
- **Constraints:** No paid signup, no `muse-mcp`, do not touch or resume identity-lock work, preserve 0px `border-radius` invariant, local commits only (push only when tests + screenshots verified and authorized).
- **OpenBot first-launch status:** Awaiting Daniel's tap on OpenBot's first-launch onboarding ("Choose your language" → English → Continue →) and enabling **Local scripts** per agent if using OpenBot's CLI/automation loop. OpenBot already detected `opencode-cli` v2.5.1 as `available` (40 models listed).

## Baseline Verification
- `py_compile`, `node --check`, `bash -n`: PASS
- `unittest discover -s tests`: 78 tests OK (5.380s)

## Cycle Template
```markdown
### Cycle NNN — YYYY-MM-DD HH:MM
- **Finding / Goal:** <highest-value bug or improvement>
- **Files changed:** <paths>
- **Commit:** `<sha>` on `openbot-crew-20261227`
- **Tests:** `py_compile` / `node --check` / `bash -n` / 0px CSS / `<N>` unit tests PASS
- **Screenshots:** `.openbot-crew/screenshots/cycle-NNN-desktop-1440.png`, `.openbot-crew/screenshots/cycle-NNN-narrow-880.png` (console errors: 0)
- **Reviewer:** `APPROVED` (<summary>)
```

## Cycles
_(No crew cycles executed yet — pending OpenBot onboarding tap / planner decision on Cycle 1.)_
