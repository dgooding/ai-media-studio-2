# AI Media Studio — Project Handoff

- **Origin Conversation:** [Integrate Image And Video Studio](conversation://1bb30ab0-8abd-46fd-aada-75cf1450dc07)
- **Origin Artifacts Directory:** `/Users/aiserver/.gemini/antigravity/brain/1bb30ab0-8abd-46fd-aada-75cf1450dc07`
- **Antigravity Project ID:** `b1e8c262-b57b-4440-9262-afdc87b1d73b`
- **Repository Root:** `/Users/aiserver/ai-media-studio` (`origin`: `https://github.com/dgooding/ai-media-studio`)

## Core Architecture & Non-Negotiable Invariants

1. **100% Local, Offline-Capable Studio:**
   - Do **not** build custom diffusion, video, quantization, or weight-conversion engines.
   - Delegate all inference, quantization, LoRA loading, and model caching to `mlx-gen` (`.venv-mlxgen`) and `ltx-2-mlx` (`.venv`).
2. **Zero Idle Unified Memory Lock (`start_new_session=True`):**
   - Renders execute as isolated child subprocesses so idle unified RAM returns to `0 GB` after every job.
3. **64 GB Unified Memory Tuning & Automated oMLX Qwen 4 Offload:**
   - Local Qwen 4 runs via `http://127.0.0.1:8000` (`com.omlx.server`, shared with Antigravity — do not edit `~/.omlx` or its plist casually).
   - Automated Qwen 4 unload before heavy renders (`studio_core/omlx.py`), **never** unloading while `active_requests > 0` (even when forced).
   - `ltx-2-mlx` defaults to `int8` (~14–16 GB peak) with one-click/automatic fallback to `int4` (~10 GB peak); `mlxgen` passes `--mlx-cache-limit-gb 4` to avoid macOS SSD swap.
4. **Strict Warm Architectural / Daylight Studio Palette:**
   - Main Canvas: `#F4F3EF` (Warm Alabaster) · Cards/Panels: `#FFFFFF` (Chalk White) · Borders: `#DCD9D0` (Warm Stone)
   - Ink: `#1C1C1A` (Deep Charcoal) · Secondary Labels: `#68665E` (Muted Slate) · Monospace: `JetBrains Mono`
   - Actions: `#E85D2A` (Signal Orange) · Offline/Downloaded: `#4A6B5D` (Sage Olive) · I2V/Download: `#2B5B84` (Cobalt Blueprint)
   - **Never** use dark mode, purple, violet, or neon-black AI clichés.
5. **Air-Gap / Offline Lock:**
   - Render subprocesses run with `HF_HUB_OFFLINE` when offline lock is active; explicit **Download Now** and **Scan HF Hub** actions are the only intended outbound network calls.

## Built & Verified Features

- **Baseline Release (`main` `07a77d5`) & UI Branch (`studio-ui` `4ec2062`, `ec3cbab`):**
  - `models.json` catalog + zero-network HF cache scanner + dynamic HF Hub discovery with 64 GB hardware recommendation tags.
  - Simple vs. Advanced mode toggle (Simple view filters model dropdown to downloaded models only), scalable uncropped preview images, Draft Preview (`512x512` / `512x288`) -> Promote to HQ (`1024x1024` / `1280x704`), Seamless Image-to-Video (I2V), 48 kHz synchronized audio toggle, Qwen 4 prompt enhancement + style preset dropdown + VLM QA, and `local-media-studio` stdio MCP server + Antigravity skill.

## Approved UI Design Mockup (`docs/render_progress_demo.html`)

- **Grounded 4-Edge Dockable Simple View:** Snaps cleanly to `Left`, `Right`, `Top`, or `Bottom` via snap buttons or the `⋮⋮ Dock Controls` drag handle (no floating panels).
- **Consolidated `#control-dock`:** Houses model/preset selectors, prompt input, media action buttons (`⬆ Upgrade to HD`, `▶ Animate This`, `✨ Qwen 4 QA`), and the compact single-strip live render progress & ETA bar (`%`, step/MB rate, elapsed, ETA, `Stop`).
- **Clean Header & Stage:** Topbar keeps only brand + status pills; Preview Stage header shows only title + resolution/seed metadata above the full-height scalable image/video viewport.

## Workspace & Operations Notes

- **Always read `AGENTS.md` before modifying files.**
- **Launchd Service (`127.0.0.1:7860`):** Managed by `com.user.ai-media-studio` (`launchctl kickstart -k gui/$UID/com.user.ai-media-studio` to restart). Wait on port `:8787` is unrelated; `:8000` is shared `com.omlx.server`.
- **Git Workflow:** Work on `studio-ui` (never push directly to `main`), keep commits single-concern with validation output in the commit message body.
- **Uncommitted Local Edits to Inspect First:** Before editing anything on `studio-ui`, inspect existing uncommitted diffs in `studio_core/runner.py`, `web/app.js`, and `web/index.html`.
