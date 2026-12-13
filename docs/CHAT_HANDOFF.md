# AI Media Studio 2 — Project Handoff

- **Origin Conversation:** [Integrate Image And Video Studio](conversation://1bb30ab0-8abd-46fd-aada-75cf1450dc07)
- **Repository Root:** `/Users/aiserver/ai-media-studio`
- **Remotes & Branches:**
  - **`studio2` (`https://github.com/dgooding/ai-media-studio-2`):** Public v2 showcase repo — local `studio-ui` tracks `studio2/main`.
  - **`origin` (`https://github.com/dgooding/ai-media-studio`):** Original repo — push beta work to `origin/studio-ui`, **never** push directly to `origin/main` (`07a77d5`).

## Core Architecture & Non-Negotiable Invariants

1. **100% Local, Offline-Capable Studio:**
   - Do **not** build custom diffusion, video, quantization, or weight-conversion engines.
   - Delegate all inference, quantization, LoRA loading, and model caching to `mlx-gen` (`.venv-mlxgen`) and `ltx-2-mlx` (`engines/ltx-2-mlx/.venv`).
2. **Zero Idle Unified Memory Lock (`start_new_session=True`):**
   - Renders execute as isolated child subprocesses so idle unified RAM returns to `0 GB` after every job.
3. **64 GB Unified Memory Tuning & Automated oMLX Qwen 4 Offload:**
   - Local Qwen 4 runs via `http://127.0.0.1:8000` (`com.omlx.server`, shared with Antigravity — do not edit `~/.omlx` or its plist casually).
   - Automated Qwen 4 unload before heavy renders (`studio_core/omlx.py`), **never** unloading while `active_requests > 0` (even when forced).
   - `ltx-2-mlx` defaults to `int8` (~14–16 GB peak) with one-click/automatic fallback to `int4` (~10 GB peak); `mlx-gen` passes `--mlx-cache-limit-gb 4` to avoid macOS SSD swap.
4. **Strict Warm Architectural / Daylight Studio Palette:**
   - Main Canvas: `#F4F3EF` (Warm Alabaster) · Cards/Panels: `#FFFFFF` (Chalk White) · Alt: `#FAF9F6` · Borders: `#DCD9D0` / `#C6C2B7`
   - Ink: `#1C1C1A` (Deep Charcoal) · Secondary Labels: `#68665E` (Muted Slate) · Monospace: `JetBrains Mono`
   - Actions: `#E85D2A` (Signal Orange) · Offline/Downloaded: `#4A6B5D` (Sage Olive) · I2V/Download: `#2B5B84` (Cobalt Blueprint) · Delete/Danger: `#B33428` / `#FCECE9`
   - **Never** use dark mode, purple, violet, or neon-black AI clichés.
5. **Air-Gap / Offline Lock:**
   - Render subprocesses run with `HF_HUB_OFFLINE=1` when `offline_lock` is active; explicit **Download Now** and **Scan HF Hub** actions are the only intended outbound network calls.

## Built & Verified Features (Current `studio-ui` / `studio2/main`)

- **4-Edge Dockable Simple View (`web/index.html`, `web/styles.css`, `web/app.js`):**
  - Grounded `#control-dock` snaps cleanly to `Left`, `Right`, `Top`, or `Bottom` via snap buttons or the `⋮⋮ Dock Controls` pointer-drag `#drop-guide` overlay (`localStorage.studio_dock_pos`); Top/Bottom docks reflow into a 2-column horizontal grid.
  - Includes `1s–15s` (`25f–361f`) video length slider, Downloaded-Only Model selector, 22 Prompt Style presets, Draft (`512×512` / `512×288`) → HQ (`1024×1024` / `1280×704`) promotion, model-aware I2I (`Edit This` + `--image-strength`), `Animate This`, `Qwen 4 QA`, and the full-viewport `Fit` ↔ `100%` Daylight Lightbox.
- **Single-Strip Live Render Progress & ETA Bar (`studio_core/runner.py` `_ProgressTracker`):**
  - Parses `mlxgen --json-events`, `ltx-2-mlx` phase headers + Stage 1/2 `tqdm` step bars, and Hugging Face download `tqdm` bars into structured `progress` SSE events (`%`, phase, `s/step` or `MB/s` rate, ticking elapsed time & ETA, `Stop`).
- **Hover Circle-`×` Instant Delete (`DELETE /api/history/{history_id}`):**
  - Thread-safe `delete_history_item()` removes the entry from `outputs/history.json` and unlinks the `.png`/`.mp4` strictly inside `outputs/`. Surfaced on Gallery cards, Simple View Hero, and Recent filmstrip thumbnails.
- **Clickable Full-Prompt Pop-Out Modal (`#prompt-modal`) & Physical `MB` / Machine Telemetry:**
  - Clicking any truncated prompt in Simple View or Gallery opens `#prompt-modal` showing **Model**, **Render Time** (`render_time_sec` / `render_time_min` in minutes), **Machine** hardware (`studio_core/config.py` `get_machine_info()` using `/usr/sbin/sysctl` for `launchd` compatibility), physical `file_size_mb` (`X.XX MB`), `Copy Prompt`, `Use in Prompt Box`, and corner `×` close.
- **Docs & Showcase:**
  - [README.md](../README.md) and [CHANGELOG.md](../CHANGELOG.md) showcase 9 `1280×860` screenshots (`docs/screenshots/01`–`09`) + `docs/screenshots/demo-ltx-2.3-i2v.mp4`; [docs/render_progress_demo.html](render_progress_demo.html) preserves the approved design mockup.

## Handoff Quick-Start Checklist (OpenCode / Any Coding Agent)

1. Read `AGENTS.md` (auto-loaded by OpenCode) and `docs/CHAT_HANDOFF.md` (auto-loaded via `opencode.json`).
2. Verify clean workspace & live services before making edits:
   ```bash
   git status -s && git branch -vv
   curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:7860/api/status
   .venv/bin/python -c "import backend, studio_core.runner, studio_core.omlx; print('IMPORT_OK')"
   ```
3. After editing any Python file (`backend.py`, `studio_core/*.py`), restart the `launchd` service:
   ```bash
   launchctl kickstart -k gui/$UID/com.user.ai-media-studio
   ```
   (Static edits in `web/` are served directly from disk; bump cache-busters `?v=N` in `web/index.html`.)
4. Run all `AGENTS.md` validations before committing, commit on `studio-ui`, and push with `git push studio2 studio-ui:main` (and `git push origin studio-ui` if syncing `ai-media-studio`).
