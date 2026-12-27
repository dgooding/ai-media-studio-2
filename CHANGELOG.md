# Changelog

All notable changes to **AI Media Studio** on the active **Beta** development branch (`studio-ui`) since the initial release (`main`).

---

## v1.1.0 (2026-12-26) — Commercial Easy Mode & Reliability Release

### Easy Mode & Effortless Studio-to-Easy Switching
- **One-click return from anywhere in Studio:** Added high-contrast **`← Easy Mode`** buttons in the Studio topbar (`#open-simple-btn`), Studio bottom status bar (`#footer-easy-btn`), `System` popover (`#sys-easy-mode-btn`), macOS **View → Switch to Easy Mode / Studio Mode** menu items, and a global **`⌘⇧E`** shortcut.
- **First-run onboarding & readiness badges:** Added `#smp-onboarding-card` (auto-hidden once models are cached, showing real unified memory and a commercial-safe starter download CTA), readiness pills (`Ready Now` / `Ready` / `1-click setup`) on all 4 Easy Mode cards, `Easy Mode` pill, `Private · On-Device` privacy badge, and product footer.

### Model Licensing & Opt-In Release Updates
- **License metadata & commercial default:** Added `_infer_model_license()` in `studio_core/catalog.py` (`license` + `commercial_ok` tags in the Models tab alongside dynamic `${ramGb}GB FIT`), switched fallback API/runner default image model to `AbstractFramework/z-image-turbo-8bit` (Apache-2.0), and enabled commercial-first model selection in Easy Mode.
- **Opt-in GitHub Release check:** Added `POST /api/app/check-release` (strict offline `403` gate requiring `allow_online_once: true`), **Check for App Release Update** button in `System` popover with actionable **Download vX.Y.Z** link, and native **Check for Updates…** App menu wiring (external browser opens tightly scoped to `github.com/dgooding/ai-media-studio-2/releases/`).

### Native macOS Host & Release Packaging
- Removed all hardcoded developer paths from `macos_app/main.swift` (uses `AI_MEDIA_STUDIO_HOME`, dev-only `StudioDevCheckoutPath`, or `~/Library/Application Support/AI Media Studio`).
- Added `NSLock` state safety, atomic source sync with non-destructive `models.json` merge, 4-runtime setup check with `[1/4]..[4/4]` progress + 4 GB disk preflight + Cancel/Open Log actions, 20s startup deadline, post-startup crash watchdog, clean `proc.terminate()` shutdown, `blob:` URL support, download filename sanitization, main-thread Finder reveal, and **File** menu (`Open Outputs Folder`, `View Engine Log`, `Restart Local Engine`).
- Updated `build_app.sh` and `build_dmg.sh` for Developer ID signing, hardened runtime, `notarytool` notarization + stapling, stripping dev checkout paths from the staged DMG, and added `docs/RELEASE_SIGNING.md`.

### Core Reliability, Security & Tests
- Guarded `JobManager._emit` with `self._lock`, prevented late `"done"`/`"error"` from overwriting `"killed"`, copied `logs` in `get_job`, fixed kill/`Popen` and dying-worker drain queue races, and deterministically closed subprocess `stdout` pipes (zero `ResourceWarning`s).
- Preserved `needs_restore` on `offload_omlx_if_needed` failure returns, unified `find_ffmpeg_bin()` in `studio_core/config.py`, added engine allowlist validation, hardened `/api/models/import` and `/api/upload` (unlink invalid uploads, `FileNotFoundError` guards), and applied frontend queue/SSE/error/brief fixes.
- Added offline `unittest` regression suite in `tests/` (15 tests).

---

## Beta (`studio-ui` branch)

### Fast Cached Thumbnails, Lazy View Rendering & Socket Relief
- **Server-Side Disk-Cached Thumbnail Endpoint (`GET /api/thumb/{rel_path}` in `backend.py`):** Generates and caches optimized JPEG thumbnails in `outputs/.thumbs/` (via Pillow `LANCZOS` for large PNGs and `ffmpeg` frame extraction for `.mp4` videos) with `Cache-Control: public, max-age=31536000, immutable` (plus `max-age=86400` on `/outputs/*`), and automatically purges cached thumbs in `delete_history_item()` (`studio_core/runner.py`).
- **Zero Idle `<video>` Socket Starvation & Lazy Tab/Mode Rendering (`web/app.js`):** Replaced simultaneous `<video preload="metadata">` streams across Gallery and Filmstrips with `loading="lazy"` poster thumbnails + `.video-play-pill` badges, routed giant `>2.5 MB` / `>1600px` stage previews to cached `1600px` JPEGs while preserving raw full-res PNGs on **⬇ Download PNG** and **Lightbox 100%**, removed redundant `?t=${Date.now()}` cache-busters, deferred rendering of hidden views (`Simple` / `Enhance` / `Gallery`), and added `statusInFlight` + `document.hidden` poll guards — cutting cold page boot down to **0.71 MB** / **827 ms** with `0` video decoder elements in Gallery.

