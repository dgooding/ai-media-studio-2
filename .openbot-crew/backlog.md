# Crew Backlog — ranked, lane-assigned (updated 2026-12-27 after Cycle 003 commits)

Orchestrator: assign top item per lane immediately; refill on completion. Status: TODO / DOING / REVIEW / DONE <sha>.

## Backend lane — DeepSeek writer
1. DONE `5b62c9b`: **history.json leak** — `backend.py:181-208` + `tests/test_outputs_denylist.py` (10/10 targeted, 106/106 full suite, Reviewer APPROVED).
2. TODO (pre-cleared by Reviewer): upload cleanup deletes still-referenced inputs (`backend.py:1248-1256,1402,1748`, `studio_core/runner.py:2921-2939`); never reclaims `room_*`/`video_*`/`splat_*`.
3. TODO: world export/convert/clean bypass single-render job lock, unbounded base64, possible in-place `.spz`/`.ply` overwrite (`backend.py:1120-1132,1519-1543`, `runner.py:3643-3672`).
4. DOING (CHANGES_REQUESTED): trash pruning deletes files without persisting index; restore can point at missing file; >100 entries orphan (`runner.py:316-328,427-447,535`, `tests/test_trash_persistence.py`). Reviewer requested: `orig_path` containment, `_HISTORY_LOCK` in `delete_history_item`, `_resolve_trash_file` symlink/`index.json` guard, safe `deleted_ts` float coercion.
5. TODO: SSE job stream hangs on reconnect after terminal event; oversized `Last-Event-ID` 500s (`runner.py:1056-1092`, `backend.py:1993-2024`).

## Cycle 004 Backend backlog (DeepSeek audit of catalog/db/omlx)
1. REVIEW: **repo_id path validation** — `studio_core/catalog.py` + `tests/test_catalog_repo_id.py` (7/7 OK).
2. TODO: `clean_incomplete_downloads`/`delete_model_cache` missing mtime age and active-job checks (`studio_core/catalog.py:1761-1774,1350-1377`).
3. REVIEW: **WAL-safe migration backup** — `studio_core/db.py` + `tests/test_db_backup.py` (2/2 OK).
4. DOING: **oMLX unload safety** — `studio_core/omlx.py:255-295` + `tests/test_omlx_unload_safety.py` (fixing empty-parens fallback when all unloads fail and `kept=[]`).
5. TODO: `_run_scheduled_restore` race clears new timer handle (`studio_core/omlx.py:83-99`).

## UI lane — Nemotron writer
1. DONE `5fec172`: **a11y fixes** — media-aware `alt` text (`web/app.js:1066,3081,3637`), WCAG 2.5.3 `aria-label`s (`web/index.html:68,132-133`), 1440/880 screenshots clean, 0 console errors, Reviewer APPROVED. (Minor backlog: `alt=""` at `web/app.js:4059,4151`.)
2. DOING: studio-mode overlap check in `.openbot-crew/capture_ui.mjs` (moving check off `if (actions)` onto `if (a && a.width > 0 && a.height > 0)` so Studio `<header class="topbar">` runs).

## Integrator — Builder
- Integrate/commit each lane on Reviewer APPROVED; log cycle; never gate lanes on each other.
