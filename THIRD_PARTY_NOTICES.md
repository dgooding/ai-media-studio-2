# Third-Party Notices

AI Media Studio integrates open-source Python packages, JavaScript standards, and optional local Apple Silicon inference engines downloaded at setup or runtime.

## Bundled / Core Dependencies
- **FastAPI** — MIT License
- **Uvicorn** — BSD-3-Clause License
- **Pillow** — HPND (PIL) License
- **httpx** — BSD-3-Clause License
- **psutil** — BSD-3-Clause License
- **huggingface_hub / hf-xet** — Apache-2.0 License
- **imageio-ffmpeg** — BSD-2-Clause License (provides static FFmpeg binary; FFmpeg is LGPL/GPL depending on build configuration)
- **Model Context Protocol (`mcp`)** — MIT License

## Optional Local MLX / 3D Engines (installed on demand)
- **mlx-gen** (`lpalbou/mlx-gen`) — Check upstream repository license
- **ltx-2-mlx** (`dgrauet/ltx-2-mlx`) — Check upstream repository license
- **ml-sharp** (`apple/ml-sharp`) — Apple Sample Code / Research License (check upstream `LICENSE` before commercial redistribution of weights or outputs)
- **Brush** (`ArthurBrussee/brush`) — Apache License 2.0. Prebuilt Apple Silicon (Metal) binary pinned to release v0.3.0 in `setup.sh`; downloaded on demand, not bundled.
- **pycolmap** (`colmap/pycolmap`) — Installed on demand by `setup.sh` (room360 SfM runtime). License per the upstream repository; not verified locally at build time.
- **SPZ codec** — Niantic SPZ Gaussian-splat format. Pure-Python encoder/decoder implemented in `studio_core/splat_post.py` (no external SPZ dependency); format specification per Niantic's upstream SPZ repository.

## Model Weights
No AI model weights are bundled in the AI Media Studio application or DMG. Individual model weights downloaded from Hugging Face Hub carry their own upstream licenses (e.g., Apache-2.0, LTX Community, FLUX Non-Commercial, Apple Research). Enable **Commercial-Only Mode** in System Controls to restrict generation to models marked `commercial_ok`.
