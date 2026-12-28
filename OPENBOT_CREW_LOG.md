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
- **Crew runtime:** OpenCode (`opencode-cli` v2.5.1, symlinked at `~/.local/bin/opencode`, `OPENBOT_OPENCODE_PATH` set via `launchctl`) + local oMLX **`omlx/Qwen4-35B-A3B-oQ6e-mtp`** (`http://127.0.0.1:8000/v1`) — explicitly **NOT** `NemoChonk-Nano-95B-A7B-Uncensored-oQ3e-mtp`. Pinned top-level `model` and `small_model` to `omlx/Qwen4-35B-A3B-oQ6e-mtp` in both `~/.config/opencode/opencode.jsonc` and repo `opencode.json` (plus `default_agent: "builder"` in repo `opencode.json`), matching `oh-my-opencode-slim.json` preset `local-offline` and `local-llm` MCP (`OMLX_MODEL` default).
- **Constraints:** No paid signup, no `muse-mcp`, do not touch or resume identity-lock work, preserve 0px `border-radius` invariant, local commits only (push only when tests + screenshots verified and authorized).
- **OpenBot first-launch status:** Onboarding completed 2026-12-27 evening (signed in, no paid setup). Builder/Tester on Qwen4, Reviewer on Gemini Neon High, free DeepSeek/Nemotron overflow configured in `opencode.json`. Daniel approved free-model parallel work + an Orchestrator bot (Gemini Neon High in OpenBot; DeepSeek-free fallback in OpenCode) — see `.openbot-crew/orchestrator.md`. This supersedes the earlier local-only rule that Reviewer flagged in Cycle 002; NVIDIA/Gemini provider entries use env-var keys only, no secrets in repo.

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

### Cycle 001 — 2026-12-27 19:54 MST
- **Transport / Model:** Builder & Reviewer via local oMLX `Qwen4-35B-A3B-oQ6e-mtp` (`http://127.0.0.1:8000/v1`, `local-llm` MCP — same engine configured in OpenCode `opencode.json` for `builder`/`tester`/`reviewer`); Tester via `.openbot-crew/run_tester.sh` + headless Chrome CDP `.openbot-crew/capture_ui.mjs`. OpenBot v0.96.9 left untouched on first-launch onboarding awaiting Daniel's tap.
- **Finding / Goal:** At `880x900` narrow viewport in Easy Mode, `.smp-topbar`'s right-side `Commands ⌘K` button overlapped and clipped the green `■ Private · On-Device` (`.smp-privacy`) pill because `@media (max-width: 820px)` hid it too late. Also hardened `capture_ui.mjs` to assert zero bounding-box overlap between `.smp-brand > *` and `.smp-top-actions` and zero horizontal overflow.
- **Files changed:** `web/styles.css`, `.openbot-crew/capture_ui.mjs` (identity-lock untouched; 0px corners preserved)
- **Commit:** `f516988` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `78/78` unittest OK (4.619s)
- **Screenshots:** `.openbot-crew/screenshots/cycle-001-desktop-1440.png` (248,965 B, `overflow: false`, `topbarOverlaps: []`), `.openbot-crew/screenshots/cycle-001-narrow-880.png` (205,093 B, `overflow: false`, `topbarOverlaps: []`); HTTP 200, console errors: 0, page errors: 0.
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 1 minor non-blocking follow-up: `headerHeight: 0` because `querySelector('.smp-topbar, header, .topbar')` matched hidden Studio `<header class="topbar">` first in DOM order)

### Cycle 002 — 2026-12-27 20:25 MST
- **Finding / Goal:** Cycle 001's open reviewer follow-up: `capture_ui.mjs` reported `headerHeight: 0` because `querySelector('.smp-topbar, header, .topbar')` matched the hidden Studio `<header class="topbar">` (web/index.html:16, `display:none` in Simple mode) before the visible `.smp-topbar`, silently disabling the topbar regression check. Audit also smoke-tested the live backend (status/models/presets/storage/version/diagnostics all 200, thumb path-traversal 404, 0 server errors) and the UI at both viewports (0 console/page errors, no overflow) — no higher-value product defect found.
- **Files changed:** `.openbot-crew/capture_ui.mjs` (select first candidate with bounding height > 0; add `headerHeight > 0` to the `ok` gate at both viewports; identity-lock untouched)
- **Commit:** `ff9882d` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `78/78` unittest OK (4.335s) / `TESTER_ALL_OK cycle=002`
- **Screenshots:** `.openbot-crew/screenshots/cycle-002-desktop-1440.png` (248,965 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`), `.openbot-crew/screenshots/cycle-002-narrow-880.png` (205,093 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`); HTTP 200, console errors: 0, page errors: 0.
- **Reviewer:** `APPROVED` (selector change correct; ok-gate cannot false-fail since `.smp-topbar` is hard 56px; no scope creep; 1 pre-existing non-blocking backlog nit: in studio mode the overlap check only inspects Simple-mode `.smp-brand`/`.smp-top-actions`)

