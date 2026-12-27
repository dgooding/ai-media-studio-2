# AI Media Studio — Model Handoff

> Generated: 2026-12-26T22:10:00-07:00

---

## 1. Project Snapshot & Git State

- **Repo:** `/Users/aiserver/ai-media-studio`
- **GitHub repo:** https://github.com/dgooding/ai-media-studio-2 (remote `studio2`, branch `main`; stale remote `origin` no longer exists)
- **GitHub Release:** https://github.com/dgooding/ai-media-studio-2/releases/tag/v1.1.0 (asset: `AI-Media-Studio-1.1.0-arm64.dmg`, 515 KB, zero bundled weights, zero personal paths)
- **Raw Handoff URL (for external AIs):** https://raw.githubusercontent.com/dgooding/ai-media-studio-2/main/HANDOFF.md
- **Branch:** `studio-ui`
- **Notable additions in v1.1.0:** Commercial Easy Mode + effortless `← Easy Mode` (`⌘⇧E`) switching across topbar/footer/System/View menu, model license metadata (`license`, `commercial_ok`) + `z-image-turbo-8bit` commercial default, opt-in GitHub Release checker (`POST /api/app/check-release`), hardened native Swift host + notarization guide (`docs/RELEASE_SIGNING.md`), `JobManager`/`oMLX`/`upload` reliability fixes, and offline `unittest` regression suite (`tests/`, 15 tests).
- **Working tree:** clean (synced with `studio2/main`)
- **Git rule:** Commit locally on `studio-ui`; only push to `studio2` (`git push studio2 studio-ui:main`) when explicitly requested by the user.
- **Packaged app:** `/Applications/AI Media Studio.app` (signed, `codesign --verify --deep --strict` PASS)
- **Distributable DMG:** `/Users/aiserver/ai-media-studio/dist/AI-Media-Studio-1.1.0-arm64.dmg` (515K, `hdiutil verify` VALID, zero bundled model weights)
- **Live services:**
  - App UI / API: `http://127.0.0.1:7860/` (FastAPI/Uvicorn launched by the native app)
  - Local LLM/VLM (oMLX): `http://127.0.0.1:8000/v1` (`Huihui-Qwen3.5-9B-abliterated-mlx-4bit`, `omlx: true`)

---

## 2. Hardware, Environments & Cached Default Models

- **Host:** Apple Silicon macOS (`arm64`), 64 GB unified RAM
- **Zero-Homebrew runtime:** `imageio-ffmpeg` symlinked to `.venv/bin/ffmpeg` -> FFmpeg 9.0
- **Virtualenvs & Engines:**
  - `.venv` — Python 3.12 (`fastapi`, `uvicorn`, `huggingface-hub`, `hf-xet`, `imageio-ffmpeg`, `pillow`, `psutil`, `httpx`)
  - `.venv-mlxgen` — `mlx-gen 0.41.1`, `mlx 0.32.5` (**CRITICAL: do NOT upgrade `mlx` to `0.33.0`**)
  - `engines/ltx-2-mlx/.venv` — `ltx-2-mlx 0.19.1`
  - `engines/ml-sharp/.venv` — `sharp==0.1`, `torch==2.16.0` (MPS; invoked via `studio_core/sharp_predict.py` to bypass CUDA-only `gsplat` in the stock `sharp predict` CLI)
- **Cached local default models (uncensored defaults where applicable):**
  - Image: `darknight9121/FLUX.2-klein-base-9B-bucket-uncensored`
  - Video: `MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4`
  - Text/VLM helper: `mlx-community/gemma-3-12b-it-4bit` & oMLX `vanch007/Huihui-Qwen3.5-9B-abliterated-mlx-4bit`
  - 3D Gaussian Splatting: `apple/Sharp` (2.6 GB)

---

## 3. Architecture & Key File Map

- `backend.py` (968 lines) — FastAPI routes, strict offline `403` gates (`allow_online_once: true` required for downloads/updates), CSP (`script-src 'self'`), CSRF `403`, FIFO job queue, history & outputs serving.
- `studio_core/`:
  - `runner.py` (2,392 lines) — job execution
  - `catalog.py` (1,831 lines) — model catalog & defaults
  - `omlx.py` (1,074 lines) — loopback oMLX lifecycle & auto-offload
  - `photo_enhance.py` (357 lines) — photo enhancement pipeline
  - `presets.py` (292 lines) — generation presets
  - `config.py` (162 lines) — config loading/persistence
  - `sharp_predict.py` (92 lines) — MPS Apple SHARP runner (bypasses `gsplat`)