### ✦ Enhance — Photo Enhance Lab · 10,000× & Production Fixes
- **3-Way Topbar Mode Switch (`Simple` | `Advanced` | `✦ Enhance`):** Added a dedicated **Photo Enhance Lab · 10,000×** workspace ([10-enhance-lab-4x-split.png](docs/screenshots/10-enhance-lab-4x-split.png)) plus 1-click **✦ Enhance** hand-off buttons from Simple View Hero and the Scalable Lightbox.
- **4 Subprocess-Isolated Local Enhance Engines (`POST /api/enhance/photo`):**
  - **🔥 10,000× Ultra:** Chains **Qwen 4 Vision** photo diagnosis (`POST /api/qwen/diagnose-photo`) → **SeedVR2 3B** (or cached **Z-Image Turbo MLX**) neural super-resolution → CIE-LAB frequency-separation fusion & optical mastering (`studio_core/photo_enhance.py`).
  - **✨ Neural Re-Detail:** Qwen 4 Vision + Z-Image Turbo MLX micro-detail reconstruction with >=75% original chroma and low-frequency structure lock.
  - **🚀 SeedVR2 Super-Res:** Dedicated `mlxgen upscale --model AbstractFramework/seedvr2-3b-8bit` with wavelet color correction, `--vae-tiling`, `--low-ram`, and an inline one-click Download banner when uncached.
  - **⚡ Optical Pro Master:** Deterministic `<2s` OpenCV + NumPy + Pillow computational photography pass (`1×`/`2×`/`4×` progressive Lanczos up to `4096px`, edge-preserving denoise, highlight-safe white balance, CIE-LAB CLAHE, multi-scale clarity + edge-gated sharpening, adaptive filmic vibrance).
- **Interactive Before/After Split Comparator & Telemetry:** Drag-enabled `◧ Split Slider`, `Before`, `After`, and `◫ Side-by-Side` views, live sharpness gain %, physical MB delta, render duration, **↻ Enhance Again** chaining, and **▶ Animate Enhanced** I2V hand-off.
- **Production Reliability Fixes (`studio_core/runner.py`):** Kept `JOB_MANAGER._active_job_id` locked through `post_hook()` execution (preventing premature `IDLE` / SSE reconnect loops during SeedVR2 HQ promotion), preserved source aspect ratios in `start_promote_hq_job` instead of forcing `1024×1024`, and enabled `--low-ram` on `mlxgen upscale` for `4×` (`3072×4096`) renders.

### 4-Edge Dockable Simple View & Live ETA Progress (`ead4657`, `ec3cbab`)
- **4-Edge Snappable Control Dock:** Grounded `#control-dock` snaps cleanly to **Left**, **Right**, **Top**, or **Bottom** via header snap buttons or the `⋮⋮ Dock Controls` pointer drag-to-snap overlay, persisting across reloads in `localStorage`.
- **Fluid Responsive Layout & `1s–15s` Video Slider:** Top/Bottom docks switch to a balanced two-column grid; added a `1s–15s` (`25f–361f`) video length slider in Simple View.
- **Single-Strip Live Render Progress & ETA Bar:** Parses `mlxgen --json-events`, `ltx-2-mlx` phase headers and Stage 1 / Stage 2 `tqdm` step bars, and Hugging Face download `tqdm` byte/file bars into structured SSE events showing phase, `%`, elapsed time, ticking ETA, `s/step` or `MB/s` rate, and `Stop`.

### Hover Circle-`×` Delete & Full-Prompt Pop-Out Modal (`6cbe6a3`, `66332d9`)
- **Hover Circle-`×` Instant Delete:** Hovering over any image or video in **Gallery**, **Simple View Hero**, or the **Recent** filmstrip reveals a top-right circular `×` button that deletes both the `outputs/history.json` entry and the `.png`/`.mp4` file from `outputs/` via `DELETE /api/history/{history_id}`.
- **Full-Prompt Pop-Out Modal:** Clicking any truncated summary prompt in Simple View or Gallery opens a copyable modal (`Copy Prompt`, `Use in Prompt Box`, and corner `×` close) displaying **Model** details, **Render Time** (in minutes + clock time), and **Machine** hardware telemetry (`chip`, `ram_gb`, `macOS`, `hw_model`).

### Physical File Size Telemetry (`844df09`)
- Persists `file_size_bytes` and `file_size_mb` (`bytes / 1024²`) on every render in `outputs/history.json` (with automatic backfill for existing renders) and displays subtle `X.XX MB` readouts across Simple View, Gallery, Lightbox, and the Prompt Modal.

### Hardening, Offload & Media Updates (`4ec2062`, `f7cde34`, `2fbfd9d`)
- **Safe `launchd` Auto-Offload & Hardened Uploads:** Fixed oMLX offload/restore paths (`launchd` service management while refusing to unload when `active_requests > 0`), capped uploads at `25 MB` (keeping the newest 50 keyframes), and added `AGENTS.md` workflow rules.
- **Model-Aware I2I & UI Polish:** Added `image_strength` support for latent I2I models (skipping edit-reference models), added `preload="metadata"` on `<video>` thumbnails, fixed hero model name resolution on initial boot, and removed stale bytecode/dead beacon code.
- **Updated README Media:** Replaced outdated screenshots with 9 fresh `1280×860` UI screenshots (`01-simple-view-left.png`–`09-advanced-video-i2v-studio.png`) and uploaded [demo-ltx-2.3-i2v.mp4](docs/screenshots/demo-ltx-2.3-i2v.mp4) (`1280×704 · LTX-2.3 MLX int8 · 48kHz Audio · 0.62 MB`).

---

## Initial Release (`main` · `07a77d5`)
- 100% local Apple Silicon AI Image & Video Studio combining isolated `mlx-gen` and `ltx-2-mlx` subprocess execution (0 GB idle RAM), Warm Architectural Daylight UI (`Simple` + `Advanced` views + Scalable Lightbox), local oMLX Qwen 4 VLM integration (22 prompt presets, vision QA, I2V motion, RAM-aware auto-offload), zero-network HF cache scanner + live HF Hub discovery, and `stdio` MCP server (`mcp_server.py`).