### Cycle 003 — Backend Lane #1 — 2026-12-27 21:27 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** `/outputs/` static deny-list bypass (`backend.py:181-199`) allowed `GET /outputs//history.json`, `/outputs/%2fhistory.json`, traversal variants, and macOS APFS case-insensitive variants (`HISTORY.JSON`, `BLIND_H2_FIX.LOG`) to serve 200 with `Cache-Control: public`.
- **Files changed:** `backend.py`, `tests/test_outputs_denylist.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `5b62c9b` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `10/10` targeted denylist + `106/106` full unittest OK (6.636s)
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 1 minor non-blocking duplicate test nit at `tests/test_outputs_denylist.py:70-72`)

### Cycle 003 — UI Lane #1 — 2026-12-27 21:28 MST
- **Transport / Model:** Nemotron (`opencode/nemotron-3.5-lightning-free`) UI writer; Tester `.openbot-crew/run_tester.sh 003`; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Empty `alt=""` on thumbnails/3D/gallery cards (`web/app.js:1066,3081,3637`) and missing WCAG 2.5.3 Label-in-Name `aria-label`s on Stop and LTX quantization buttons (`web/index.html:68,132-133`). Caught and fixed a draft `item.prompt` `ReferenceError` at `web/app.js:3637` before merge.
- **Files changed:** `web/app.js`, `web/index.html` (identity-lock untouched; 0px corners preserved)
- **Commit:** `5fec172` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `94/94` (`run_tester.sh 003`, 5.044s) + `106/106` full unittest OK (6.636s) / `TESTER_ALL_OK cycle=003`
- **Screenshots:** `.openbot-crew/screenshots/cycle-003-desktop-1440.png` (248,965 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`), `.openbot-crew/screenshots/cycle-003-narrow-880.png` (205,093 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`); HTTP 200, console errors: 0, page errors: 0.
- **Reviewer:** `APPROVED` (0 blocking, 0 major; minor backlog note: two remaining `alt=""` thumbnails at `web/app.js:4059,4151`)

### Cycle 004 — Catalog #1 — 2026-12-27 21:31 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** `repo_id` regex allowed `.`/`..` segments in `add_custom_model`, `import_discovered_model`, and `_inspect_repo_cache` (`studio_core/catalog.py`), allowing candidate paths outside `MODELS_DIR`/`HF_HUB_CACHE`.
- **Files changed:** `studio_core/catalog.py`, `tests/test_catalog_repo_id.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `641c8a5` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `7/7` targeted + `114/114` full unittest OK
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 2 minor nits folded into Catalog #2: `re.fullmatch` for trailing newline, `(repo_id or "").strip()`)

### Cycle 004 — DB #3 — 2026-12-27 21:31 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** `_ensure_schema` migration backup copied raw `studio_index.db` bytes in WAL mode, omitting `-wal`/`-shm` rows. Switched to `sqlite3.Connection.backup()` with clean handle close and error cleanup.
- **Files changed:** `studio_core/db.py`, `tests/test_db_backup.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `ee9b5e7` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `2/2` targeted + `114/114` full unittest OK
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 1 minor nit: sibling `.tmp` + `os.replace` for SIGKILL atomicity)

### Cycle 003 — Backend Lane #4 — 2026-12-27 21:33 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Trash pruning deleted expired files without persisting index; restore could resurrect dangling or escaped entries; >100 deletes orphaned files; `delete_history_item` raced outside `_HISTORY_LOCK`; `deleted_ts` parsing crashed on corrupt values.
- **Files changed:** `studio_core/runner.py`, `tests/test_trash_persistence.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `6997695` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `13/13` targeted + `114/114` full unittest OK (`TESTER_ALL_OK cycle=004`)
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (all 5 prior findings resolved; 1 minor non-blocking nit at `studio_core/runner.py:508`)

### Cycle 004 — oMLX #4 — 2026-12-27 21:33 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** `offload_omlx_if_needed` interpolated model IDs unquoted in admin unload URLs and fell through to `launchctl bootout` after partial unload or hot-cache clear errors (plus fixed empty-parens all-failed fallback).
- **Files changed:** `studio_core/omlx.py`, `tests/test_omlx_unload_safety.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `1c7c1ac` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `4/4` new + `5/5` existing oMLX tests + `114/114` full unittest OK
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (2 minor non-blocking nits folded into oMLX #5: skip `hot-cache/clear` when `not admin_unloaded`, subtract failed unloads from `freed_gb`)

### Cycle 004 — UI Lane #2 — 2026-12-27 21:33 MST
- **Transport / Model:** Nemotron (`opencode/nemotron-3.5-lightning-free`) UI writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** `.openbot-crew/capture_ui.mjs` only checked Simple-mode `.smp-brand` vs `.smp-top-actions` overlaps (Cycle 002 reviewer nit). Added Studio-mode `<header class="topbar">` pairwise overlap check across `.brand`, `.top-nav`, `.top-right` when `.smp-top-actions` is hidden (`0x0`).
- **Files changed:** `.openbot-crew/capture_ui.mjs` (identity-lock untouched; 0px corners preserved)
- **Commit:** `9fe0910` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `node --check .openbot-crew/capture_ui.mjs` OK / `TESTER_ALL_OK cycle=004` (`114/114` unittest OK)
- **Screenshots:** `.openbot-crew/screenshots/cycle-004-desktop-1440.png` (248,965 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`), `.openbot-crew/screenshots/cycle-004-narrow-880.png` (205,093 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`); HTTP 200, console errors: 0, page errors: 0.
- **Reviewer:** `APPROVED` (0 blocking, 0 major)

### Cycle 004 — Catalog #2 — 2026-12-27 21:37 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** `clean_incomplete_downloads` and `delete_model_cache` lacked stale-mtime / active-job guards (could corrupt active HF downloads or delete in-use models). Also folded Catalog #1 nits (`re.fullmatch`, `(repo_id or "").strip()`). Updated `tests/test_v130_efficiency.py:123` to backdate `abc.incomplete` by 1200s.
- **Files changed:** `studio_core/catalog.py`, `tests/test_catalog_cleanup_safety.py`, `tests/test_v130_efficiency.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `cfac6a9` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `10/10` new + `24/24` targeted + `Ran 136 tests` OK
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; deferred follow-up: `backend.py:926` `except RuntimeError -> HTTP 409`; 2 minor nits at `catalog.py:1397,1434`)

