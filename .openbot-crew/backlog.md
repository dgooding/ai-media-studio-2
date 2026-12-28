# Crew Backlog — ranked, lane-assigned (updated 2026-12-27 after Cycle 005 commits)

Orchestrator: assign top item per lane immediately; refill on completion. Status: TODO / DOING / REVIEW / PRE-CLEARED / DONE <sha>.

## Backend lane — DeepSeek writer
1. DONE `5b62c9b`: **history.json leak** — `backend.py:181-208` + `tests/test_outputs_denylist.py` (10/10 targeted, 106/106 full suite, Reviewer APPROVED).
2. DONE `4aad70c`: upload cleanup protects all history + trash references, fails closed on corrupt `history.json`, reclaims `upload_*`/`room_*`/`video_*`/`_first`/`_last`/`splat_*` (`backend.py`, `studio_core/runner.py`, `tests/test_wave3_storage_and_safety.py`, 10/10 OK, Reviewer APPROVED).
3. DONE `e5c3187`: world export/convert/clean keep synchronous UI contract, add `JOB_MANAGER` + `_WORLD_OP_LOCK` 409 guard, 400/413 base64 caps, `OUTPUTS_DIR` containment + versioned outputs, test artifact cleanup (`backend.py`, `studio_core/runner.py`, `tests/test_world_endpoints_safety.py`, `tests/test_v150_3dgs_room.py`, `tests/test_uploads_video_ply_and_plus.py`; `169/169` OK, `ZERO_OUTPUT_LEAKS_OK`, Reviewer APPROVED).
4. DONE `6997695`: trash pruning persistence, `orig_path` containment, `_HISTORY_LOCK` in `delete_history_item`, symlink/`index.json` guard, safe `deleted_ts` parsing (`studio_core/runner.py`, `tests/test_trash_persistence.py`, 13/13 OK, Reviewer APPROVED).
5. DONE `38fba6c`: SSE job stream terminal replay on reconnect, strict `Last-Event-ID` header validation, `Cache-Control: no-cache, no-transform` + `backend.py:926` `RuntimeError -> 409` + `backend.py:1267` `not f.is_file()` (`backend.py`, `studio_core/runner.py`, `tests/test_sse_events.py`, 7/7 new + 149/149 full suite OK, Reviewer APPROVED).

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
4. DONE `525e0d2`: `web/splat_viewer.js` strict SPZ v2 validation, shared `restN`, and `_loadSeq`/`disposed` guards (Node functional checks + `TESTER_ALL_OK cycle=006`, Reviewer APPROVED).

## Cycle 006 Backend backlog (DeepSeek audit of room360/splat_post/config)
1. DONE `1c30ecd`: `studio_core/room360.py` + `tests/test_room360_safety.py` (`sfm_ready = bool(sfm_py)`, isolated temp `_raw_frames` cleaned in `finally`, `find_ffmpeg_bin()`; 6/6 OK, Reviewer APPROVED).
2. DONE `60874fb`: `studio_core/splat_post.py` + `tests/test_splat_spz_safety.py` (bounded gzip read against gzip bombs + unified SPZ v2 validation; 5/5 new + 18/18 + 4/4 targeted + 169/169 full suite OK, Reviewer APPROVED).
3. DONE `428c921`: `studio_core/config.py` + `tests/test_config_corrupt_safety.py` (read-only defaults on corrupt/symlink/unreadable `load_config`, atomic `0600` `.corrupt.<ts>.<rand>.bak` on `save_config`; 7/7 new + 12/12 targeted + 169/169 full suite OK, Reviewer APPROVED).

