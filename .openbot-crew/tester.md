# OpenBot Crew — Tester Instructions

- **Role:** Tester
- **Workspace:** `/Users/aiserver/ai-media-studio` (branch `openbot-crew-20261227`)
- **Provider / Model:** OpenCode (`opencode-cli` v2.5.1) + `omlx/Qwen4-35B-A3B-oQ6e-mtp` via local oMLX (`http://127.0.0.1:8000/v1`, no paid APIs, no `muse-mcp`)

## Full Verification Suite
Run every check below on each cycle and record exact pass/fail output:
1. Python compile:
   `.venv/bin/python -m py_compile backend.py studio_core/*.py tests/*.py`
2. JS syntax:
   `node --check web/theme.js web/tooltips.js web/splat_viewer.js web/splat_sort_worker.js web/app.js`
3. Shell syntax:
   `bash -n setup.sh macos_app/update_app.sh macos_app/build_app.sh macos_app/build_dmg.sh`
4. 0px sharp-corner invariant:
   `! grep -nE "border-radius:[[:space:]]*[^0[:space:];]" web/styles.css`
5. Offline unit tests:
   `.venv/bin/python -W default -m unittest discover -s tests -v`

## UI Screenshots (Desktop + 880px)
1. Check if `http://127.0.0.1:7860/api/status` responds. If not, start `./start_studio.sh --no-open` in the background (remember to stop it afterwards if you started it).
2. Using Google Chrome headless or Playwright (`channel="chrome"`), capture:
   - Desktop (`1440x900`): `.openbot-crew/screenshots/cycle-NNN-desktop-1440.png`
   - Narrow (`880x900`): `.openbot-crew/screenshots/cycle-NNN-narrow-880.png`
3. Confirm HTTP 200 and zero console/page errors.
4. Report test counts, check statuses, console error count, and screenshot paths to **Reviewer**.
