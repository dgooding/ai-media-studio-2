# AI Media Studio · 100% Local Apple Silicon MLX

> **Status: Beta (`studio-ui` branch)** — Active UI & workflow upgrades are landing on `studio-ui` ahead of merging to `main`. See the [Beta Changelog](#beta-changelog-studio-ui) and [CHANGELOG.md](CHANGELOG.md).

A fast, offline-capable **Apple Silicon AI Image & Video Studio** combining native MLX image/video generation (`mlx-gen` + `dgrauet/ltx-2-mlx`), a **Warm Architectural Daylight** web UI (`Simple` + `Advanced` views), **local oMLX Qwen 4 VLM** intelligence (prompt director, vision-guided I2V motion, draft QA, and automatic RAM offloading), and an on-demand **`stdio` MCP server** for Google Antigravity.

> **Zero Idle Memory Footprint:** Every render runs in an isolated child subprocess (`start_new_session=True`) and terminates cleanly upon completion—leaving **0 GB** of diffusion weights resident in unified memory.

---

## Visual Feature Walkthrough

### 1. Simple View — 4-Edge Dockable Studio & Downloaded-Only Selector
A calm, studio-first canvas with a grounded **4-edge dockable control rail** (`Left` / `Right` / `Top` / `Bottom` snap buttons and drag-to-snap handle), full-height uncropped preview stage, clickable `RECENT` filmstrip with subtle physical `MB` sizes, hover circle-`×` delete, **clickable full-prompt pop-out modal** (with Model, Render Time in minutes, and Machine telemetry), **Downloaded-Only Model Dropdown** (`#simple-model-select`), **22-Preset Prompt Style Rewriter**, single-strip live ETA progress bar, and live **Auto-Offload Qwen 4** memory telemetry in the top bar.

![Simple View](docs/screenshots/01-simple-view.png)

> **Sample Render (shown above):** [▶ Watch / Download HQ I2V Video — `1280×704 · LTX-2.3 MLX int8 · 48kHz Audio · 0.62 MB`](docs/screenshots/demo-ltx-2.3-i2v.mp4)

---

### 2. Uncropped Fluid Scaling & Click-to-Expand Daylight Lightbox
Every preview box across Simple View, Advanced Stage, and Gallery uses `object-fit: contain` responsive sizing so 100% of square (`1:1`), portrait, and landscape renders stay uncropped and rescale dynamically as you resize your browser window. Clicking any image opens the full-viewport **Daylight Lightbox** (`Fit` ↔ `100%` native pixel zoom, `+`/`−` step zoom, `←`/`→` history browsing, and 1-click `Upgrade to HD` / `Animate This`).

![Scalable Daylight Lightbox](docs/screenshots/02-scalable-lightbox.png)

---

### 3. Advanced Image Studio & Local Qwen 4 Vision QA
Full control over **Base Models** (`Z-Image Turbo`, `FLUX.2/3 Klein`, `Qwen Image`), **Unfiltered / Abliterated Checkpoints**, **Family-Filtered LoRA Stacks** (`0.0–1.5`), seeds, steps, and **Draft (`512×512`) → HQ (`1024×1024` + optional SeedVR2 `2x` upscale)** promotion. Local **Qwen 4 VLM** (`Qwen4-35B-A3B-oQ6e-mtp`) visually inspects drafts (`score/10`, strengths, notes) and offers a 1-click **Apply Refined Prompt** button.

![Advanced Image Studio with Qwen 4 Vision QA](docs/screenshots/03-advanced-image-studio.png)

---

### 4. Advanced Video & I2V Studio (`LTX-2.3 / 2.5` + 48kHz Sync Audio & `Wan 2.2`)
Supports both Text-to-Video and Image-to-Video (`Send to I2V` or drag-and-drop keyframe) with **Base** and **Unfiltered Audio+Video** checkpoints (`MLXBits/ltx-2.3-10eros-*`, `dgrauet/ltx-2.3-mlx-q8/q4`, `mlx-community/ltx-2.5-mlx-q8`, `Wan 2.2`, `Bernini-R`, `MiniMax H3`), **Synchronized 48kHz Stereo Audio** toggle, **Qwen 4 Vision Auto-Motion**, and **11 Video Choreography Presets**.

![Advanced Video and I2V Studio](docs/screenshots/04-advanced-video-i2v.png)

---

### 5. Hardware-Aware Model Registry & Live Hugging Face MLX Scanner
- **Zero-Network Cache Scanner (`scan_hf_cache()`):** Inspects `~/.cache/huggingface/hub` and `./models` completely offline, labeling each model **`Already Downloaded`** (with exact symlink-resolved disk size) or **`Download Now`**, plus gating status (`HF_TOKEN`). Also auto-discovers newly cached MLX media models while ignoring pure text LLMs.
- **64 GB Hardware-Fit Badges:** Scores every checkpoint against your Mac's unified RAM alongside active oMLX Qwen 4 (`★ Recommended · 64GB`, `Fits · 64GB (--low-ram)`, or `Heavy · Pause oMLX`).
- **On-Demand Live HF Scanner:** Search Hugging Face Hub on demand (filtering out incompatible GGUF/FP8 repos) and import new MLX models or LoRAs into `models.json` with one click.

![Model Manager and Live Hugging Face Scanner](docs/screenshots/05-model-manager-hf-scanner.png)

---

### 6. Uncropped Gallery with Draft → HQ Promotion & I2V Chaining
Every local render is saved to `outputs/history.json` with seed, prompt, model, and lineage metadata so you can inspect any image with Qwen 4 Vision, **Promote to HQ** using the exact locked seed, or **Send to I2V** in one click.

![Uncropped Gallery](docs/screenshots/06-gallery-uncropped.png)

---

## Beta Changelog (`studio-ui`)

Recent upgrades on the **Beta** (`studio-ui`) branch since `main` (`07a77d5`) — full history in [CHANGELOG.md](CHANGELOG.md):

- **4-Edge Dockable Simple View & Live ETA Progress (`ead4657`, `ec3cbab`):** Snap the grounded control rail to `Left`, `Right`, `Top`, or `Bottom` via snap buttons or the `⋮⋮ Dock Controls` drag handle, adjust video length with a `1s–15s` slider, and track renders/downloads via a single-strip live progress bar (`%`, phase, `s/step` or `MB/s` rate, elapsed time, ETA, `Stop`).
- **Hover Circle-`×` Instant Delete (`6cbe6a3`):** Hover over any image or video in Gallery, Simple View Hero, or the Recent filmstrip to reveal a circular `×` button that deletes both the `outputs/history.json` record and the media file from `outputs/`.
- **Full-Prompt Pop-Out Modal with Specs (`6cbe6a3`, `66332d9`):** Click any truncated prompt summary to open a copyable pop-out modal showing **Model**, **Render Time** (in minutes), and **Machine** hardware telemetry (`chip`, unified RAM, macOS version, model ID) plus a corner `×` close button.
- **Physical File Size Telemetry (`844df09`):** Records `file_size_bytes` and `file_size_mb` for every stored render and subtly displays `X.XX MB` across Simple View, Gallery, Lightbox, and the Prompt Modal.
- **Hardening, Offload & Media Updates (`4ec2062`, `f7cde34`, `2fbfd9d`):** Safe `launchd` oMLX auto-offload/restore, 25 MB upload cap, model-aware I2I `--image-strength` routing, updated Simple View screenshot, and uploaded `1280×704` LTX-2.3 HQ sample video ([demo-ltx-2.3-i2v.mp4](docs/screenshots/demo-ltx-2.3-i2v.mp4)).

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
2. `offload_omlx_if_needed()` checks live `psutil` available RAM and `/api/status` on oMLX (`model_memory_used`, `active_requests`).
3. If headroom is tight (or the model is marked `Heavy` / HQ Video), it unloads Qwen 4 via the oMLX admin API (when a token is set) or `omlx stop --timeout 15`, runs the render, and automatically restores oMLX (`omlx start --no-wait`) in a `finally:` block once the child process exits.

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
git clone https://github.com/dgooding/ai-media-studio.git
cd ai-media-studio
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
      "command": "/path/to/ai-media-studio/.venv/bin/python",
      "args": ["/path/to/ai-media-studio/mcp_server.py"],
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
- Auto-offload unloads the oMLX LaunchAgent (frees ~30 GB) only when a render needs the RAM and no request is in
  flight, then bootstraps it again. With `KeepAlive: true`, `omlx stop` alone cannot free memory.
- `offline_lock` applies to render subprocesses (`HF_HUB_OFFLINE=1`). The explicit "Scan HF Hub" action is the only
  intended network call.
- Uploads are capped at 25 MB; the newest 50 keyframes are kept.
- `127.0.0.1:8787` is not part of this app.

## License

[MIT](LICENSE)