## Cycle 007 Backend backlog (DeepSeek read-only audit of photo_finish/sharp_predict/photo_enhance)
1. DONE `d72b617`: `studio_core/photo_finish.py` + `tests/test_photo_finish_safety.py` (pre-transpose ICC, RGBA/LA/PA + palette-P alpha kept only for alpha-capable formats, JPEG `quality=95`, atomic sibling `.tmp` + `os.replace`; 10/10 new + 2/2 regression + 179/179 full suite OK, `ZERO_OUTPUT_LEAKS_OK`, Reviewer APPROVED).
2. DONE `839eecc`: `studio_core/sharp_predict.py` + `tests/test_sharp_predict_safety.py` (`--device` default `"default"` CPU fallback, fail-fast path/device checks before `mkdir` and `torch`/`sharp` imports, unique `tempfile.mkstemp` + `os.replace` PLY save, `mock.patch.dict(sys.modules)` isolation; 11/11 new + 190/190 full suite OK, `SYS_MODULES_CLEAN_OK`, `ZERO_OUTPUT_LEAKS_OK`, Reviewer APPROVED).
3. DONE `319bde8`: `studio_core/photo_enhance.py` + `tests/test_photo_enhance_safety.py` (flat-source `< 1.0` zero-gain guard + `[-100, 500]` clamp, `metrics_json.parent.mkdir`, unique `tempfile.mkstemp` + `os.replace` atomic PNG and fsynced JSON writes, `mock.patch.dict(sys.modules)` + `studio_core.photo_enhance` cleanup; 7/7 new + 197/197 full suite OK, `SYS_MODULES_CLEAN_OK`, `ZERO_OUTPUT_LEAKS_OK`, Reviewer APPROVED — Cycle 007 complete).
4. DONE `e5c3187`: Test artifact cleanup landed with Backend #3 (`tests/test_uploads_video_ply_and_plus.py`, `tests/test_v150_3dgs_room.py`; `ZERO_OUTPUT_LEAKS_OK`).

## Cycle 008 backlog (Builder Qwen4 read-only audit of catalog/db/splat_sort_worker/theme)
1. DONE `6dd78ee`: `studio_core/catalog.py` + `tests/test_catalog_safety.py` + `tests/test_catalog_cleanup_safety.py` (read-only corrupt/non-list/symlink `load_catalog`, `0o600` `_backup_corrupt_catalog`, `_CATALOG_LOCK`/`_DELETE_CACHE_LOCK`, missing `repo_id` safety, null-safe HF metadata, all-targets `_has_fresh_incomplete` + pre-rmtree active-job re-check, `OSError`-safe snapshot sort; 20 new + 30/30 catalog + 217/217 full suite OK, `ZERO_OUTPUT_LEAKS_OK`, `MODELS_JSON_UNTOUCHED_OK`, Reviewer APPROVED).
2. DONE `bd94a20`: `studio_core/db.py` + `tests/test_db_safety.py` (shared `_upsert_asset_on_conn`, single-connection/single-commit `sync_history_to_db` with rollback on exception and 0-connection empty/invalid short-circuit, `None`/bool/negative/non-numeric-safe `find_duplicate_asset`; 9 new + 18/18 DB + 226/226 full suite OK, `ZERO_OUTPUT_LEAKS_OK`, Reviewer APPROVED).
3. DONE `eb729ff`: `web/splat_sort_worker.js` (fresh `new Uint32Array(count)` ignoring `msg.order`, cross-realm `ArrayBuffer` + aligned/unaligned `ArrayBuffer.isView` handling, `safeCount` clamp + stale-state reset, finite `dRaw` guard; `node --check`, `WORKER_NODE_CHECKS_5_OF_5_OK`, `TESTER_ALL_OK cycle=008`, 226/226 OK, `ZERO_OUTPUT_LEAKS_OK`, clean 1440/880 screenshots, Reviewer APPROVED — Cycle 008 complete). (`web/theme.js` audited clean.)

## Security lane — Ember free writer (added 2026-12-27, Daniel: more bots)
1. DONE `0ac6643` (rerouted to local Qwen4 Builder during opencode 429 provider.free-limit cooldown through ~00:14 MST per cb3a51a fallback): `tests/test_security_endpoints.py` (44 hermetic regression tests, 44/44 + 270/270 full suite OK, `ZERO_OUTPUT_LEAKS_OK`, `STATE_FILES_UNTOUCHED_OK`, Reviewer APPROVED).

## Cycle 009 Security backlog (rerouted Security audit, Reviewer PRE-CLEARED)
1. DONE `6e1ae85`: **Security #1 (`backend.py:1457-1464`, `api_upload_video`)** — static `"Video upload failed."` detail with `dest.unlink(missing_ok=True)` and preserved `HTTPException`/`ValueError` branches + leak-free 400 acceptance test (`67/67` targeted, `279/279` full suite OK, `ZERO_OUTPUT_LEAKS_OK`, `STATE_FILES_UNTOUCHED_OK`, Reviewer APPROVED).
2. DONE `6e1ae85`: **Security #2 (`backend.py:19, 684-721, 833-839`, `_validate_release_url` + `_check_release_redirect` + `api_app_download_release`)** — HTTPS-only pinned repo URL check (`allow_cdn=False`), userinfo and `..`/`%2e%2e` rejection, `max_redirects=5` + redirect event hook validating `Location` targets via `urljoin` + `allow_cdn=True`, 9 updated/new tests (`67/67` targeted, `279/279` full suite OK, Reviewer APPROVED — Cycle 009 Security complete).

