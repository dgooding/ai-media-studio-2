<div align="center">

# AI Media Studio

**Simple enough for anyone. Powerful enough for pros.**

A 100% local, offline-first native macOS app for Apple Silicon. Generate images, 48kHz audio video, interactive 3D photos, and 4× restorations — privately on your Mac with zero cloud, zero subscriptions, and zero telemetry.

<p>
  <img src="https://img.shields.io/badge/macOS-Apple%20Silicon%20(arm64)-111317?style=flat-square&logo=apple&logoColor=white" alt="macOS Apple Silicon" />
  <img src="https://img.shields.io/badge/Offline-Air--Gap%20Locked-1f6f4a?style=flat-square" alt="100% Offline" />
  <img src="https://img.shields.io/badge/Installer-691%20KB%20DMG-E05A2B?style=flat-square" alt="691 KB DMG" />
  <img src="https://img.shields.io/badge/Telemetry-Zero-24292f?style=flat-square" alt="Zero Telemetry" />
  <img src="https://img.shields.io/badge/License-MIT-444?style=flat-square" alt="MIT License" />
</p>

### [**Download AI Media Studio v1.6.0 for Apple Silicon (.dmg · 691 KB)**](https://github.com/dgooding/ai-media-studio-2/releases/download/v1.6.0/AI-Media-Studio-1.6.0-arm64.dmg)

<sub>
  <a href="https://github.com/dgooding/ai-media-studio-2/releases/tag/v1.6.0">Release Notes</a> ·
  No Homebrew required · Zero bundled weights · Downloads models only when you approve · Built-in updater
</sub>

</div>

<br />

![AI Media Studio Hero Showcase](docs/screenshots/00-hero-showcase.png)

---

## Two Modes, One Native App

Start in **Easy Mode** — large, calm cards anyone can use in seconds — or switch to **Studio Mode** whenever you want full pro control over all 8 creative tabs. Return to **Easy Mode** in one click from the topbar, bottom bar, System menu, macOS **View** menu, or **`⌘⇧E`** anytime.

| Simple Mode · Dark | Simple Mode · Daylight |
| :---: | :---: |
| ![Simple Mode Home Dark](docs/screenshots/01-simple-home-dark.png) | ![Simple Mode Home Light](docs/screenshots/02-simple-home-light.png) |
| Zero clutter. Four plain-English tasks: **Fix a Photo**, **Make a 3D Photo**, **Bring a Photo to Life**, and **Make a Picture**. | Clean high-contrast light mode for bright rooms, with generous hit targets, clear labels, and instant **My Creations** access. |

---

## Created 100% Locally on Apple Silicon

Every image, 3D scene, and restored photo below represents original demo showcase art — zero watermarks, zero cloud uploads, and zero per-image fees.

![Original Showcase Outputs](docs/screenshots/08-showcase-outputs.png)

---

## Feature Tour

### 1. Make a Picture — Zero Guesswork
Pick a starter idea or describe what you imagine, choose a look (`Real Photo`, `Warm Painting`, `Clean Portrait`), and click **Make My Picture**. Every finished image can immediately be saved, turned into a **3D Photo**, or **Brought to Life** as video.

![Simple Mode Make a Picture](docs/screenshots/03-simple-make-picture.png)

---

### 2. Instant Offline 3D Photos (Apple SHARP 3DGS)
Turn any single still photo into an interactive **3D Gaussian Splat** on Apple Silicon MPS — complete with a built-in **60–120 FPS WebGL2 viewer**, gentle parallax motion, slow orbit, camera reset, `.PLY` download, and one-click **MP4 video export**.

![Simple Mode Interactive 3D Photo](docs/screenshots/04-simple-3d-photo.png)

---

### 3. Full 8-Tab Studio Workbench
One click on **Studio Mode** unlocks the entire pro workspace while keeping your privacy lock intact:
- **Easy** — Quick-start single-rail creation
- **Image** — `FLUX.2 Klein 9B`, `Z-Image Turbo`, `FLUX.1-dev`, LoRA stacks, I2I editing, Draft → HQ promotion, **True Camera Finish** (Anti-AI 35mm film post-pass)
- **Video** — `LTX-2.3` / `LTX-2.5` with **synchronized 48kHz stereo audio**, `Wan 2.2`, I2V & end-frame control
- **Scene** — Multi-keyframe consistent character/dynamic video builder + 1-click **Quick Character Angles**
- **3D** — Full Apple SHARP 3DGS controls (FOV, motion, detail, camera export into Video/Scene), **360° Room** from a walkthrough video/photo set and **Panorama Room** from a single 360° equirectangular photo (Apple Metal Brush)
- **Enhance** — Multi-engine 4× photo restoration lab
- **Models** — Hardware-aware cache manager & on-demand Hugging Face scanner
- **Gallery** — Fast thumbnail browser with instant delete, prompt specs, and promotions

![Studio Mode Image Workbench](docs/screenshots/05-studio-image-dark.png)

---

### 4. Photo Restore & Enhance Lab (1× / 2× / 4×)
Restore faded, blurry, or damaged photos locally with **4 engines** (`Ultra`, `Neural Re-Detail`, `SeedVR2 3B`, `Optical Pro`), **CIE-LAB color/identity lock**, optional local VLM diagnosis, and a pixel-aligned **Before / After draggable split slider**.

![Photo Enhance Lab 4x Split Slider](docs/screenshots/06-studio-enhance-split.png)

---