### Cycle 004 — oMLX #5 — 2026-12-27 21:39 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Fired `_run_scheduled_restore` timer could race and clear a newer `_restore_timer` handle or run after cancel/reschedule. Added monotonic `_restore_gen` counter under `_restore_lock`, plus folded oMLX #4 nits (skip `hot-cache/clear` when `not admin_unloaded`; sum `admin_unloaded` sizes for `freed_gb`).
- **Files changed:** `studio_core/omlx.py`, `tests/test_omlx_restore_timer.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `c89296b` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `16/16` targeted oMLX + `136/136` full unittest OK
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major)

### Cycle 005 — Backend Lane #2 — 2026-12-27 21:39 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** `_prune_old_uploads` and `reclaim_storage` deleted still-referenced uploads and missed `room_*`/`video_*`/`_first.png`/`_last.png`/`splat_*` prefixes. Added shared `collect_referenced_upload_paths()` across history + `.trash/index.json` (fail-closed on corrupt JSON), symlink/containment guards, and managed-prefix reclamation.
- **Files changed:** `backend.py`, `studio_core/runner.py`, `tests/test_wave3_storage_and_safety.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `4aad70c` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `10/10` targeted + `136/136` full unittest OK
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 1 minor non-blocking nit folded into Backend #5: `backend.py:1267` `or not f.is_file()`)

### Cycle 005 — UI Lane #3 — 2026-12-27 21:41 MST
- **Transport / Model:** Nemotron (`opencode/nemotron-3.5-lightning-free`) UI writer (parenthesis + `kind === 'VIDEO'` polish by Orchestrator); Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Remaining 2 `alt=""` thumbnails in Simple Mode (`web/app.js:4059,4151`). Replaced with escaped `item.prompt` and media-aware fallback matching `simpleItemKind(item)` (`'3D'`, `'VIDEO'`, `'PHOTO'`).
- **Files changed:** `web/app.js` (identity-lock untouched; 0px corners preserved)
- **Commit:** `dcf7eab` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `node --check web/app.js` OK / `TESTER_ALL_OK cycle=005` (`136/136` unittest OK)
- **Screenshots:** `.openbot-crew/screenshots/cycle-005-desktop-1440.png` (248,965 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`), `.openbot-crew/screenshots/cycle-005-narrow-880.png` (205,093 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`); HTTP 200, console errors: 0, page errors: 0.
- **Reviewer:** `APPROVED` (0 blocking, 0 major)

### Cycle 005 — Backend Lane #5 — 2026-12-27 21:44 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** SSE stream reconnects at/past terminal `_seq` or for missing jobs hung open, oversized/non-ASCII `Last-Event-ID` headers risked 500s, `delete_model_cache` needed HTTP 409 mapping on `RuntimeError`, and `_prune_old_uploads` needed `not f.is_file()` guard. Hardened `runner.py` subscribe/unsubscribe, `backend.py` SSE validation/headers + `disconnect` check, `backend.py:927-928`, and `backend.py:1269`.
- **Files changed:** `backend.py`, `studio_core/runner.py`, `tests/test_sse_events.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `38fba6c` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `node --check` OK / `bash -n` OK / `ZERO_NONZERO_BORDER_RADIUS_OK` / `7/7` new + `149/149` full unittest OK
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 1 harmless nit at `runner.py:1269-1276` omitting `seq` on terminal `last_event_id == 0` branch)

### Cycle 006 — Room360 #1 — 2026-12-27 21:44 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Hardened Room360 frame extraction/SfM readiness: `find_ffmpeg_bin()` fallback, `sfm_ready = bool(sfm_py)`, and per-call `mkdtemp` `_raw_frames` cleaned up in `finally`.
- **Files changed:** `studio_core/room360.py`, `tests/test_room360_safety.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `1c30ecd` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `6/6` new + `149/149` full unittest OK
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 1 non-blocking nit: `subprocess.run` at `room360.py:484,509` has no timeout)

