# Crew Backlog — ranked, lane-assigned (updated 2026-12-27 after Cycle 004 wave 2)

Orchestrator: assign top item per lane immediately; refill on completion. Status: TODO / DOING / REVIEW / PRE-CLEARANCE / DONE <sha>.

## Backend lane — DeepSeek writer
1. DONE `5b62c9b`: **history.json leak** — `backend.py:181-208` + `tests/test_outputs_denylist.py` (10/10 targeted, 106/106 full suite, Reviewer APPROVED).
2. DOING: upload cleanup deletes still-referenced inputs (`backend.py:1248-1256,1402,1748`, `studio_core/runner.py:2921-2939`); never reclaims `room_*`/`video_*`/`splat_*` (pre-cleared by Reviewer `06d0b219`).
3. PRE-CLEARANCE: world export/convert/clean bypass single-render job lock, unbounded base64, possible in-place `.spz`/`.ply` overwrite (`backend.py:1120-1132,1519-1543`, `runner.py:3643-3672`).
4. DONE `6997695`: trash pruning persistence, `orig_path` containment, `_HISTORY_LOCK` in `delete_history_item`, symlink/`index.json` guard, safe `deleted_ts` parsing (`studio_core/runner.py`, `tests/test_trash_persistence.py`, 13/13 OK, Reviewer APPROVED).
5. PRE-CLEARANCE: SSE job stream hangs on reconnect after terminal event; oversized `Last-Event-ID` 500s (`runner.py:1056-1092`, `backend.py:1993-2024`).

## Cycle 004 Backend backlog (DeepSeek audit of catalog/db/omlx)
1. DONE `641c8a5`: **repo_id path validation** — `studio_core/catalog.py` + `tests/test_catalog_repo_id.py` (7/7 targeted, 114/114 full suite, Reviewer APPROVED).
2. DOING: `clean_incomplete_downloads`/`delete_model_cache` mtime age + active-job checks (`studio_core/catalog.py`) + Catalog #1 nits (`re.fullmatch`, `(repo_id or "").strip()`).
3. DONE `ee9b5e7`: **WAL-safe migration backup** — `studio_core/db.py` + `tests/test_db_backup.py` (2/2 targeted, 114/114 full suite, Reviewer APPROVED).
4. DONE `1c7c1ac`: **oMLX unload safety** — `studio_core/omlx.py:17,241-315` + `tests/test_omlx_unload_safety.py` (4/4 new + 5/5 existing OK, Reviewer APPROVED).
5. DOING: `_run_scheduled_restore` race clears new timer handle (`studio_core/omlx.py:70-115`) + oMLX #4 nits (skip `hot-cache/clear` when `not admin_unloaded`, subtract failed unloads from `freed_gb`).

## UI lane — Nemotron writer
1. DONE `5fec172`: **a11y fixes** — media-aware `alt` text (`web/app.js:1066,3081,3637`), WCAG 2.5.3 `aria-label`s (`web/index.html:68,132-133`), 1440/880 screenshots clean, 0 console errors, Reviewer APPROVED.
2. DONE `9fe0910`: studio-mode overlap check in `.openbot-crew/capture_ui.mjs` (pairwise `.brand`/`.top-nav`/`.top-right`, verified `TESTER_ALL_OK cycle=004`, Reviewer APPROVED).
3. DOING: remaining `alt=""` thumbnails at `web/app.js:4059,4151` (polish to media-aware prompt fallback).

## Integrator — Builder
- Integrate/commit each lane on Reviewer APPROVED; log cycle; never gate lanes on each other.