### 5. Hardware-Aware Model Registry & Strict Offline Lock
See exactly what fits in your Mac's unified memory (`64GB FIT`, `CACHED`, `REMOTE`) before downloading a single byte. Every network action stays blocked until you explicitly confirm a one-time online unlock.

![Offline Model Registry](docs/screenshots/07-studio-models-offline.png)

---

## Built-In Privacy & Air-Gap Security

| Protection | How It Works |
| :--- | :--- |
| **Strict Offline Default** | Backend returns HTTP `403` on any remote download/update endpoint unless `allow_online_once: true` is sent via the explicit confirmation modal. |
| **Native Localhost Lock** | Swift `WKWebView` app shell locks navigation to `127.0.0.1:7860` with zero external CDNs, fonts, or analytics. |
| **Strict CSP & CSRF** | Enforces `script-src 'self'`, `X-Frame-Options: DENY`, `nosniff`, and CSRF verification on mutating routes. |
| **0 GB Idle RAM** | Every render runs inside an isolated child subprocess and exits completely when finished — leaving zero diffusion weights stuck in memory. |
| **Private Config & Zero Telemetry** | `config.json` is stored with mode `600`; `HF_HUB_OFFLINE=1` & `TRANSFORMERS_OFFLINE=1` are enforced on all local runs. |
| **Loopback Local LLM** | Optional oMLX VLM (`127.0.0.1:8000`) automatically offloads unified memory for heavy renders and restores afterward. |

---

## Install & Quick Start

### Option 1 — Download the Native macOS App (Recommended)
1. Download [**`AI-Media-Studio-1.6.0-arm64.dmg`** (691 KB)](https://github.com/dgooding/ai-media-studio-2/releases/download/v1.6.0/AI-Media-Studio-1.6.0-arm64.dmg).
2. Open the DMG and drag **AI Media Studio** into **Applications**.
3. Launch the app — no terminal or Homebrew required. First time you pick a task, the app asks once before downloading the local open-weight model you choose.

> The DMG is ad-hoc signed (no Apple Developer account / notarization, by design), so on first launch macOS Gatekeeper may warn: right-click **AI Media Studio** → **Open** once to launch. Requires macOS 14 or later on Apple Silicon.

### Option 2 — Run or Build from Source
Requirements: Apple Silicon Mac (`arm64`, macOS 14+, 32 GB+ or 64 GB unified memory recommended), `git`, and [`uv`](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/dgooding/ai-media-studio-2.git
cd ai-media-studio-2
./setup.sh
./start_studio.sh
```

To build your own `.app` and `.dmg`:
```bash
/bin/bash macos_app/build_dmg.sh
```

---

<details>
<summary><b>Technical Details — Architecture & Isolated Environments</b></summary>

To prevent dependency conflicts and guarantee zero idle RAM, AI Media Studio isolates each engine in its own virtual environment:
- `.venv` — Python 3.12 (`fastapi`, `uvicorn`, `huggingface-hub`, `hf-xet`, `imageio-ffmpeg` -> bundled FFmpeg 9.0, `pillow`, `psutil`, `httpx`)
- `.venv-mlxgen` — `mlx-gen 0.41.1`, `mlx 0.32.5` (FLUX.2 Klein, Z-Image Turbo, FLUX.1-dev, Wan 2.2, SeedVR2)
- `engines/ltx-2-mlx/.venv` — `ltx-2-mlx 0.19.1` (LTX-2.3 / LTX-2.5 with 48kHz synchronized audio)
- `engines/ml-sharp/.venv` — `sharp==0.1`, `torch==2.16.0` (Apple SHARP 3DGS on MPS via `studio_core/sharp_predict.py`)

</details>

<details>
<summary><b>Built-In Default Model Stack (Downloaded On Demand)</b></summary>

| Task | Model |
| :--- | :--- |
| **Image (Default)** | `AbstractFramework/z-image-turbo-8bit` (Apache-2.0) |
| **Video + 48kHz Audio** | `MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4` |
| **3D Photo (Single Image → 3DGS)** | `apple/Sharp` (~2.6 GB, Apple ML Research license — non-commercial) |
| **Optional Local VLM Helper** | `vanch007/Huihui-Qwen3.5-9B-abliterated-mlx-4bit` (via loopback oMLX) |

</details>

<details>
<summary><b>MCP Server for Antigravity (`stdio`)</b></summary>

Register `mcp_server.py` using the studio's `.venv` Python:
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
Exposed tools: `enhance_prompt_local`, `suggest_i2v_motion_local`, `inspect_output_local`, `list_models`, `discover_new_models`, `generate_image`, `generate_video`, `image_to_video`, `promote_to_hq`, and `launch_studio_ui`.

</details>

<details>
<summary><b>Runtime Notes & Verification</b></summary>

- Local UI/API binds to `127.0.0.1:7860`; optional oMLX VLM binds to `127.0.0.1:8000`.
- FIFO job queue safely serializes heavy Apple Silicon renders; standard uploads are capped at 25 MB (video and 3D splat imports up to 500 MB).
- Built-in updater lives at `macos_app/update_app.sh` and requires explicit user confirmation.
- Manual end-to-end script (not part of CI — downloads models and renders, needs time/GPU/network): `.venv/bin/python test_workflow.py`. The automated suite is `.venv/bin/python -W default -m unittest discover -s tests`.
- Contributor/model handoff notes: [HANDOFF.md](HANDOFF.md).

</details>

---

## License

[MIT](LICENSE)