### Cycle 006 — Backend #3 (config.py) — 2026-12-27 21:50 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** `load_config()` previously called `save_config(defaults)` in its `except` block, risking wiping user settings/token on corrupt JSON or transient `OSError`. Made `load_config()` return read-only defaults on corrupt/non-dict/symlink/unreadable `config.json` without logging raw contents, kept fresh-install `0600` creation guarded against `OSError`, and made `save_config()` preserve exact corrupt raw bytes to an atomic `0600` `.corrupt.<ts>.<rand>.bak` sibling before `os.replace`.
- **Files changed:** `studio_core/config.py`, `tests/test_config_corrupt_safety.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `428c921` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `7/7` new + `12/12` targeted + `169/169` full unittest OK
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 2 harmless nits: `atomic_write_json` opens tmp before `chmod(0o600)`, `_backup_corrupt_config` runs outside `flock`)

### Cycle 006 — Backend #2 (splat_post.py) — 2026-12-27 21:51 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Unbounded `gz.read()` exposed `validate_splat_file`/`decode_spz` (and `render_splat_preview_png`) to gzip bombs, and SPZ header/payload checks diverged (v3 accepted in validate only, invalid `sh_deg` mapped to 0, trailing bytes allowed in decode). Added `MAX_SPZ_DECOMPRESSED_BYTES` (256 MiB) + `_read_gzip_bounded` and unified `_validate_spz_payload` (v2 only, `num_points > 0`, `sh_deg in (0,1,2,3)`, `frac_bits <= 24`, exact payload byte length).
- **Files changed:** `studio_core/splat_post.py`, `tests/test_splat_spz_safety.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `60874fb` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `5/5` new + `18/18` + `4/4` targeted + `169/169` full unittest OK
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 1 harmless nit: `_read_gzip_bounded` assumes `max_bytes > 0`)

### Cycle 006 — Backend Lane #3 (world endpoints) — 2026-12-27 21:56 MST
- **Transport / Model:** DeepSeek (`opencode/deepseek-v4.1-flash-free`) backend writer + Orchestrator test-cleanup fix; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** World export/convert/clean needed concurrency guards, strict frame/base64 payload caps, `OUTPUTS_DIR` containment, and non-destructive versioned outputs while keeping synchronous UI contracts. Added `JOB_MANAGER` + `_WORLD_OP_LOCK` 409 guards, `asyncio.to_thread` offload, 6..180 frame / 4MB+128MB pre-decode 413 caps, strict data URL + `validate=True`, versioned atomic `clean_splat_file`/`convert_splat_to_spz` outputs, and versioned-artifact cleanup in `test_v150_3dgs_room.py` and `test_uploads_video_ply_and_plus.py`.
- **Files changed:** `backend.py`, `studio_core/runner.py`, `tests/test_world_endpoints_safety.py`, `tests/test_v150_3dgs_room.py`, `tests/test_uploads_video_ply_and_plus.py` (identity-lock untouched; 0px corners preserved)
- **Commit:** `e5c3187` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `8/8` new + `169/169` full unittest OK / `ZERO_OUTPUT_LEAKS_OK`
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major)

### Cycle 006 — UI Lane #4 (splat_viewer.js) — 2026-12-27 21:56 MST
- **Transport / Model:** Nemotron (`opencode/nemotron-3.5-lightning-free`) draft + Orchestrator 4-bug fix; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Align viewer SPZ validation with backend v2-only decoder and protect async `loadUrl` from mid-fetch `dispose()` or stale races. Enforced `version === 2`, `count > 0`, `shDegree in (0..3)`, `fracBits <= 24`, exact byte length, shared `parsed.restN`, HTTP `!resp.ok` throw, post-parse state assignment, and `disposed || seq !== this._loadSeq` guards after each `await`.
- **Files changed:** `web/splat_viewer.js` (identity-lock untouched; 0px corners preserved)
- **Commit:** `525e0d2` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `node --check web/splat_viewer.js` OK / inline Node VM functional checks OK (12 valid + 10 invalid + 3 `loadUrl` guards) / `TESTER_ALL_OK cycle=006` (`169/169` unittest OK)
- **Screenshots:** `.openbot-crew/screenshots/cycle-006-desktop-1440.png` (248,965 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`), `.openbot-crew/screenshots/cycle-006-narrow-880.png` (205,093 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`); HTTP 200, console errors: 0, page errors: 0.
- **Reviewer:** `APPROVED` (0 blocking, 0 major)

### Fallback Event — OpenCode Shared Free Cap — 2026-12-27 22:00 MST
- **Provider / Error:** `opencode` `provider.free-limit` HTTP `429` (6 hits from `21:50:56` to `21:53:17 MST`; models hit: `hy4-flash-free`, `mimo-v2.6-flash-free`, `muse-ember-1.1-free`).
- **Reset ETA:** `22:51:47` to `23:02:57 MST` (per `.openbot-crew/usage-cap.json`). After reset, verify 1 real reply before launching a 2nd free writer (max 2 concurrent free writers).
- **Observed usage (`usage.py`):** `11,687,970` total (`1,436,590` no-cache) across 336 OpenCode msgs in the 1h prior to first hit. Evening totals: DeepSeek `9,028,824`, Nemotron `2,973,930`, oMLX Qwen4 `6,289,779`.
- **Routing applied (`cb3a51a`):** DeepSeek, Nemotron, Security, Docs-UX, and Perf-Tests marked `QUEUED`/held with zero retry loops. Local Qwen4 Builder actively running top PRE-CLEARED item Cycle 007 #1 (`studio_core/photo_finish.py` + `tests/test_photo_finish_safety.py`), Tester reserved on Qwen4 slot 2, Gemini Reviewer idle conserving quota; streamlined 3-bot local mode ready if Gemini caps.