## Docs/UX lane — MiMo free writer (added 2026-12-27)
1. DONE `c62e3c1` (rerouted to local Qwen4 Builder during opencode 429 provider.free-limit cooldown through ~00:14 MST per cb3a51a fallback): `README.md` (`v1.5.1`, `639 KB`, `25 MB` standard / `500 MB` video & 3D splat upload caps) + `docs/RELEASE_SIGNING.md` (`APP_VERSION=1.5.1`, `.sha256` sidecar), Reviewer APPROVED.
2. DONE `8383559`: clearer upload error messages — batch unsupported-type lists accepted video+photo formats, all 3 size-limit errors derive MB label from the configured constant via `_limit_mb_label` (25 MB photo / 500 MB video), empty-file errors actionable on batch/video/single endpoints; `backend.py` + `tests/test_upload_error_messages.py` (11 new, pins strings + status codes, closes exceeds-size/Empty-upload coverage gap) + `tests/test_security_endpoints.py` (2 strengthened); targeted `73/73` OK, full suite `307/308` OK (1 pre-existing env error `test_video_engine_allowlist_and_default`, reproduces on clean tree), local only, NOT pushed.

## Perf/Tests lane — Hy4 free writer (added 2026-12-27)
1. DONE `64eb430` (rerouted to local Qwen4 Builder during opencode 429 provider.free-limit cooldown per cb3a51a fallback): `tests/test_perf_hotpaths.py` — 19 tests (db sync/dedupe O(1)-connection, 5k-splat SPZ v2 encode/decode + corrupt-gzip fast-reject, catalog load/inspect, 1k-call backend helper benchmarks, presets coverage). No hotspots found (all paths linear, >=100x under 5.0s bound; heaviest ~58us/item `db.sync_history_to_db`, ~4.5us/splat `splat_post.encode_spz`). Evidence: `py_compile` OK / `19/19` + `298/298` full suite OK (`9.089s`) / zero tracked-state edits. No backend/web edits; no hotspots to backlog.

## NEVER MUSE rule (Daniel 2026-12-28 00:03 MST)
- Crew must NEVER use Muse/Phoenix tokens: no Muse Code provider, no muse-* models, no muse-mcp, no dev.meta.ai. OpenBot auto-switched Orchestrator to muse-spark-1.3 at 23:50 when Gemini capped (402 billing, Orchestrator dead). Phoenix disconnected Muse Code in OpenBot + hid all muse models + moved Orchestrator to Qwen4 local. On cap/outage: Qwen4 local streamlined mode or queue — never Muse fallback.

## Capacity rule (2026-12-27)
- Local Qwen4 concurrency 2 = Builder+Tester only; no new local bots. Gemini = Orchestrator+Reviewer only (41% left in 5h window at 21:52). CORRECTION 21:52: ALL OpenCode free models SHARE one usage limit (not per-model pools) — hit 2026-12-27 ~21:52, resets ~61 min later. Security/Docs-UX/Perf-Tests launched then capped; queue their tasks after reset, stagger free lanes (max 2 concurrent free writers) to avoid re-hitting cap. Flint/Iceman/Super-VL do NOT add capacity.

## Fallback queue rule (Daniel 2026-12-27)
- On cap/outage: mark lane QUEUED here with provider + time + reset ETA; reroute per orchestrator.md (non-shared pool → Gemini quota → Qwen4 max 2 → queue + local test/doc work). Never stall, never retry-loop capped provider. After reset: resume queued lanes in backlog order, stagger max 2 free writers, verify real reply before launching next. Log tokens used if known.

- Streamlined local mode: Qwen bail = 3 active max (Builder/Tester/Orchestrator-or-Reviewer rotating, max 2 concurrent), all other lanes QUEUED here paused, priority only.

## Integrator — Builder
- Integrate/commit each lane on Reviewer APPROVED; log cycle; never gate lanes on each other.


## Solo mode (Daniel 2026-12-28, A/B test)
- Solo OpenCode Qwen4 builder won A/B (22% faster, 20% fewer tokens, broader fix). Phoenix orchestrates; standing bot crew FROZEN/standby, bots on-demand for parallel audits only. Never Muse tokens. Local commits only, no push, identity-lock untouched.
- Next: solo builder audits for next highest-value bug/improvement, fixes one item with tests, commits locally, reports to Phoenix.

