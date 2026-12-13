# AI Media Studio 2 · 100% Local Apple Silicon MLX

> **Status: Beta** — Active v2 UI & workflow updates live on [`dgooding/ai-media-studio-2`](https://github.com/dgooding/ai-media-studio-2). See the [Beta Changelog](#beta-changelog) and [CHANGELOG.md](CHANGELOG.md).

A fast, offline-capable **Apple Silicon AI Image & Video Studio** combining native MLX image/video generation (`mlx-gen` + `dgrauet/ltx-2-mlx`), a **Warm Architectural Daylight** web UI (`Simple` + `Advanced` views), **local oMLX Qwen 4 VLM** intelligence (prompt director, vision-guided I2V motion, draft QA, and automatic RAM offloading), and an on-demand **`stdio` MCP server** for Google Antigravity.

> **Zero Idle Memory Footprint:** Every render runs in an isolated child subprocess (`start_new_session=True`) and terminates cleanly upon completion—leaving **0 GB** of diffusion weights resident in unified memory.

---

## Current Key Features

- **4-Edge Dockable Simple View:** Grounded control rail snaps cleanly to **Left**, **Right**, **Top**, or **Bottom** via snap buttons or the `⋮⋮ Dock Controls` pointer drag-to-snap overlay, persisting your preferred layout in `localStorage`. Top and Bottom docks automatically reflow into a two-column horizontal layout.
- **1s–15s Video Length & Synchronized 48kHz Audio:** Simple View includes a live `1s–15s` (`25f–361f`) duration slider alongside `Draft` (`512×288`) → `HD` (`1280×704`) rendering and synchronized 48kHz stereo audio on `LTX-2.3 / LTX-2.5`.
- **Single-Strip Live Render Progress & ETA Bar:** Parses `mlxgen --json-events`, `ltx-2-mlx` phase headers and two-stage `tqdm` step bars, and Hugging Face download progress into real-time `%`, phase label, `s/step` or `MB/s` rate, elapsed time, ETA, and 1-click **Stop**.
- **Hover Circle-`×` Instant Delete (`DELETE /api/history/{id}`):** Hovering over any image or video in Gallery, Simple View Hero, or the Recent filmstrip reveals a circular `×` button that removes both the `outputs/history.json` entry and the `.png`/`.mp4` file from disk.
- **Full-Prompt Pop-Out Modal with Telemetry:** Clicking any truncated summary prompt opens a copyable pop-out modal (`Copy Prompt`, `Use in Prompt Box`, and corner `×` close) showing **Model** details, **Render Time** (in minutes), and **Machine** hardware telemetry (`Apple Silicon chip`, unified RAM, macOS version, model ID).
- **Physical File Size Telemetry:** Automatically records `file_size_bytes` / `file_size_mb` on every generated file and subtly displays `X.XX MB` across Simple View, Gallery, Lightbox, and the Prompt Modal.
- **100% Local & Air-Gap Locked (`HF_HUB_OFFLINE`):** Render subprocesses run completely offline by default; only explicit **Download Now** and **Scan HF Hub** actions access Hugging Face.
- **Local oMLX Qwen 4 VLM Director & RAM Auto-Offload:** 22 image/video prompt presets, vision-guided **I2V Auto-Motion**, **Qwen 4 QA** draft inspection, and automatic RAM-aware Qwen 4 offload/restore (never unloading while `active_requests > 0`).
- **Draft → HQ Promotion, Image Editing (I2I) & Scalable Lightbox:** Lock exact seeds for `1024×1024` (+ optional SeedVR2 `2x` upscale) or `1280×704` HQ promotion, run model-aware I2I (`Edit This`), or inspect images in the full-viewport `Fit` ↔ `100%` Daylight Lightbox.
- **Hardware-Aware Model Registry & `stdio` MCP Server:** Zero-network Hugging Face cache scanner with 64 GB hardware-fit badges, custom/unfiltered HF repo discovery, and an Antigravity `stdio` MCP server (`mcp_server.py`).

---

## Core 6 Feature Walkthrough

### 1. Simple View — 4-Edge Docked Left Rail & Playing HQ Sample Video
A distraction-free studio workspace with the grounded control dock snapped to the left, **Downloaded-Only Model Selector**, **22 Prompt Styles**, one-click actions, and the uncropped `RECENT` filmstrip displaying subtle `X.XX MB` sizes.

![Simple View Left Dock](docs/screenshots/01-simple-view-left.png)

**Sample Video Playing on Stage (included in repo):** [▶ Watch / Download HQ I2V Video — `1280×704 · 0.62 MB · seed 1543700807`](docs/screenshots/demo-ltx-2.3-i2v.mp4)

| Spec | Value |
| --- | --- |
| **Model** | `LTX-2.3 MLX (int8 · Audio+Video Sync) (dgrauet/ltx-2.3-mlx-q8) · 49f · 48kHz Audio` |
| **Render Time** | `Not recorded` *(all new renders record duration in minutes automatically)* |
| **Machine** | `Apple M1 Max · 64 GB Unified RAM · macOS 27.2.1 (MacBookPro18,2) (this Mac)` |

---

### 2. Bottom-Docked Video Mode (`1s–15s` Length Slider & 2-Column Rail)
Snap the control rail to **Bottom** (or **Top** / **Right**) at any time. Selecting **Video** or **I2V** reveals the `1s–15s` (`25f–361f`) length slider and live RAM offloading guidance inside a balanced horizontal two-column layout.

![Simple View Bottom Dock Video Mode](docs/screenshots/02-simple-view-bottom-video.png)

---

### 3. Clickable Prompt Text → Full-Prompt Pop-Out Modal
Clicking any truncated prompt in Simple View or Gallery opens a centered pop-out dialog showing the **Model**, **Render Time (in minutes)**, **Machine** hardware specs, the full copyable prompt (`Copy Prompt` / `Use in Prompt Box`), and a corner `×` close button.

![Full Prompt Pop-Out Modal with Specs](docs/screenshots/03-prompt-specs-modal.png)

---

### 4. Gallery with Hover Circle-`×` Instant Delete & `MB` Telemetry
Advanced → **Gallery** displays every stored local image and video with subtle `X.XX MB` file sizes, clickable prompt summaries, **Promote to HQ** / **Send to I2V** / **Qwen 4 Inspect** actions, and a top-right circular hover `×` button to delete unwanted renders directly from disk.

![Gallery with Hover Circle-X Delete](docs/screenshots/04-gallery-hover-delete.png)

---

### 5. Hardware-Aware Model & LoRA Registry + Live HF Scanner
Zero-network cache scanning labels local checkpoints **`Already Downloaded`** (with exact symlink-resolved disk usage) or **`Not Cached`** alongside 64 GB fit badges (`★ Recommended · 64GB`, `Fits · 64GB (--low-ram)`), plus on-demand Hugging Face Hub discovery for new MLX checkpoints and LoRAs.

![Model Manager and Live Hugging Face Scanner](docs/screenshots/05-model-manager-hf-scanner.png)

---

### 6. Advanced Image Studio (Base, Unfiltered, LoRA Stack & I2I)
Full control over **Base** and **Unfiltered / Abliterated** checkpoints, family-filtered **LoRA** scales, model-aware **Edit This (I2I)** reference images, Draft (`512×512`) → HQ (`1024×1024` + optional SeedVR2 `2x` upscale), and Qwen 4 prompt rewriting.

![Advanced Image Studio](docs/screenshots/06-advanced-image-studio.png)

---

## More Screenshots & UI Details

| Simple View Hover Delete & Scale Pill | Scalable Daylight Lightbox (`Fit` ↔ `100%`) |
| --- | --- |
| ![Simple View Hover Delete](docs/screenshots/07-simple-hover-delete.png) | ![Scalable Daylight Lightbox](docs/screenshots/08-scalable-daylight-lightbox.png) |
| Hover over any hero render or Recent filmstrip thumbnail in Simple View to reveal the circular `×` delete button and `⤢ Click to Scale` hint. | Full-viewport `Fit` ↔ `100%` zoom, `+`/`−` controls, `0.36 MB` physical size telemetry, `Upgrade to HD`, and `Animate This`. |

### Advanced Video & I2V Studio (`LTX-2.3 / 2.5` + 48kHz Audio & `Wan 2.2`)
Full Text-to-Video and Image-to-Video controls with 48kHz synchronized audio, `--low-ram` streaming, I2V keyframe conditioning, and Qwen 4 Vision Auto-Motion.

![Advanced Video and I2V Studio](docs/screenshots/09-advanced-video-i2v-studio.png)

### Photo Enhance Lab · 10,000× (`Simple` | `Advanced` | `✦ Enhance`)
Dedicated multi-stage local photo restoration & super-resolution workspace (`POST /api/enhance/photo`, `POST /api/qwen/diagnose-photo`) with 4 local engines (**`10,000× Ultra`**, **`Neural Re-Detail`**, **`SeedVR2 3B Super-Res`**, **`Optical Pro Master`**), `1×`/`2×`/`4×` scaling up to `4096px`, Qwen 4 Vision optical diagnosis, CIE-LAB frequency-separation identity/color lock (`studio_core/photo_enhance.py`), and an interactive Before/After draggable split slider.

![Photo Enhance Lab 10,000x Before and After Split Slider](docs/screenshots/10-enhance-lab-4x-split.png)

<!-- ADD MORE SCREENSHOTS BELOW AS FEATURES LAND -->

---

## What's Next (Beta Roadmap)

Room reserved here for ongoing AI Media Studio 2 updates:
- [ ] Live render progress bar & real-time ETA capture screenshot on an active render
- [ ] Per-model render speed benchmarks (`Apple M1 Max 64 GB` vs. quantizations)
- [ ] Batch gallery cleanup & export tools

---

## Beta Changelog

Recent upgrades leading up to **AI Media Studio 2** — full history in [CHANGELOG.md](CHANGELOG.md):

- **✦ Photo Enhance Lab · 10,000× & Production Reliability Fixes:** Added topbar `✦ Enhance` mode with 4 local engines (`10,000× Ultra`, `Neural Re-Detail`, `SeedVR2 3B`, `Optical Pro`), Qwen 4 Vision photo diagnosis (`/api/qwen/diagnose-photo`), OpenCV CIE-LAB optical mastering & frequency-separation identity/color lock (`studio_core/photo_enhance.py`), interactive Before/After draggable split slider, aspect-preserving `Promote to HQ`, and post-hook job-lock safety (`studio_core/runner.py`).
- **4-Edge Dockable Simple View & Live ETA Progress (`ead4657`, `ec3cbab`):** Snap the grounded control rail to `Left`, `Right`, `Top`, or `Bottom` via snap buttons or the `⋮⋮ Dock Controls` drag handle, adjust video length with a `1s–15s` slider, and track renders/downloads via a single-strip live progress bar (`%`, phase, `s/step` or `MB/s` rate, elapsed time, ETA, `Stop`).
- **Hover Circle-`×` Instant Delete (`6cbe6a3`):** Hover over any image or video in Gallery, Simple View Hero, or the Recent filmstrip to reveal a circular `×` button that deletes both the `outputs/history.json` record and the media file from `outputs/`.
- **Full-Prompt Pop-Out Modal with Specs (`6cbe6a3`, `66332d9`):** Click any truncated prompt summary to open a copyable pop-out modal showing **Model**, **Render Time** (in minutes), and **Machine** hardware telemetry (`chip`, unified RAM, macOS version, model ID) plus a corner `×` close button.
- **Physical File Size Telemetry (`844df09`):** Records `file_size_bytes` and `file_size_mb` for every stored render and subtly displays `X.XX MB` across Simple View, Gallery, Lightbox, and the Prompt Modal.
- **Hardening, Offload & Visual Showcase (`4ec2062`, `f7cde34`, `7f8e24f`):** Safe `launchd` oMLX auto-offload/restore, 25 MB upload cap, model-aware I2I `--image-strength` routing, 9 fresh screenshots (`01`–`09`), and uploaded `1280×704` LTX-2.3 HQ sample video ([demo-ltx-2.3-i2v.mp4](docs/screenshots/demo-ltx-2.3-i2v.mp4)).

---

## Key Architecture Highlights

### Isolated 3-Venv Subprocess Architecture
To avoid dependency conflicts between inference packages and guarantee **0 GB idle RAM**:
- `.venv` (Python 3.12): Thin FastAPI + SSE server, `mcp` `stdio` server, `psutil`, `httpx`, `pillow`, `huggingface_hub`.
- `.venv-mlxgen` (Python 3.12): [`lpalbou/mlx-gen`](https://github.com/lpalbou/mlx-gen) for Z-Image Turbo, FLUX.2/3 Klein, Qwen Image, Wan 2.2, Bernini-R, MiniMax H3, and SeedVR2 upscaling.
- `engines/ltx-2-mlx/.venv` (Python 3.12): [`dgrauet/ltx-2-mlx`](https://github.com/dgrauet/ltx-2-mlx) for native MLX LTX-2.3 & LTX-2.5 with 48kHz synchronized audio and `--low-ram` block streaming.

### Automatic RAM-Aware oMLX Qwen 4 Offloading
When a heavy video or full-precision render requires more unified memory than is currently free:
1. If **Qwen 4 Enhance** is enabled, Qwen 4 rewrites your prompt *before* memory is freed.
2. `offload_omlx_if_needed()` checks live `psutil` available RAM and `/api/status` on oMLX (`model_memory_used`, `active_requests`), refusing to unload whenever `active_requests > 0`.
3. If headroom is tight (or the model is marked `Heavy` / HQ Video), it unloads Qwen 4 via the oMLX admin API or `launchctl`, runs the isolated render, and automatically restores oMLX in a `finally:` block once the child process exits.

### 22 Cinematography & Audiovisual Prompt Presets (`studio_core/presets.py`)
- **11 Image Presets:** `Auto Director`, `Editorial Portrait (85mm f/1.4)`, `Cinematic Film Still (35mm Anamorphic)`, `Macro Studio Product (100mm Macro)`, `Architectural Daylight (24mm Tilt-Shift)`, `Moody Neo-Noir / Rainy Night`, `Golden Hour Documentary (50mm f/1.8)`, `Fashion / Glamour Studio`, `Fine Art Painterly`, `Modern Anime / Cel Keyframe`, `Clean Typography & Editorial Poster`.
- **11 Video / I2V Presets:** `Auto Video Director`, `Slow Cinematic Push-In (Dolly In)`, `360° Commercial Product Orbit`, `Epic Pull-Back Reveal (Dolly Out)`, `Handheld Documentary Tracking`, `Slow-Motion Hero Action`, `Locked-Off Static Living Still (Best for I2V)`, `FPV / Low-Angle Forward Glide`, `Dialogue & Character Beat (LTX Audio)`, `Intimate Close-Up / Sensual Soft Motion`, `Atmospheric Timelapse / Light Shift`.

---

## Quick Start (Apple Silicon macOS)

### Prerequisites
- Apple Silicon Mac (`arm64`, 32 GB+ or 64 GB unified memory recommended)
- [`uv`](https://docs.astral.sh/uv/), `ffmpeg`, and `git` (`brew install uv ffmpeg git`)
- Optional: [oMLX](https://omlx.ai) running on `http://127.0.0.1:8000/v1` with a Qwen 4 VLM model for prompt rewriting, vision I2V motion, and draft QA (graceful offline fallback is built in if oMLX is not running).

### Install & Launch
```bash
git clone https://github.com/dgooding/ai-media-studio-2.git
cd ai-media-studio-2
./setup.sh
./start_studio.sh
```
The studio opens at **`http://127.0.0.1:7860`**.

### Air-Gap / Offline Lock
By default, `100% LOCAL · ZERO CLOUD` (`offline_lock: true`) sets `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` on every generation subprocess. Models are only fetched from Hugging Face when you explicitly click **`Download Now`** (or run `mlxgen download`). For gated repos (e.g., FLUX.2/3 Klein or official Lightricks LTX-2.5), authenticate once with `hf auth login` or set `HF_TOKEN`.

---

## Antigravity `stdio` MCP Server

Register `mcp_server.py` in `~/.gemini/config/mcp_config.json` using the studio's `.venv` Python:

```json
{
  "mcpServers": {
    "local-media-studio": {
      "command": "/path/to/ai-media-studio-2/.venv/bin/python",
      "args": ["/path/to/ai-media-studio-2/mcp_server.py"],
      "env": {
        "OMLX_BASE_URL": "http://127.0.0.1:8000/v1"
      }
    }
  }
}
```

Exposed MCP tools: `enhance_prompt_local`, `suggest_i2v_motion_local`, `inspect_output_local`, `list_models`, `discover_new_models`, `generate_image`, `generate_video`, `image_to_video`, `promote_to_hq`, and `launch_studio_ui`.

---

## End-to-End Verification Script

```bash
.venv/bin/python test_workflow.py
# Optional full HQ + I2V verification (requires a cached video checkpoint):
.venv/bin/python test_workflow.py --promote-hq --i2v
```

---

## Running as a service

The studio runs under a user launchd agent so it survives terminal and IDE exits:

```bash
launchctl kickstart -k gui/$UID/com.user.ai-media-studio   # restart
launchctl print gui/$UID/com.user.ai-media-studio          # status
tail -f outputs/studio_server.log                          # logs
```

Plist: `~/Library/LaunchAgents/com.user.ai-media-studio.plist` (`RunAtLoad`, `KeepAlive`).

## Runtime notes

- Ports: studio `127.0.0.1:7860`, local Qwen 4 via oMLX `127.0.0.1:8000` (separate LaunchAgent, shared with other apps).
- Only one render runs at a time; a second request returns HTTP 409.
- Auto-offload unloads the oMLX LaunchAgent (frees ~30 GB) only when a render needs the RAM and no request is in flight, then bootstraps it again. With `KeepAlive: true`, `omlx stop` alone cannot free memory.
- `offline_lock` applies to render subprocesses (`HF_HUB_OFFLINE=1`). The explicit "Scan HF Hub" action is the only intended network call.
- Uploads are capped at 25 MB; the newest 50 keyframes are kept.
- `127.0.0.1:8787` is not part of this app.

## License

[MIT](LICENSE)