### Cycle 007 — Backend #1 (photo_finish.py) — 2026-12-27 22:08 MST
- **Transport / Model:** Local Qwen4 Builder (`Qwen4-35B-A3B-oQ6e-mtp`) while OpenCode free pool cools down; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Harden `photo_finish.py` against RGBA/LA-to-JPEG crashes, lost ICC/alpha/EXIF orientation, and non-atomic overwrites. Captured `icc_profile` before `exif_transpose`, extracted alpha for RGBA/LA/PA and palette-P `transparency` (re-attached only for `.png`/`.webp`/`.tif`/`.tiff`), preserved `icc_profile` and JPEG `quality=95`, closed `Image.open` before atomic sibling `.tmp` + `os.replace` with cleanup on failure, and kept `strength=0` no-op.
- **Files changed:** `studio_core/photo_finish.py`, `tests/test_photo_finish_safety.py` (identity-lock untouched)
- **Commit:** `d72b617` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `10/10` new + `2/2` regression + `179/179` full unittest OK / `ZERO_OUTPUT_LEAKS_OK`
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 2 non-blocking low nits: fixed `<name>.tmp` sibling instead of unique temp file, and suffix check runs after filter chain)
- **Free pool status:** All OpenCode free lanes held with zero retries through `22:52-23:03 MST` reset window.

### Cycle 007 — Backend #2 (sharp_predict.py) — 2026-12-27 22:20 MST
- **Transport / Model:** Local Qwen4 Builder (`Qwen4-35B-A3B-oQ6e-mtp`) draft + Orchestrator fixes for Reviewer's `sys.modules` isolation finding and 2 low nits; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Default `--device` to `"default"` (cuda/mps/cpu fallback, explicit unavailable fails fast), validate input/checkpoint/output-dir and resolve device before creating parent dirs or importing `sharp`, write PLY atomically via unique `tempfile.mkstemp` sibling + `os.replace`, and keep `sys.modules` clean after stubbed tests via `mock.patch.dict` + `addCleanup`.
- **Files changed:** `studio_core/sharp_predict.py`, `tests/test_sharp_predict_safety.py` (identity-lock untouched)
- **Commit:** `839eecc` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `11/11` new + `190/190` full unittest OK / `SYS_MODULES_CLEAN_OK` / `ZERO_OUTPUT_LEAKS_OK`
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major, 0 remaining nits)
- **Free pool status:** All OpenCode free lanes held with zero retries through `22:52-23:03 MST` reset window.

### Cycle 007 — Backend #3 (photo_enhance.py) — 2026-12-27 22:28 MST
- **Transport / Model:** Local Qwen4 Builder (`Qwen4-35B-A3B-oQ6e-mtp`) draft + Orchestrator pre-review cleanup (unique `tempfile.mkstemp` sibling temps and `studio_core.photo_enhance` teardown); Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Prevent blank/flat-source `sharpness_gain_pct` spikes, create nested `metrics_json` parent directories, and make PNG and fsynced JSON writes atomic via unique `tempfile.mkstemp` sibling + `os.replace` with `BaseException` cleanup (`_fuse_neural` and `MLXGEN_PYTHON` imports untouched). Cycle 007 is now complete.
- **Files changed:** `studio_core/photo_enhance.py`, `tests/test_photo_enhance_safety.py` (identity-lock untouched)
- **Commit:** `319bde8` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `7/7` new + `197/197` full unittest OK / `SYS_MODULES_CLEAN_OK` / `ZERO_OUTPUT_LEAKS_OK`
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major, 0 nits)
- **Free pool status:** All OpenCode free lanes held with zero retries through `22:52-23:03 MST` reset window.

### Cycle 008 — Backend #1 (catalog.py) — 2026-12-27 22:55 MST
- **Transport / Model:** Local Qwen4 Builder (`Qwen4-35B-A3B-oQ6e-mtp`) while OpenCode free pool cools down; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Prevent corrupt/non-list/symlink `models.json` overwrite data loss (read-only defaults on load, unique `0o600` `.corrupt.<ts>.<rand>.bak` on save), serialize RMW with `_CATALOG_LOCK`, protect missing `repo_id` and null HF metadata (`_safe_int`), guard `delete_model_cache` with `_DELETE_CACHE_LOCK` + symlink check + all-targets `_has_fresh_incomplete` + pre-rmtree active-job re-check, and handle `OSError` during snapshot `stat()`.
- **Files changed:** `studio_core/catalog.py`, `tests/test_catalog_safety.py`, `tests/test_catalog_cleanup_safety.py` (identity-lock untouched)
- **Commit:** `6dd78ee` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `30/30` catalog tests (20 new) + `217/217` full unittest OK / `ZERO_OUTPUT_LEAKS_OK` / `MODELS_JSON_UNTOUCHED_OK`
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 3 non-blocking low nits: `snaps: list[Path]` annotation at `:1377`, `isinstance(eid, str) and eid.strip()` guard at `:1081`, and two test-setup nits in `test_catalog_safety.py:246-252,:288`)
- **Free pool status:** Holding all OpenCode free lanes through `23:03 MST` latest reset estimate before probing one queued lane.