- `web/`:
  - `app.js` (4,235 lines) — frontend state, API wiring, Studio Mode & Simple Mode handlers
  - `styles.css` (2,607 lines) — sharp architectural monochrome CSS + single signal accent
  - `index.html` (1,770 lines) — shared modals, 8-tab Studio shell, `#simple-shell`
  - `splat_viewer.js` (828 lines) — local 120 FPS WebGL2 3DGS viewer
  - `theme.js` (1 line) — pre-paint `data-theme` & `data-ui-mode` initializer (externalized for strict CSP)
- `macos_app/`:
  - `main.swift` (746 lines) — native Swift `WKWebView` locked to localhost
  - `build_app.sh` (147 lines) — `.app` bundler & codesign
  - `build_dmg.sh` (62 lines) — distributable DMG builder (no bundled weights)
  - `update_app.sh` (101 lines) — built-in updater
- Root config/tooling: `models.json`, `mcp_server.py`, `setup.sh`, `config.json` (gitignored, mode `600`).

---

## 4. Chronology of Completed Work (`studio-ui` commits)

- `3c76095` — Architectural monochrome UI overhaul, Easy mode, uncensored defaults, native Swift `.app`, DMG, built-in updater.
- `8e225a3` — Zero-Homebrew runtime (bundled FFmpeg 9.0), FIFO queue, batching, aspect ratios, end frame, cache cleanup.
- `8b48501` — Strict offline lockdown (`403` gates + explicit `#online-confirm-modal`, CSP `script-src 'self'`, CSRF `403`, loopback-only oMLX, zero telemetry, `config.json` mode `600`, WKWebView localhost lock).
- `b1b5924` & `192bc37` — Scene tab multi-keyframe consistent character/dynamic video (`FLUX.2` multi-ref + `LTX-2.3`) + 1-click Quick Character Angles (`POST /api/scene/angles-from-photo`).
- `3df3a19` — Offline 3D tab with Apple SHARP 3DGS + local 120 FPS WebGL2 splat viewer (`web/splat_viewer.js`).
- `6271bd9` & `d8c2c28` — 1280px header breakpoint & preset select chevron width polish.
- `73ec438` — **Simple Mode** senior/non-technical default frontend with 1-click `Studio Mode` toggle:
  - `web/theme.js` sets `data-ui-mode="simple"` by default (or `studio` from `localStorage.studio_ui_mode`) before first paint.
  - `#simple-shell` in `web/index.html` shares `#online-confirm-modal`, `#lightbox-modal`, and `#toast-stack` with Studio Mode:
    - Home (`"What would you like to do?"`) with 2×2 large cards: **Fix a Photo**, **Make a 3D Photo**, **Bring a Photo to Life**, **Make a Picture**, plus recent items and **My Creations** (`All | Photos | Videos | 3D Photos`).
    - Topbar (`56px`) with `Private · Offline` pill, `My Creations`, `Light`/`Dark`, and `Studio Mode` (`#open-studio-btn`); Studio Mode topbar has `Simple` (`#open-simple-btn`).
    - All 4 flows call existing backend endpoints (`/api/enhance/photo` with `ai_strength: 0.25`, `/api/world/generate`, `/api/world/export-video`, `/api/generate/video`, `/api/generate/image`, `/api/download` via `#online-confirm-modal`).
    - WebGL2 lifecycle: `applyUiMode()` and `openSimpleView()` call `destroy()` on the inactive `SplatViewer` (`smp3dViewer` vs `w3dViewer`) so only one WebGL2 context runs at a time.
- `0793f6a` — Added `HANDOFF.md` and pushed `studio-ui` to `studio2/main`, plus published GitHub Release `v1.0.0` (`AI-Media-Studio-1.0.0-arm64.dmg`).
- `33bfe1b` — Replaced all legacy `docs/screenshots/*` with 9 freshly generated/captured showcase PNGs (`00-hero-showcase.png`..`08-showcase-outputs.png`, **zero user gallery images, zero personal paths, zero auto-discovered checkpoints**), redesigned `README.md` as a flagship macOS download page, and updated Release `v1.0.0` notes.

