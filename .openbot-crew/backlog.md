# Crew Backlog — ranked, lane-assigned (updated 2026-12-27 after Cycle 005 commits)

Orchestrator: assign top item per lane immediately; refill on completion. Status: TODO / DOING / REVIEW / PRE-CLEARED / DONE <sha>.

## Backend lane — DeepSeek writer
1. DONE `5b62c9b`: **history.json leak** — `backend.py:181-208` + `tests/test_outputs_denylist.py` (10/10 targeted, 106/106 full suite, Reviewer APPROVED).
2. DONE `4aad70c`: upload cleanup protects all history + trash references, fails closed on corrupt `history.json`, reclaims `upload_*`/`room_*`/`video_*`/`_first`/`_last`/`splat_*` (`backend.py`, `studio_core/runner.py`, `tests/test_wave3_storage_and_safety.py`, 10/10 OK, Reviewer APPROVED).
3. PRE-CLEARED (`2b621c65`): world export/convert/clean keep synchronous UI contract, add `JOB_MANAGER` + `_WORLD_OP_LOCK` 409 guard, 400/413 base64 caps, `OUTPUTS_DIR` containment + versioned outputs (`backend.py`, `studio_core/runner.py`).
4. DONE `6997695`: trash pruning persistence, `orig_path` containment, `_HISTORY_LOCK` in `delete_history_item`, symlink/`index.json` guard, safe `deleted_ts` parsing (`studio_core/runner.py`, `tests/test_trash_persistence.py`, 13/13 OK, Reviewer APPROVED).
5. DOING: SSE job stream terminal replay on reconnect, strict `Last-Event-ID` header validation, `Cache-Control: no-cache, no-transform` + `backend.py:926` `RuntimeError -> 409` + `backend.py:1267` `not f.is_file()`.

## Cycle 004 Backend backlog (DeepSeek audit of catalog/db/omlx)
1. DONE `641c8a5`: **repo_id path validation** — `studio_core/catalog.py` + `tests/test_catalog_repo_id.py` (7/7 targeted, 114/114 full suite, Reviewer APPROVED).
2. DONE `cfac6a9`: `clean_incomplete_downloads`/`delete_model_cache` mtime age + active-job checks (`studio_core/catalog.py`, `tests/test_catalog_cleanup_safety.py`, `tests/test_v130_efficiency.py`, 24/24 targeted, Reviewer APPROVED).
3. DONE `ee9b5e7`: **WAL-safe migration backup** — `studio_core/db.py` + `tests/test_db_backup.py` (2/2 targeted, 114/114 full suite, Reviewer APPROVED).
4. DONE `1c7c1ac`: **oMLX unload safety** — `studio_core/omlx.py:17,241-315` + `tests/test_omlx_unload_safety.py` (4/4 new + 5/5 existing OK, Reviewer APPROVED).
5. DONE `c89296b`: `_run_scheduled_restore` generation counter + oMLX #4 nits (`studio_core/omlx.py:62-105,293-315`, `tests/test_omlx_restore_timer.py`, 16/16 OK, Reviewer APPROVED).

## UI lane — Nemotron writer
1. DONE `5fec172`: **a11y fixes** — media-aware `alt` text (`web/app.js:1066,3081,3637`), WCAG 2.5.3 `aria-label`s (`web/index.html:68,132-133`), 1440/880 screenshots clean, 0 console errors, Reviewer APPROVED.
2. DONE `9fe0910`: studio-mode overlap check in `.openbot-crew/capture_ui.mjs` (verified `TESTER_ALL_OK cycle=004`, Reviewer APPROVED).
3. DONE `dcf7eab`: remaining `alt=""` thumbnails at `web/app.js:4059,4151` (`kind === 'VIDEO'` fix, `TESTER_ALL_OK cycle=005`, Reviewer APPROVED).

## Cycle 006 Backend backlog (DeepSeek audit of room360/splat_post/config)
1. REVIEW: `studio_core/room360.py` + `tests/test_room360_safety.py` (`sfm_ready = bool(sfm_py)`, isolated temp `_raw_frames` cleaned in `finally`, `find_ffmpeg_bin()`; 6/6 OK).
2. PRE-CLEARANCE: `studio_core/splat_post.py:130-131,602-603` (bounded gzip read against gzip bombs + consistent SPZ v2/v3 validation).
3. PRE-CLEARANCE: `studio_core/config.py:229-237` (preserve corrupt `config.json` backup before resetting defaults).

## Integrator — Builder
- Integrate/commit each lane on Reviewer APPROVED; log cycle; never gate lanes on each other.