### Cycle 008 — Backend #2 (db.py) — 2026-12-27 23:02 MST
- **Transport / Model:** Local Qwen4 Builder (`Qwen4-35B-A3B-oQ6e-mtp`) while OpenCode free pool cools down; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Batch `sync_history_to_db` into a single `_connect` / single-commit transaction with rollback-on-exception and 0-connection empty/invalid short-circuit (sharing `_upsert_asset_on_conn` with `upsert_asset`), and guard `find_duplicate_asset` against `None`, bool, negative, and non-numeric seeds.
- **Files changed:** `studio_core/db.py`, `tests/test_db_safety.py` (identity-lock untouched)
- **Commit:** `bd94a20` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `18/18` DB tests (9 new) + `226/226` full unittest OK / `ZERO_OUTPUT_LEAKS_OK`
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major; 2 non-blocking micro-nits: pre-`_connect` empty-id fast-return at `:160` + `.strip()` at `:184`, and `OverflowError` for non-finite float seeds at `:246`)
- **Free pool status:** Approaching `23:03 MST` latest reset estimate; ready to send 1 probe to Security lane next and verify 1 real reply before staggering a second free writer.

### Cycle 008 — UI/Worker #3 (splat_sort_worker.js) — 2026-12-27 23:12 MST
- **Transport / Model:** Local Qwen4 Builder (`Qwen4-35B-A3B-oQ6e-mtp`) draft + Orchestrator unaligned `ArrayBuffer`/view edge-case fixes; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Allocate a fresh `Uint32Array(count)` ignoring `msg.order`, validate `ArrayBuffer` (cross-realm safe, 4-byte aligned length) and `ArrayBuffer.isView` (exact slice copy on unaligned `byteOffset`), clamp `safeCount` and reset stale state on invalid/empty input, and guard non-finite `dRaw` to `0`. Cycle 008 is now complete.
- **Files changed:** `web/splat_sort_worker.js` (identity-lock untouched; 0px corners preserved)
- **Commit:** `eb729ff` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `node --check` OK / `WORKER_NODE_CHECKS_5_OF_5_OK` / `TESTER_ALL_OK cycle=008` (`226/226` unittest OK in `8.981s`, `ZERO_NONZERO_BORDER_RADIUS_OK`, `ZERO_OUTPUT_LEAKS_OK`)
- **Screenshots:** `.openbot-crew/screenshots/cycle-008-desktop-1440.png` (248,965 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`), `.openbot-crew/screenshots/cycle-008-narrow-880.png` (205,093 B, `headerHeight: 56`, `overflow: false`, `topbarOverlaps: []`); HTTP 200, console errors: 0, page errors: 0.
- **Reviewer:** `APPROVED` (0 blocking, 0 major, 0 nits)

### Fallback Event — OpenCode Shared Free Cap Re-Hit — 2026-12-27 23:12 MST
- **Provider / Error:** Single post-reset probe to Security (`opencode/muse-ember-1.1-free`) hit OpenCode shared `provider.free-limit` ("resets in about 61 minutes").
- **New reset ETA:** `~00:14 MST` (2026-12-28). Zero retries on all OpenCode free lanes (`Security`, `Docs-UX`, `Perf-Tests`, `DeepSeek`, `Nemotron`) through reset.
- **Routing applied (`cb3a51a`):** Rerouted Security lane audit + passing regression tests (`tests/test_security_endpoints.py` only, no backend/web edits) to local Qwen4 Builder; Gemini Reviewer stays idle conserving quota.

### Security Audit & Cycle 009 Pre-Clearance — 2026-12-27 23:31 MST
- **Transport / Model:** Local Qwen4 Builder (`Qwen4-35B-A3B-oQ6e-mtp`) audit + regression tests; Reviewer Gemini Neon High (`APPROVED` test suite + `PRE-CLEARED` Cycle 009 Security #1 & #2); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Rerouted Security lane audit added 44 hermetic tests (`tests/test_security_endpoints.py`) covering path traversal/containment, diagnostics scrubbing, HF token exposure, upload validation, and release URL checks, and surfaced 2 real LOW/LOW-MED backend findings (`backend.py:1435-1437` raw exception echo in `api_upload_video`; `backend.py:684-700,812` direct CDN allowlist and unvalidated redirects in `_validate_release_url` / `api_app_download_release`), both pre-cleared for Cycle 009 with zero identity-lock overlap and UI contracts preserved.
- **Files changed:** `tests/test_security_endpoints.py` (new, 44 tests; backend/web/identity-lock untouched)
- **Commit:** `0ac6643` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `44/44` security tests (`0.041s`) + `270/270` full unittest OK (`9.045s`) / `ZERO_OUTPUT_LEAKS_OK` / `STATE_FILES_UNTOUCHED_OK`
- **Screenshots:** Skipped (tests-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (`tests/test_security_endpoints.py`, 0 blocking, 0 nits) + `PRE-CLEARED` (Cycle 009 Security #1 & #2)
- **Active / Next work:** Local Qwen4 Builder is executing the rerouted Docs/UX lane (`README.md`, `docs/RELEASE_SIGNING.md`); Cycle 009 Security #1 & #2 are queued next for Builder once Docs/UX returns. Reviewer stays idle conserving quota; OpenCode free lanes remain paused with zero retries until after `~00:14 MST`.

### Docs/UX Lane (README + RELEASE_SIGNING) — 2026-12-27 23:37 MST
- **Transport / Model:** Local Qwen4 Builder (`Qwen4-35B-A3B-oQ6e-mtp`) audit & surgical doc edits; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Updated stale `v1.1.0` / `515 KB` links and badge in `README.md` to live `v1.5.1` (`639 KB`, 653,937 bytes), clarified upload caps (`25 MB` standard / `500 MB` video & 3D splat matching `backend.py:484-486`), updated `docs/RELEASE_SIGNING.md` to `APP_VERSION=1.5.1` with `.sha256` sidecar note matching `macos_app/build_dmg.sh:6,112`, and recorded 3 unapplied UX copy proposals (`backend.py:1345,1358,1361`) in the backlog for future review.
- **Files changed:** `README.md`, `docs/RELEASE_SIGNING.md` (backend/web/identity-lock untouched)
- **Commit:** `c62e3c1` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** Docs-only lane; cross-checked against `backend.py:484-486`, `macos_app/build_dmg.sh:6,112`, and GitHub `releases/latest` `v1.5.1`.
- **Screenshots:** Skipped (docs-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major, 0 nits)
- **Active / Next work:** Local Qwen4 Builder is implementing pre-cleared Cycle 009 Security #1 & #2 (`backend.py` + `tests/test_security_endpoints.py`); Reviewer stays idle conserving quota; OpenCode free lanes remain paused with zero retries until after `~00:14 MST`.

### Cycle 009 — Security #1 & #2 (backend.py) — 2026-12-27 23:45 MST
- **Transport / Model:** Local Qwen4 Builder (`Qwen4-35B-A3B-oQ6e-mtp`) implementation; Reviewer Gemini Neon High (`APPROVED`); Orchestrator local commit on `openbot-crew-20261227`.
- **Finding / Goal:** Closed both pre-cleared Cycle 009 Security items: replaced raw exception echo in `api_upload_video` (`backend.py:1457-1464`) with static safe `"Video upload failed."` while preserving cleanup and validation branches, and tightened `_validate_release_url` + `_check_release_redirect` + `api_app_download_release` (`backend.py:19,684-721,833-839`) to pin direct URLs to `github.com/dgooding/ai-media-studio-2/releases/`, reject userinfo and `..`/`%2e%2e` traversal, and validate every redirect `Location` target via `urljoin` + `allow_cdn=True` with `max_redirects=5`.
- **Files changed:** `backend.py`, `tests/test_security_endpoints.py` (identity-lock, `web/`, and existing wave4/uploads tests untouched)
- **Commit:** `6e1ae85` on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `67/67` targeted security/uploads/wave4 tests (`2.082s`) + `279/279` full unittest OK (`8.576s`) / `ZERO_OUTPUT_LEAKS_OK` / `STATE_FILES_UNTOUCHED_OK`
- **Screenshots:** Skipped (backend-only lane per `.openbot-crew/crew-loop.md`)
- **Reviewer:** `APPROVED` (0 blocking, 0 major, 0 nits)
- **Active / Next work:** Local Qwen4 Builder is executing the rerouted Perf/Tests lane (`tests/test_perf_hotpaths.py` only); Reviewer stays idle conserving quota; OpenCode free lanes remain paused with zero retries until after `~00:14 MST`.

### Cycle 009 — Perf/Tests lane closed + NEVER MUSE rule — 2026-12-28 00:07 MST
- **Transport / Model:** Local Qwen4 Builder (`Qwen4-35B-A3B-oQ6e-mtp`) implementation; Orchestrator verified + committed locally on `openbot-crew-20261227` (streamlined local mode per Phoenix fix; Reviewer Gemini idle until `12:46` reset, free pool until `~12:14`).
- **Finding / Goal:** Closed the rerouted Perf/Tests lane and recorded the NEVER MUSE rule (Daniel 2026-12-28): crew must never use Muse/Phoenix tokens, `muse-*` models, Muse Code, `muse-mcp`, or `dev.meta.ai`; on cap/outage use Qwen4 local streamlined mode or queue, never Muse fallback.
- **Files changed:** `tests/test_perf_hotpaths.py` (new, 19 tests), `opencode.json` (security lane `muse-ember-1.1-free` → `deepseek-v4.1-flash-free`), `.openbot-crew/security.md` (model line off Muse), `.openbot-crew/backlog.md` (NEVER MUSE rule + Perf lane DONE), this log.
- **Commits:** `64eb430` (perf tests) + follow-up config/backlog commit on `openbot-crew-20261227` (local only; NOT pushed)
- **Tests:** `py_compile` OK / `19/19` perf tests OK / `298/298` full unittest OK (`9.089s`) / zero leaks in `outputs/`, `models.json`, `config.json`, `studio_index.db`
- **Reviewer:** Skipped (test-only lane, Orchestrator-verified in streamlined local mode; Reviewer Gemini resets `12:46`)
- **Active / Next work:** All Cycle 009 lanes closed. Free lanes (Security/Docs-UX/Perf-Tests on OpenCode) stay paused with zero retries until after `~12:14`; Reviewer idle until `12:46`. Next backlog item: TODO UX copy proposals (`backend.py:1345,1358,1361`) pending Reviewer pre-clearance.

### SOLO A/B — 2026-12-28 (Docs-UX backlog #2, worktree ab-solo-20261228)
- **Task:** clearer upload error messages in `backend.py` — unsupported-type lists accepted formats, size-limit errors state the actual MB limit per endpoint, empty-file errors actionable. Backend + tests only, local Qwen4 solo, no Muse, not pushed, identity-lock untouched.
- **Files changed:** `backend.py` (new `_limit_mb_label` helper; 7 error messages across `/api/upload/batch`, `/api/upload/video`, `/api/upload`), `tests/test_upload_error_messages.py` (new, 11 tests pinning exact strings + status codes), `tests/test_security_endpoints.py` (2 empty-upload tests strengthened), `.openbot-crew/backlog.md` (#2 → DONE), this log.
- **Commit:** `8383559` (local only; NOT pushed).
- **Tests:** import smoke OK / targeted `73/73` OK / full suite `307/308` OK + 1 skipped — sole error `test_omlx_and_routing.test_video_engine_allowlist_and_default` is pre-existing environmental (mlx-gen runtime not installed on this host; reproduces identically on clean tree via `git stash`).


## 2026-12-28 — Solo A/B winner merged, crew frozen
- Phoenix merged ab-solo-20261228 into openbot-crew-20261227, reconciled main 4f11202 (kept its oversized-copy tests, adapted to solo derived-limit copy), adopted bots' derived format list (_format_ext_list from _VIDEO_EXTS/_IMAGE_EXTS) over solo hardcoded list.
- Standing bot crew frozen/standby per Daniel; solo OpenCode Qwen4 builder continues under Phoenix orchestration. No push, identity-lock untouched, never Muse.

### Solo Cycle 010 — 2026-12-28 (MCP media-path containment, openbot-crew-20261227)
- **Task:** highest-value solo audit item — `mcp_server.py` tools `suggest_i2v_motion_local`, `inspect_output_local`, `image_to_video` forwarded arbitrary filesystem paths to the local VLM / render subprocess with no containment, bypassing the studio-owned-media invariant the HTTP API enforces (`backend._resolve_studio_media_path`). Backend/MCP only, local Qwen4 solo, no Muse, not pushed, identity-lock untouched.
- **Files changed:** `mcp_server.py` (additive `_resolve_media_path()` helper mirroring backend resolver — allowed roots OUTPUTS_DIR+MODELS_DIR, `/outputs/` URL form, symlink-safe resolve, ValueError; applied to the 3 media-path tools; no renames/removals/signature changes, 10-tool surface unchanged), `tests/test_mcp_media_paths.py` (new, 14 hermetic tests), `.openbot-crew/backlog.md` (#1 DOING→DONE), this log.
- **Commit:** `f7ae31f` (local only; NOT pushed).
- **Tests:** import smoke OK (backend, runner, omlx, mcp_server) / `/api/status` 200 + `/api/enhance` OK via temporary server (launchd `com.user.ai-media-studio` not registered on this host — pre-existing, unrelated) / targeted `14/14` OK / full suite `324/324` OK (`9.076s`) = 310 baseline + 14 new.
- **Audit notes logged out-of-scope in backlog:** `list_models` direct-key indexing KeyError-prone (mcp_server.py:86-97); `launch_studio_ui` counts only HTTP 200 as running + uncaught `int(cfg port)`; `wait_for_job` no timeout.

### Solo Cycle 011 — 2026-12-28 (enhance neural mislabel, openbot-crew-20261227)
- **Task:** highest-value solo audit item — `studio_core/runner.py` Stage 3: when the Stage 2 neural subprocess exited 0 without writing its output file, the `--neural-image` args were correctly skipped via the `tmp_neural.exists()` gate, but `_finalize_enhance` still recorded the requested engine in `meta["neural_engine"]` and the SeedVR2/Z-Image model label — history claimed neural blending that never occurred. Backend only, local Qwen4 solo, no Muse, not pushed, identity-lock untouched.
- **Files changed:** `studio_core/runner.py` (capture gate result as `neural_applied` at the arg-build site; gate `model_label` and `meta["neural_engine"]` on it — fallback `"none"` + "Optical Pro Master (OpenCV LAB)"; honest `[NEURAL]` fallback log line when Stage 2 produced no output; behavior identical when neural output exists), `tests/test_enhance_neural_label.py` (new, 3 hermetic tests driving `start_enhance_job` fully synchronously with every external edge faked — missing-neural-output claims optical-only, neural-output control unchanged, optical mode never claims neural), `.openbot-crew/backlog.md` (#1 DOING→DONE), this log.
- **Commit:** `92f161f` (local only; NOT pushed).
- **Tests:** import smoke OK (backend, runner, omlx) / `/api/status` 200 + `/api/enhance` returns enhanced prompt via temporary server (launchd `com.user.ai-media-studio` not registered on this host — pre-existing, unrelated) / targeted `3/3` OK / full suite `360/360` OK (`9.2s`) = 357 baseline + 3 new.
- **Audit notes logged out-of-scope in backlog:** `reclaim_storage` ok=False silent skip (UX clarity); flythrough fps clamp mismatch; room360 `views[0]` IndexError; `_parse_ply_vertex_count` 4096-byte window; `_resolve_sharp_checkpoint` newest-vs-alphabetical; `get_storage_summary` nesting assumption. Ruled out this cycle: SSE subscriber leak (finally-unsubscribe + terminal break correct); `/api/download` license bypass (ambiguous pre-cache intent); `kill_active_job` leaving `_active_job_id` set (deliberate bounded safety tradeoff); `reclaim_storage` fail-closed skip on corrupt history (correct per contract).