## Cycle 010 Solo backlog (Builder Qwen4 audit of mcp_server.py / tooltips.js)
1. DONE (`f7ae31f`): **MCP media-path containment** — `mcp_server.py` tools `suggest_i2v_motion_local`, `inspect_output_local`, `image_to_video` forward arbitrary filesystem paths to the local VLM / render subprocess with no containment, bypassing the studio-owned-media invariant the HTTP API enforces (`backend.py:547 _resolve_studio_media_path`, allowed roots `OUTPUTS_DIR`+`MODELS_DIR`; runner.py does no validation either). Fix: additive `_resolve_media_path()` helper in `mcp_server.py` mirroring the backend resolver (ValueError not HTTPException, `/outputs/` URL form, symlink-safe resolve), applied to the 3 media-path tools; no tool renames/removals, no signature changes (mcp_server.py additive-only rule). Hermetic tests `tests/test_mcp_media_paths.py`. Audit notes (out of scope, logged): `list_models` direct-key indexing `m["id"]`... `m["supports_audio"]` (mcp_server.py:86-97) KeyError-prone if a scan entry lacks keys; `launch_studio_ui` only counts HTTP 200 as running (possible duplicate uvicorn spawn) and `int(cfg port)` uncaught; `wait_for_job` no timeout.

## Cycle 011 Solo backlog (Builder Qwen4 audit of runner.py JobManager/download/storage/enhance)
1. DONE (`92f161f`): **enhance neural mislabel** — `studio_core/runner.py` Stage 3: when the Stage 2 neural subprocess exits 0 without writing `tmp_neural`, the `--neural-image` args are correctly skipped (`tmp_neural.exists()` gate), but `_finalize_enhance` still recorded the requested engine in `meta["neural_engine"]` and the SeedVR2/Z-Image model label — history claims neural blending that never occurred. Fix: capture the gate result as `neural_applied`, gate label + `meta["neural_engine"]` on it (falls back to "none" + Optical Pro Master label), add an honest `[NEURAL]` fallback log line. Behavior identical when neural output exists. Hermetic tests `tests/test_enhance_neural_label.py` (3). Audit notes (out of scope, logged, line numbers pre-fix): `reclaim_storage` ok=False silent skip (UX clarity); flythrough fps clamp mismatch; room360 `views[0]` IndexError; `_parse_ply_vertex_count` 4096-byte window; `_resolve_sharp_checkpoint` newest-vs-alphabetical; `get_storage_summary` nesting assumption. Ruled out this cycle: SSE subscriber leak (finally-unsubscribe + terminal break correct); `/api/download` license bypass (ambiguous pre-cache intent, `enforce_commercial_only` wouldn't block uncatalogued repos); `kill_active_job` leaving `_active_job_id` set (deliberate bounded safety tradeoff); `reclaim_storage` fail-closed skip on corrupt history (correct per `collect_referenced_upload_paths` contract).

## Cycle 012 Solo backlog (Builder Qwen4 audit of logged Cycle 011 notes)
1. DONE (`4dcdd60`): **reclaim_storage silent skip** — when `collect_referenced_upload_paths()` fails closed (corrupt history.json/trash index), `reclaim_storage` skipped the uploads scan but still returned a success-shaped payload; UI toasted "Reclaimed 0.0 MB of temp cache." as if complete. Fix: `warnings` list in the return dict (additive), explicit "uploads were NOT scanned" warning on ok=False; `web/app.js` reclaim handler shows a danger toast (8s) when warnings present. Hermetic tests `tests/test_reclaim_warnings.py` (4/4; regressions 23/23; full suite 364/364 OK). Audit notes (out of scope, logged): flythrough `meta["fps"]` records raw unclamped fps while encoder clamps 12–60 (unreachable via HTTP — Pydantic `ge=12, le=60` — only direct callers); `_parse_ply_vertex_count` 4096-byte header window (real 3DGS headers ~1.5 KB, edge-case only); `_resolve_sharp_checkpoint` fallback dirs alphabetical (snapshots already mtime-sorted); room360 `views[0]` ruled out (both extractors guarantee ≥6 or raise); `get_storage_summary` nesting ruled out (UPLOADS/THUMBS always under OUTPUTS_DIR even after reconfig).