---

## 5. Non-Negotiable Rules & Known Pitfalls

- **Visual design system:** Sharp monochrome + single `#E05A2B`/`#D94E1F` signal accent, `border-radius` strictly `0–2px`, zero decorative emojis, zero `alert()`, zero inline `<script>` (breaks CSP `script-src 'self'`), zero external URLs/CDNs.
- **Security & offline invariant:** Never weaken offline `403` gates, CSRF protection, loopback-only oMLX, `config.json` mode `600`, zero telemetry, or WKWebView localhost lock.
- **Preserve full backend & 8-tab Studio Mode:** Simple Mode is a frontend layer only; all 8 Studio tabs and backend options must remain 100% intact and fit on one row at `1280×800`.
- **Known gotchas already fixed (do not regress):**
  - `POST /api/enhance/photo` (`EnhancePhotoReq`) validates `0.10 <= ai_strength <= 0.55` (sending `0.0` returns HTTP 422).
  - Do not call `sharp predict` CLI directly (fails with `ModuleNotFoundError: gsplat` on macOS); always use `studio_core/sharp_predict.py`.
  - `web/splat_viewer.js` uses uniform stride sampling + `550k` splat default + `0.65` low-pass filter to prevent Swiss-cheese holes.
  - Do not upgrade `mlx` in `.venv-mlxgen` from `0.32.5` to `0.33.0`.
- **User workflow preference:** Keep replies concise; do not append unsolicited extra recommendations; only push when explicitly requested.

---

## 6. Verification Status & Standard Build/Test Loop

### Verified Passing on `73ec438`
- `node --check web/theme.js web/splat_viewer.js web/app.js`
- Static audit: `0` inline `<script>`, `0` external URLs, `0` `border-radius >= 3px`, `0` `alert()`, `0` emojis, `73/73` Simple Mode DOM IDs matched, `0` duplicate IDs.
- DMG build & signature: `dist/AI-Media-Studio-1.0.0-arm64.dmg` (467K, `hdiutil verify` VALID), `/Applications/AI Media Studio.app` `codesign --verify --deep --strict` PASS.
- Live server checks: HTTP `200` on `/`, assets, `/api/status`, `/api/models`, `/api/history` (`63` items including `/outputs/world_4d67cbe70d.ply`), strict CSP/nosniff/DENY headers, `offline_lock: true`, `omlx: true`.

### Open / Next Steps
1. **Live Visual/Interactive Browser Audit of Simple Mode (optional/pending):**
   Previously skipped only because Chrome remote debugging (`chrome://inspect/#remote-debugging`) was not enabled (`DevToolsActivePort` missing). Checklist at `http://127.0.0.1:7860/`:
   - Clear `localStorage.studio_ui_mode`, verify default `data-ui-mode="simple"`, capture `1440×900` dark & light screenshots.
   - Click all 4 cards + `← Back to Home`; verify starter chip `Cozy Snowy Cabin` populates `#smp-pic-prompt`.
   - Open `My Creations` -> `3D Photos` -> `Open` on `/outputs/world_4d67cbe70d.ply`, verify interactive WebGL2 canvas + controls.
   - Toggle `Studio Mode`, resize to `1280×800`, verify all 8 tabs + `Simple`/`Light`/`System` fit on one row (`scrollWidth <= clientWidth`), toggle back to `Simple`.
   - Assert `0` console errors, WebGL errors, CSP violations, and HTTP >= 400 responses.
2. **User Feedback Iteration Loop:** After any edit to `web/`, `backend.py`, `studio_core/`, or `macos_app/`:
   ```bash
   cd /Users/aiserver/ai-media-studio
   node --check web/theme.js web/splat_viewer.js web/app.js
   /bin/bash macos_app/build_dmg.sh
   hdiutil verify dist/AI-Media-Studio-1.0.0-arm64.dmg
   codesign --verify --deep --strict "/Applications/AI Media Studio.app"
   open -a "/Applications/AI Media Studio.app"
   curl -s http://127.0.0.1:7860/api/status
   ```
   Then commit locally on `studio-ui` (only push when explicitly requested).
