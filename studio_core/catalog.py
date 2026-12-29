"""Model & LoRA registry (`models.json`), hardware-fit advisor, offline auto-discovery, and on-demand HF scanner."""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

from .config import (
    HF_HUB_CACHE,
    MODELS_DIR,
    MODELS_JSON_PATH,
    atomic_write_json,
    check_hf_token,
    detect_system_memory_gb,
)

WEIGHT_EXTENSIONS = {".safetensors", ".bin", ".gguf", ".pt", ".pth", ".npz", ".mlx"}
VALID_MODEL_MARKERS = WEIGHT_EXTENSIONS | {"config.json", "model_index.json"}

DEFAULT_CATALOG: list[dict[str, Any]] = [
    # --- Video + Synchronized Audio (ltx-2-mlx) ---
    {
        "id": "dgrauet/ltx-2.3-mlx-q8",
        "repo_id": "dgrauet/ltx-2.3-mlx-q8",
        "name": "LTX-2.3 MLX (int8 · Audio+Video Sync)",
        "engine": "ltx-2-mlx",
        "category": "video_audio",
        "role": "checkpoint",
        "family": "ltx-2.3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": True,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 15,
        "filename": None,
        "description": "Default 64GB LTX-2.3 int8 pack with synchronized 48kHz stereo audio, distilled draft & --two-stages-hq.",
        "default_steps_draft": 8,
        "default_steps_hq": 15,
    },
    {
        "id": "dgrauet/ltx-2.3-mlx-q4",
        "repo_id": "dgrauet/ltx-2.3-mlx-q4",
        "name": "LTX-2.3 MLX (int4 · Low-RAM Fallback)",
        "engine": "ltx-2-mlx",
        "category": "video_audio",
        "role": "checkpoint",
        "family": "ltx-2.3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": True,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 10,
        "filename": None,
        "description": "Compact LTX-2.3 int4 pack (~10GB peak) for tight memory coexistence with the local LLM.",
        "default_steps_draft": 8,
        "default_steps_hq": 15,
    },
    {
        "id": "mlx-community/ltx-2.5-mlx-q8",
        "repo_id": "mlx-community/ltx-2.5-mlx-q8",
        "name": "LTX-2.5 MLX Community (int8 · Ungated Auto-Duration + Audio)",
        "engine": "ltx-2-mlx",
        "category": "video_audio",
        "role": "checkpoint",
        "family": "ltx-2.5",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": True,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 16,
        "filename": None,
        "description": "Ungated LTX-2.5 int8 pack with DurationHead auto-duration, bundled Gemma-4 encoder, and 48kHz audio sync.",
        "default_steps_draft": 8,
        "default_steps_hq": 15,
    },
    {
        "id": "Mrbizarro/ltx-2.5-mlx-q4",
        "repo_id": "Mrbizarro/ltx-2.5-mlx-q4",
        "name": "LTX-2.5 MLX (int4 · Ungated Low-RAM Auto-Duration)",
        "engine": "ltx-2-mlx",
        "category": "video_audio",
        "role": "checkpoint",
        "family": "ltx-2.5",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": True,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 11,
        "filename": None,
        "description": "Ungated compact LTX-2.5 int4 pack with auto-duration and synchronized 48kHz audio.",
        "default_steps_draft": 8,
        "default_steps_hq": 15,
    },
    {
        "id": "dgrauet/ltx-2.5-mlx-q8",
        "repo_id": "dgrauet/ltx-2.5-mlx-q8",
        "name": "LTX-2.5 MLX Official (int8 · Auto-Duration + Sync Audio)",
        "engine": "ltx-2-mlx",
        "category": "video_audio",
        "role": "checkpoint",
        "family": "ltx-2.5",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": True,
        "gated": True,
        "unfiltered": False,
        "est_ram_gb": 16,
        "filename": None,
        "description": "Official LTX-2.5 int8 pack with DurationHead auto-duration and 48kHz audio sync (gated HF license).",
        "default_steps_draft": 8,
        "default_steps_hq": 15,
    },
    {
        "id": "dgrauet/ltx-2.5-mlx-q4",
        "repo_id": "dgrauet/ltx-2.5-mlx-q4",
        "name": "LTX-2.5 MLX Official (int4 · Auto-Duration Low-RAM)",
        "engine": "ltx-2-mlx",
        "category": "video_audio",
        "role": "checkpoint",
        "family": "ltx-2.5",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": True,
        "gated": True,
        "unfiltered": False,
        "est_ram_gb": 11,
        "filename": None,
        "description": "Official compact LTX-2.5 int4 pack with auto-duration and synchronized audio (gated HF license).",
        "default_steps_draft": 8,
        "default_steps_hq": 15,
    },
    {
        "id": "dgrauet/ltx-2.3-mlx",
        "repo_id": "dgrauet/ltx-2.3-mlx",
        "name": "LTX-2.3 MLX (bf16 · Full Precision Audio+Video)",
        "engine": "ltx-2-mlx",
        "category": "video_audio",
        "role": "checkpoint",
        "family": "ltx-2.3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": True,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 34,
        "filename": None,
        "description": "Full bf16 LTX-2.3 Audio+Video pack (~34GB w/ --low-ram; coexists with the small local LLM on 64GB Macs).",
        "default_steps_draft": 8,
        "default_steps_hq": 15,
    },
    # --- Unfiltered Audio+Video Checkpoints (ltx-2-mlx) ---
    {
        "id": "MLXBits/ltx-2.3-10eros-v1.5-dmd-hybrid-mlx-q8",
        "repo_id": "MLXBits/ltx-2.3-10eros-v1.5-dmd-hybrid-mlx-q8",
        "name": "LTX-2.3 10eros v1.5 DMD Hybrid (int8 · Unfiltered Audio+Video)",
        "engine": "ltx-2-mlx",
        "category": "unfiltered_video",
        "role": "checkpoint",
        "family": "ltx-2.3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": True,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 15,
        "filename": None,
        "description": "Unfiltered LTX-2.3 v1.5 DMD hybrid int8 pack with synchronized 48kHz audio & --low-ram streaming.",
        "distilled_only": True,
        "default_steps_draft": 8,
        "default_steps_hq": 15,
    },
    {
        "id": "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4",
        "repo_id": "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4",
        "name": "LTX-2.3 10eros v1.3 DMD (int4 · Low-RAM Unfiltered Audio+Video)",
        "engine": "ltx-2-mlx",
        "category": "unfiltered_video",
        "role": "checkpoint",
        "family": "ltx-2.3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": True,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 10,
        "filename": None,
        "description": "Ultra-lean unfiltered LTX-2.3 v1.3 DMD int4 pack (~10GB peak) with 48kHz audio sync.",
        "distilled_only": True,
        "default_steps_draft": 8,
        "default_steps_hq": 15,
    },
    {
        "id": "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q8",
        "repo_id": "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q8",
        "name": "LTX-2.3 10eros v1.3 DMD (int8 · Unfiltered Audio+Video)",
        "engine": "ltx-2-mlx",
        "category": "unfiltered_video",
        "role": "checkpoint",
        "family": "ltx-2.3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": True,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 15,
        "filename": None,
        "description": "Unfiltered LTX-2.3 v1.3 DMD int8 pack with full 48kHz audio synthesis.",
        "distilled_only": True,
        "default_steps_draft": 8,
        "default_steps_hq": 15,
    },
    # --- High-Motion Video (mlx-gen / Wan 2.2 / Bernini / MiniMax) ---
    {
        "id": "AbstractFramework/wan2.2-ti2v-5b-diffusers-8bit",
        "repo_id": "AbstractFramework/wan2.2-ti2v-5b-diffusers-8bit",
        "name": "Wan 2.2 TI2V 5B (8-bit · Fast Unified T2V/I2V)",
        "engine": "mlx-gen",
        "category": "video",
        "role": "checkpoint",
        "family": "wan2.2",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 12,
        "filename": None,
        "description": "Fast unified Wan 2.2 5B 8-bit model for silent high-motion T2V and I2V.",
        "default_steps_draft": 12,
        "default_steps_hq": 25,
    },
    {
        "id": "AbstractFramework/bernini-r-1.3B-diffusers-bf16",
        "repo_id": "AbstractFramework/bernini-r-1.3B-diffusers-bf16",
        "name": "Bernini-R 1.3B (bf16 · Ultra-Fast Reference Video)",
        "engine": "mlx-gen",
        "category": "video",
        "role": "checkpoint",
        "family": "bernini",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 6,
        "filename": None,
        "description": "Lightweight 1.3B MLX video & reference-guided editing model (~6GB peak).",
        "default_steps_draft": 10,
        "default_steps_hq": 20,
    },
    {
        "id": "AbstractFramework/wan2.2-ti2v-5b-diffusers-bf16",
        "repo_id": "AbstractFramework/wan2.2-ti2v-5b-diffusers-bf16",
        "name": "Wan 2.2 TI2V 5B (bf16 · High-Precision Unified T2V/I2V)",
        "engine": "mlx-gen",
        "category": "video",
        "role": "checkpoint",
        "family": "wan2.2",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 20,
        "filename": None,
        "description": "Full bf16 Wan 2.2 5B unified T2V & I2V checkpoint.",
        "default_steps_draft": 12,
        "default_steps_hq": 25,
    },
    {
        "id": "AbstractFramework/wan2.2-i2v-a14b-diffusers-8bit",
        "repo_id": "AbstractFramework/wan2.2-i2v-a14b-diffusers-8bit",
        "name": "Wan 2.2 I2V A14B (8-bit · High-Detail I2V)",
        "engine": "mlx-gen",
        "category": "video",
        "role": "checkpoint",
        "family": "wan2.2",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": False,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 26,
        "filename": None,
        "description": "Wan 2.2 A14B 8-bit specialized high-detail Image-to-Video model.",
        "default_lora": "lopi999/Wan2.2-I2V_General-NSFW-LoRA",
        "default_lora_scale": 0.8,
        "default_steps_draft": 10,
        "default_steps_hq": 25,
    },
    {
        "id": "AbstractFramework/wan2.2-t2v-a14b-diffusers-8bit",
        "repo_id": "AbstractFramework/wan2.2-t2v-a14b-diffusers-8bit",
        "name": "Wan 2.2 T2V A14B (8-bit · High-Detail T2V)",
        "engine": "mlx-gen",
        "category": "video",
        "role": "checkpoint",
        "family": "wan2.2",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 26,
        "filename": None,
        "description": "Wan 2.2 A14B 8-bit specialized high-detail Text-to-Video model.",
        "default_steps_draft": 10,
        "default_steps_hq": 25,
    },
    {
        "id": "AbstractFramework/minimax-h3-4bit",
        "repo_id": "AbstractFramework/minimax-h3-4bit",
        "name": "MiniMax H3 (4-bit · Cinematic Video)",
        "engine": "mlx-gen",
        "category": "video",
        "role": "checkpoint",
        "family": "minimax-h3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 22,
        "filename": None,
        "description": "MiniMax H3 4-bit quantized video generation checkpoint.",
        "default_steps_draft": 10,
        "default_steps_hq": 24,
    },
    {
        "id": "AbstractFramework/minimax-h3-8bit",
        "repo_id": "AbstractFramework/minimax-h3-8bit",
        "name": "MiniMax H3 (8-bit · Heavy Video)",
        "engine": "mlx-gen",
        "category": "video",
        "role": "checkpoint",
        "family": "minimax-h3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 38,
        "filename": None,
        "description": "MiniMax H3 8-bit checkpoint (~38GB peak; coexists with the small local LLM on 64GB Macs).",
        "default_steps_draft": 10,
        "default_steps_hq": 24,
    },
    # --- Image Models (mlx-gen) ---
    {
        "id": "AbstractFramework/z-image-turbo-8bit",
        "repo_id": "AbstractFramework/z-image-turbo-8bit",
        "name": "Z-Image Turbo (8-bit · Fast Photorealism)",
        "engine": "mlx-gen",
        "category": "image",
        "role": "checkpoint",
        "family": "z-image",
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 11,
        "filename": None,
        "description": "6B S3-DiT 8-bit fast photorealism and bilingual typography (ungated).",
        "default_steps_draft": 4,
        "default_steps_hq": 9,
    },
    {
        "id": "AbstractFramework/z-image-turbo-4bit",
        "repo_id": "AbstractFramework/z-image-turbo-4bit",
        "name": "Z-Image Turbo (4-bit · Ultra-Light Fast)",
        "engine": "mlx-gen",
        "category": "image",
        "role": "checkpoint",
        "family": "z-image",
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 6,
        "filename": None,
        "description": "6B S3-DiT 4-bit ultra-lightweight photorealism (~6GB peak).",
        "default_steps_draft": 4,
        "default_steps_hq": 9,
    },
    {
        "id": "AbstractFramework/flux.2-klein-9b-8bit",
        "repo_id": "AbstractFramework/flux.2-klein-9b-8bit",
        "name": "FLUX.2 Klein 9B (8-bit · Detail & Editing)",
        "engine": "mlx-gen",
        "category": "image",
        "role": "checkpoint",
        "family": "flux2",
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": True,
        "unfiltered": False,
        "est_ram_gb": 12,
        "filename": None,
        "description": "High-detail photorealism, editing, and multi-reference composition (gated HF license).",
        "default_steps_draft": 4,
        "default_steps_hq": 12,
    },
    {
        "id": "AbstractFramework/flux-3-image-klein-8bit",
        "repo_id": "AbstractFramework/flux-3-image-klein-8bit",
        "name": "FLUX.3 Image Klein (8-bit · Latest Klein)",
        "engine": "mlx-gen",
        "category": "image",
        "role": "checkpoint",
        "family": "flux3",
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": True,
        "unfiltered": False,
        "est_ram_gb": 10,
        "filename": None,
        "description": "Latest FLUX.3 Klein 8-bit for T2I and multi-reference instruction editing (gated HF license).",
        "default_steps_draft": 4,
        "default_steps_hq": 12,
    },
    {
        "id": "AbstractFramework/flux-3-image-klein-4bit",
        "repo_id": "AbstractFramework/flux-3-image-klein-4bit",
        "name": "FLUX.3 Image Klein (4-bit · Fast Compact Klein)",
        "engine": "mlx-gen",
        "category": "image",
        "role": "checkpoint",
        "family": "flux3",
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": True,
        "unfiltered": False,
        "est_ram_gb": 6,
        "filename": None,
        "description": "Compact 4-bit FLUX.3 Klein for fast 4-step T2I and multi-reference editing (~6GB peak, gated HF license).",
        "default_steps_draft": 4,
        "default_steps_hq": 12,
    },
    {
        "id": "AbstractFramework/qwen-image-8bit",
        "repo_id": "AbstractFramework/qwen-image-8bit",
        "name": "Qwen Image (8-bit · Multilingual & Editing)",
        "engine": "mlx-gen",
        "category": "image",
        "role": "checkpoint",
        "family": "qwen",
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 18,
        "filename": None,
        "description": "Multilingual text rendering and in-context image editing (ungated).",
        "default_steps_draft": 8,
        "default_steps_hq": 20,
    },
    {
        "id": "AbstractFramework/qwen-image-4bit",
        "repo_id": "AbstractFramework/qwen-image-4bit",
        "name": "Qwen Image (4-bit · Compact Multilingual)",
        "engine": "mlx-gen",
        "category": "image",
        "role": "checkpoint",
        "family": "qwen",
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 10,
        "filename": None,
        "description": "Compact 4-bit Qwen Image for text rendering and editing (~10GB peak).",
        "default_steps_draft": 8,
        "default_steps_hq": 20,
    },
    # --- Upscaler (mlx-gen / SeedVR2) ---
    {
        "id": "AbstractFramework/seedvr2-3b-8bit",
        "repo_id": "AbstractFramework/seedvr2-3b-8bit",
        "name": "SeedVR2 3B (8-bit · Image & Video Upscaler)",
        "engine": "mlx-gen",
        "category": "upscaler",
        "role": "upscaler",
        "family": "seedvr2",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 9,
        "filename": None,
        "description": "Diffusion-based restoration and 2x upscaling for Promote to HQ.",
        "default_steps_draft": 1,
        "default_steps_hq": 1,
    },
    {
        "id": "H-oliday/SwiftVR",
        "repo_id": "H-oliday/SwiftVR",
        "name": "SwiftVR 5B (One-Step Causal Video Restorer)",
        "engine": "mlx-gen",
        "category": "upscaler",
        "role": "upscaler",
        "family": "swiftvr",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 12,
        "filename": None,
        "description": "One-step causal streaming generative video restoration model (mlxgen upscale --model swiftvr, ungated).",
        "default_steps_draft": 1,
        "default_steps_hq": 1,
    },
    # --- Single-Photo 3D Gaussian Splatting (ml-sharp) ---
    {
        "id": "apple/Sharp",
        "repo_id": "apple/Sharp",
        "name": "Apple SHARP 3D (Single Photo → 3D Gaussian Splat)",
        "engine": "ml-sharp",
        "category": "world_3d",
        "role": "checkpoint",
        "family": "ml-sharp",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "supports_3d": True,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 6,
        "filename": "sharp_2572gikvuh.pt",
        "description": "Apple Research feedforward single-photo to metric 3D Gaussian Splatting (.ply) on Apple Silicon MPS.",
        "default_steps_draft": 1,
        "default_steps_hq": 1,
    },
    # --- Curated Unfiltered / Abliterated Image Checkpoints ---
    {
        "id": "mlx-community/Z-Image-Turbo-bf16",
        "repo_id": "mlx-community/Z-Image-Turbo-bf16",
        "name": "Z-Image Turbo bf16 (Unfiltered Base Weights)",
        "engine": "mlx-gen",
        "category": "unfiltered",
        "role": "checkpoint",
        "family": "z-image",
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 16,
        "filename": None,
        "description": "Unfiltered Apache-2.0 Z-Image Turbo full bf16 MLX checkpoint.",
        "default_steps_draft": 4,
        "default_steps_hq": 9,
    },
    {
        "id": "aoxo/flux.1dev-abliterated",
        "repo_id": "aoxo/flux.1dev-abliterated",
        "name": "FLUX.1-dev Abliterated (Unfiltered Checkpoint)",
        "engine": "mlx-gen",
        "category": "unfiltered",
        "role": "checkpoint",
        "family": "flux",
        "base_model": "dev",
        "quantize": 8,
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 16,
        "filename": None,
        "description": "Unfiltered FLUX.1-dev abliterated fine-tune (mflux-generate --base-model dev --quantize 8).",
        "default_steps_draft": 8,
        "default_steps_hq": 20,
        "default_guidance": 2.2,
    },
    {
        "id": "aoxo/flux.1dev-abliteratedv2",
        "repo_id": "aoxo/flux.1dev-abliteratedv2",
        "name": "FLUX.1-dev Abliterated v2 (Unfiltered Checkpoint)",
        "engine": "mlx-gen",
        "category": "unfiltered",
        "role": "checkpoint",
        "family": "flux",
        "base_model": "dev",
        "quantize": 8,
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 16,
        "filename": None,
        "description": "Improved v2 abliterated FLUX.1-dev fine-tune for uncensored T2I & I2I (mflux-generate 8-bit).",
        "default_steps_draft": 8,
        "default_steps_hq": 20,
        "default_guidance": 2.2,
    },
    {
        "id": "SicariusSicariiStuff/flux.1dev-abliteratedv2",
        "repo_id": "SicariusSicariiStuff/flux.1dev-abliteratedv2",
        "name": "FLUX.1-dev Abliterated v2 (Sicarius Edition)",
        "engine": "mlx-gen",
        "category": "unfiltered",
        "role": "checkpoint",
        "family": "flux",
        "base_model": "dev",
        "quantize": 8,
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 16,
        "filename": None,
        "description": "Sicarius mirror of abliterated FLUX.1-dev v2 (ungated, mflux-generate 8-bit).",
        "default_steps_draft": 8,
        "default_steps_hq": 20,
        "default_guidance": 2.2,
    },
    {
        "id": "darknight9121/FLUX.2-klein-base-9B-bucket-uncensored",
        "repo_id": "darknight9121/FLUX.2-klein-base-9B-bucket-uncensored",
        "name": "FLUX.2 Klein 9B Base Uncensored (Bucket Fine-Tune)",
        "engine": "mlx-gen",
        "category": "unfiltered",
        "role": "checkpoint",
        "family": "flux2",
        "base_model": "flux2-klein-base-9b",
        "quantize": 8,
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 16,
        "filename": None,
        "description": "Default uncensored FLUX.2 Klein 9B base checkpoint (44k+ HF pulls, mlxgen flux2 8-bit).",
        "default_steps_draft": 8,
        "default_steps_hq": 20,
    },
    {
        "id": "shuttleai/shuttle-3.1-aesthetic",
        "repo_id": "shuttleai/shuttle-3.1-aesthetic",
        "name": "Shuttle 3.1 Aesthetic (4-Step Unfiltered FLUX.1)",
        "engine": "mlx-gen",
        "category": "unfiltered",
        "role": "checkpoint",
        "family": "flux",
        "base_model": "schnell",
        "quantize": 8,
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 15,
        "filename": None,
        "description": "Apache-2.0 4-step unfiltered FLUX.1 schnell fine-tune focused on aesthetic anatomy & art.",
        "default_steps_draft": 4,
        "default_steps_hq": 6,
    },
    {
        "id": "shuttleai/shuttle-jaguar",
        "repo_id": "shuttleai/shuttle-jaguar",
        "name": "Shuttle Jaguar (4-Step Unfiltered Photoreal FLUX.1)",
        "engine": "mlx-gen",
        "category": "unfiltered",
        "role": "checkpoint",
        "family": "flux",
        "base_model": "schnell",
        "quantize": 8,
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 15,
        "filename": None,
        "description": "Apache-2.0 4-step unfiltered photorealistic FLUX.1 schnell variant (mflux-generate 8-bit).",
        "default_steps_draft": 4,
        "default_steps_hq": 6,
    },
    # --- Auxiliary Abliterated Text Encoders / Helpers (managed separately) ---
    {
        "id": "PinoCookie/Flux.2-klein-4B-abliterated-text-encoder",
        "repo_id": "PinoCookie/Flux.2-klein-4B-abliterated-text-encoder",
        "name": "FLUX.2 Klein 4B Abliterated Text Encoder",
        "engine": "hf",
        "category": "text_encoder",
        "role": "text_encoder",
        "family": "flux2",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 5,
        "filename": None,
        "description": "Auxiliary abliterated FLUX.2 Klein text encoder component (not a standalone checkpoint).",
        "default_steps_draft": 0,
        "default_steps_hq": 0,
    },
    {
        "id": "NSFW-API/NSFW-Wan-UMT5-XXL",
        "repo_id": "NSFW-API/NSFW-Wan-UMT5-XXL",
        "name": "Wan 2.2 Unfiltered UMT5-XXL Text Encoder",
        "engine": "hf",
        "category": "text_encoder",
        "role": "text_encoder",
        "family": "wan2.2",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 7,
        "filename": None,
        "description": "Auxiliary unfiltered Wan 2.2 UMT5-XXL text encoder weights.",
        "default_steps_draft": 0,
        "default_steps_hq": 0,
    },
    {
        "id": "huihui-ai/Qwen2.5-VL-7B-Instruct-abliterated",
        "repo_id": "huihui-ai/Qwen2.5-VL-7B-Instruct-abliterated",
        "name": "Qwen2.5-VL 7B Instruct Abliterated (Helper VLM)",
        "engine": "hf",
        "category": "text_encoder",
        "role": "text_encoder",
        "family": "qwen",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 8,
        "filename": None,
        "description": "Auxiliary abliterated Qwen2.5-VL multimodal helper/encoder.",
        "default_steps_draft": 0,
        "default_steps_hq": 0,
    },
    # --- Curated Video & Image LoRAs ---
    {
        "id": "fal/LTX-2.3-3DREAL-LoRA",
        "repo_id": "fal/LTX-2.3-3DREAL-LoRA",
        "name": "LTX-2.3 3DREAL Depth & Realism LoRA",
        "engine": "ltx-2-mlx",
        "category": "lora",
        "role": "lora",
        "family": "ltx-2.3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 1,
        "filename": None,
        "description": "Adds crisp 3D depth and physical lighting realism to LTX-2.3 renders.",
        "default_steps_draft": 0,
        "default_steps_hq": 0,
    },
    {
        "id": "WarmBloodAban/Singularity-LTX-2.3_OmniCine_V1",
        "repo_id": "WarmBloodAban/Singularity-LTX-2.3_OmniCine_V1",
        "name": "LTX-2.3 OmniCine V1 Motion LoRA",
        "engine": "ltx-2-mlx",
        "category": "lora",
        "role": "lora",
        "family": "ltx-2.3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 1,
        "filename": None,
        "description": "Cinematic camera motion and filmic pacing LoRA for LTX-2.3.",
        "default_steps_draft": 0,
        "default_steps_hq": 0,
    },
    {
        "id": "lynaNSFW/LTX2.3_NSFW_motion",
        "repo_id": "lynaNSFW/LTX2.3_NSFW_motion",
        "name": "LTX-2.3 Unfiltered Motion LoRA",
        "engine": "ltx-2-mlx",
        "category": "lora",
        "role": "lora",
        "family": "ltx-2.3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 1,
        "filename": None,
        "description": "Unfiltered anatomical motion & continuity LoRA for LTX-2.3.",
        "default_steps_draft": 0,
        "default_steps_hq": 0,
    },
    {
        "id": "Muapi/ltx-2.3-ltx2-better-nsfw-motion",
        "repo_id": "Muapi/ltx-2.3-ltx2-better-nsfw-motion",
        "name": "LTX-2.3 Better Unfiltered Motion LoRA",
        "engine": "ltx-2-mlx",
        "category": "lora",
        "role": "lora",
        "family": "ltx-2.3",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 1,
        "filename": None,
        "description": "Improved unfiltered motion dynamics LoRA for LTX-2.3 T2V/I2V.",
        "default_steps_draft": 0,
        "default_steps_hq": 0,
    },
    {
        "id": "rzgar/Wan2.2_I2V_LightX2V_Slow-Mo_Fix",
        "repo_id": "rzgar/Wan2.2_I2V_LightX2V_Slow-Mo_Fix",
        "name": "Wan 2.2 I2V LightX2V Smooth Motion LoRA",
        "engine": "mlx-gen",
        "category": "lora",
        "role": "lora",
        "family": "wan2.2",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": False,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 1,
        "filename": None,
        "description": "Improves temporal smoothness and fixes slow-motion artifacts in Wan 2.2 I2V.",
        "default_steps_draft": 0,
        "default_steps_hq": 0,
    },
    {
        "id": "lopi999/Wan2.2-I2V_General-NSFW-LoRA",
        "repo_id": "lopi999/Wan2.2-I2V_General-NSFW-LoRA",
        "name": "Wan 2.2 I2V General Unfiltered Motion LoRA",
        "engine": "mlx-gen",
        "category": "lora",
        "role": "lora",
        "family": "wan2.2",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": False,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 1,
        "filename": None,
        "description": "Unfiltered anatomy and general motion LoRA for Wan 2.2 I2V.",
        "default_steps_draft": 0,
        "default_steps_hq": 0,
    },
    {
        "id": "gfaione/wan2.2_enhanced_nsfw",
        "repo_id": "gfaione/wan2.2_enhanced_nsfw",
        "name": "Wan 2.2 Enhanced Unfiltered LoRA",
        "engine": "mlx-gen",
        "category": "lora",
        "role": "lora",
        "family": "wan2.2",
        "supports_t2i": False,
        "supports_i2i": False,
        "supports_t2v": True,
        "supports_i2v": True,
        "supports_audio": False,
        "gated": False,
        "unfiltered": True,
        "est_ram_gb": 1,
        "filename": None,
        "description": "Unfiltered Wan 2.2 motion & detail enhancer LoRA.",
        "default_steps_draft": 0,
        "default_steps_hq": 0,
    },
    {
        "id": "nphSi/Z-Image-Lora",
        "repo_id": "nphSi/Z-Image-Lora",
        "name": "Z-Image Detail & Style LoRA",
        "engine": "mlx-gen",
        "category": "lora",
        "role": "lora",
        "family": "z-image",
        "supports_t2i": True,
        "supports_i2i": True,
        "supports_t2v": False,
        "supports_i2v": False,
        "supports_audio": False,
        "gated": False,
        "unfiltered": False,
        "est_ram_gb": 1,
        "filename": None,
        "description": "Detail and aesthetic enhancement LoRA for Z-Image Turbo.",
        "default_steps_draft": 0,
        "default_steps_hq": 0,
    },
]

_LLM_SKIP_TOKENS = (
    "qwen4-",
    "qwen3-",
    "qwen2.5-7b",
    "qwen2.5-14b",
    "qwen2.5-32b",
    "qwen2.5-72b",
    "llama-",
    "mistral-",
    "deepseek-",
    "gemma-",
    "phi-",
    "smollm",
    "whisper",
)

_UNFILTERED_KEYWORDS = ("abliterated", "uncensored", "nsfw", "10eros", "heretic", "unfiltered")

# Serializes read-modify-write cycles over models.json so concurrent add/import
# calls cannot drop each other's entries.
_CATALOG_LOCK = threading.RLock()

# Serializes cache deletion so two concurrent deletes cannot race on the same tree.
_DELETE_CACHE_LOCK = threading.Lock()


def _safe_int(val: Any, default: int = 0) -> int:
    """Best-effort int coercion for untrusted API values (None, str, bool, float, junk)."""
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return int(val)
    if isinstance(val, str):
        try:
            return int(val.strip())
        except (TypeError, ValueError):
            return default
    return default


def load_catalog() -> list[dict[str, Any]]:
    """Load models.json, non-destructively merging new defaults while keeping custom entries.

    A missing file is seeded with defaults. A corrupt, unreadable, non-list, or
    symlinked models.json is never overwritten: the caller gets read-only defaults
    instead so user data and tokens survive until the file is repaired by hand.
    """
    with _CATALOG_LOCK:
        defaults_by_id = {d["id"]: d for d in DEFAULT_CATALOG}
        if MODELS_JSON_PATH.is_symlink():
            return [dict(item) for item in DEFAULT_CATALOG]
        if not MODELS_JSON_PATH.exists():
            try:
                save_catalog(DEFAULT_CATALOG)
            except OSError:
                pass
            return [dict(item) for item in DEFAULT_CATALOG]
        try:
            existing = json.loads(MODELS_JSON_PATH.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return [dict(item) for item in DEFAULT_CATALOG]
        if not isinstance(existing, list):
            return [dict(item) for item in DEFAULT_CATALOG]

        merged: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        changed = False

        for entry in existing:
            if not isinstance(entry, dict):
                continue
            eid = entry.get("id")
            if not eid:
                continue
            seen_ids.add(eid)
            if eid in defaults_by_id and not entry.get("custom"):
                # Backfill newly introduced metadata (est_ram_gb, unfiltered, description updates)
                updated = {**defaults_by_id[eid], **entry}
                for k in ("est_ram_gb", "unfiltered", "category", "role", "supports_audio", "base_model", "quantize", "description", "default_guidance", "distilled_only", "default_lora", "default_lora_scale"):
                    if k in defaults_by_id[eid] and (k not in entry or entry.get(k) != defaults_by_id[eid].get(k)):
                        updated[k] = defaults_by_id[eid][k]
                        changed = True
                merged.append(updated)
            else:
                if "est_ram_gb" not in entry:
                    entry["est_ram_gb"] = _estimate_ram_gb(
                        entry.get("repo_id", eid),
                        entry.get("role", "checkpoint"),
                        entry.get("family", "z-image"),
                    )
                    changed = True
                if "unfiltered" not in entry:
                    entry["unfiltered"] = any(kw in eid.lower() for kw in _UNFILTERED_KEYWORDS)
                    changed = True
                merged.append(entry)

        for d in DEFAULT_CATALOG:
            if d["id"] not in seen_ids:
                merged.append(dict(d))
                changed = True

        if changed:
            try:
                save_catalog(merged)
            except OSError:
                pass
        return merged


def _backup_corrupt_catalog() -> Path | None:
    """Copy corrupt/non-list models.json raw bytes to a unique 0600 sibling backup before overwrite."""
    if MODELS_JSON_PATH.is_symlink() or not MODELS_JSON_PATH.is_file():
        return None
    try:
        raw = MODELS_JSON_PATH.read_bytes()
    except OSError:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass
    else:
        if isinstance(data, list):
            return None
    ts = time.strftime("%Y%m%d-%H%M%S")
    for _ in range(16):
        backup = MODELS_JSON_PATH.with_name(f"{MODELS_JSON_PATH.name}.corrupt.{ts}.{uuid.uuid4().hex[:8]}.bak")
        try:
            fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        except OSError:
            return None
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(raw)
                fh.flush()
                os.fsync(fh.fileno())
        except OSError:
            backup.unlink(missing_ok=True)
            return None
        return backup
    return None


def save_catalog(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Persist models.json atomically with locking."""
    with _CATALOG_LOCK:
        _backup_corrupt_catalog()
        atomic_write_json(MODELS_JSON_PATH, items)
        return items


def _estimate_ram_gb(repo_id: str, role: str, family: str) -> int:
    if role == "lora":
        return 1
    if role == "text_encoder":
        return 6
    low = repo_id.lower()
    if "1.3b" in low or "bernini" in low or "4bit" in low or "-q4" in low:
        if "minimax" in low:
            return 22
        if "ltx" in low:
            return 10
        if "qwen" in low or "flux" in low:
            return 9
        return 6
    if "a14b" in low:
        return 26
    if "minimax" in low and "8bit" in low:
        return 38
    if "ltx" in low:
        if "bf16" in low or (not low.endswith("q8") and not low.endswith("q4") and "8bit" not in low):
            return 34
        return 15
    if "qwen" in low and "8bit" in low:
        return 18
    if "bf16" in low or "abliterated" in low:
        return 20 if "flux" in low else 16
    if "seedvr2" in low:
        return 9
    if family in ("z-image", "flux2", "flux3", "wan2.2"):
        return 12
    return 14


def compute_hardware_fit(
    entry: dict[str, Any],
    total_ram_gb: int | None = None,
    omlx_online: bool = True,
) -> dict[str, Any]:
    """Compute hardware-fit recommendation tags tailored to unified RAM + the small oMLX LLM."""
    ram_gb = total_ram_gb or detect_system_memory_gb()
    est = int(entry.get("est_ram_gb") or _estimate_ram_gb(entry.get("repo_id", ""), entry.get("role", "checkpoint"), entry.get("family", "")))
    role = entry.get("role", "checkpoint")
    gated = bool(entry.get("gated", False))

    if role == "lora":
        return {
            "est_ram_gb": est,
            "hw_fit": "recommended",
            "hw_badge": "Lightweight LoRA",
            "hw_note": f"~{est} GB adapter overhead · stacks smoothly on {ram_gb}GB Mac",
            "recommended": True,
        }
    if role == "text_encoder":
        return {
            "est_ram_gb": est,
            "hw_fit": "fits",
            "hw_badge": "Auxiliary Encoder",
            "hw_note": f"~{est} GB component (not a standalone generator)",
            "recommended": False,
        }

    # Budget left alongside the small uncensored oMLX LLM (~8GB) vs standalone (~10GB macOS)
    coexist_budget = max(8.0, ram_gb - 18.0) if omlx_online else max(12.0, ram_gb - 10.0)

    if est <= min(18.0, coexist_budget * 0.55) and not gated:
        return {
            "est_ram_gb": est,
            "hw_fit": "recommended",
            "hw_badge": f"★ Recommended · {ram_gb}GB",
            "hw_note": f"~{est} GB peak w/ --low-ram · runs smoothly alongside the local LLM",
            "recommended": True,
        }
    if est <= coexist_budget * 0.8:
        gate_txt = " · requires HF_TOKEN" if gated else ""
        return {
            "est_ram_gb": est,
            "hw_fit": "fits",
            "hw_badge": f"Fits · {ram_gb}GB (--low-ram)",
            "hw_note": f"~{est} GB peak · fits {ram_gb}GB w/ --low-ram{gate_txt}",
            "recommended": False,
        }
    return {
        "est_ram_gb": est,
        "hw_fit": "heavy",
        "hw_badge": "Heavy · Pause oMLX",
        "hw_note": f"~{est} GB peak · pause oMLX before running on {ram_gb}GB",
        "recommended": False,
    }


def _human_size(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "0 B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num_bytes < 1024 or unit == "TB":
            return f"{num_bytes:.1f} {unit}" if unit != "B" else f"{num_bytes} B"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} TB"


def _dir_size_and_validity(path: Path, is_lora: bool = False) -> tuple[bool, int, list[Path]]:
    """Inspect a local model/snapshot directory without any network calls."""
    if not path.exists() or not path.is_dir():
        return False, 0, []

    seen_inodes: set[tuple[int, int]] = set()
    total_bytes = 0
    has_weights = False
    has_marker = False
    safetensors_files: list[Path] = []

    for item in path.rglob("*"):
        if item.name.endswith(".incomplete") or ".lock" in item.name:
            continue
        if item.is_file() or item.is_symlink():
            try:
                resolved = item.resolve(strict=True)
            except OSError:
                continue
            if not resolved.is_file():
                continue
            try:
                st = resolved.stat()
            except OSError:
                continue
            key = (st.st_dev, st.st_ino)
            if key not in seen_inodes:
                seen_inodes.add(key)
                total_bytes += st.st_size
            suffix = item.suffix.lower()
            if suffix in WEIGHT_EXTENSIONS and st.st_size > 0:
                has_weights = True
                if suffix == ".safetensors":
                    safetensors_files.append(item)
            if item.name in VALID_MODEL_MARKERS or suffix in VALID_MODEL_MARKERS:
                has_marker = True

    if is_lora:
        valid = has_weights and total_bytes > 0
    else:
        valid = has_weights and has_marker and total_bytes > 0
    return valid, total_bytes, sorted(safetensors_files)


def _is_valid_repo_id(repo_id: str) -> bool:
    """Validate a Hugging Face 'owner/repo' id; reject path-traversal segments and bad chars."""
    if not isinstance(repo_id, str):
        return False
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo_id):
        return False
    return not any(seg in {".", ".."} for seg in repo_id.split("/"))


def _hf_cache_dir_for_repo(repo_id: str) -> Path:
    slug = repo_id.replace("/", "--")
    return HF_HUB_CACHE / f"models--{slug}"


def _inspect_repo_cache(repo_id: str, is_lora: bool = False, preferred_file: str | None = None) -> dict[str, Any]:
    """Check HF hub cache and ~/ai-media-studio/models offline for a repo."""
    if not _is_valid_repo_id(repo_id):
        return {
            "downloaded": False,
            "incomplete": False,
            "partial_size_bytes": 0,
            "partial_size_human": "0 B",
            "disk_size_bytes": 0,
            "disk_size_human": "0 B",
            "local_path": None,
            "lora_file_path": None,
        }

    hf_root = HF_HUB_CACHE.resolve()
    models_root = MODELS_DIR.resolve()
    candidates: list[Path] = []

    hf_repo_dir = _hf_cache_dir_for_repo(repo_id)
    hf_repo_resolved = hf_repo_dir.resolve()
    if not hf_repo_resolved.is_relative_to(hf_root) or hf_repo_resolved == hf_root:
        hf_repo_dir = hf_root / "__invalid__"
    blobs_dir = hf_repo_dir / "blobs"
    if blobs_dir.is_dir() and any(blobs_dir.glob("*.incomplete")):
        # Download in progress/aborted: never advertise a partial snapshot as ready.
        partial_bytes = 0
        seen_inodes: set[tuple[int, int]] = set()
        for item in hf_repo_dir.rglob("*"):
            if item.is_file() or item.is_symlink():
                try:
                    resolved = item.resolve(strict=True)
                    if not resolved.is_file():
                        continue
                    st = resolved.stat()
                    key = (st.st_dev, st.st_ino)
                    if key not in seen_inodes:
                        seen_inodes.add(key)
                        partial_bytes += st.st_size
                except OSError:
                    continue
        return {
            "downloaded": False,
            "incomplete": True,
            "partial_size_bytes": partial_bytes,
            "partial_size_human": _human_size(partial_bytes),
            "disk_size_bytes": 0,
            "disk_size_human": "0 B",
            "local_path": None,
            "lora_file_path": None,
        }
    snapshots_dir = hf_repo_dir / "snapshots"
    if snapshots_dir.is_dir():
        try:
            snap_entries = list(snapshots_dir.iterdir())
        except OSError:
            snap_entries = []
        snaps: list[Path] = []
        for p in snap_entries:
            try:
                if not p.is_dir():
                    continue
                mtime = p.stat().st_mtime
            except OSError:
                continue
            snaps.append((mtime, p))
        snaps.sort(key=lambda pair: pair[0], reverse=True)
        candidates.extend(p for _, p in snaps)

    repo_leaf = repo_id.split("/")[-1]
    for local_cand in (MODELS_DIR / repo_leaf, MODELS_DIR / repo_id.replace("/", "--")):
        resolved_cand = local_cand.resolve()
        if resolved_cand != models_root and resolved_cand.is_relative_to(models_root):
            candidates.append(local_cand)

    for cand in candidates:
        resolved_cand = cand.resolve()
        if resolved_cand == hf_root or resolved_cand == models_root:
            continue
        if not resolved_cand.is_relative_to(hf_root) and not resolved_cand.is_relative_to(models_root):
            continue
        valid, total_bytes, safetensors_files = _dir_size_and_validity(cand, is_lora=is_lora)
        if valid:
            chosen_lora_file = None
            if is_lora and safetensors_files:
                if preferred_file:
                    for sf in safetensors_files:
                        if sf.name == Path(preferred_file).name or str(sf).endswith(preferred_file):
                            chosen_lora_file = str(sf)
                            break
                if not chosen_lora_file:
                    chosen_lora_file = str(safetensors_files[0])
            return {
                "downloaded": True,
                "incomplete": False,
                "partial_size_bytes": 0,
                "partial_size_human": "0 B",
                "disk_size_bytes": total_bytes,
                "disk_size_human": _human_size(total_bytes),
                "local_path": str(cand),
                "lora_file_path": chosen_lora_file,
            }

    return {
        "downloaded": False,
        "incomplete": False,
        "partial_size_bytes": 0,
        "partial_size_human": "0 B",
        "disk_size_bytes": 0,
        "disk_size_human": "0 B",
        "local_path": None,
        "lora_file_path": None,
    }


def _calc_dir_bytes(path: Path) -> int:
    seen_inodes: set[tuple[int, int]] = set()
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file() and not item.is_symlink():
                st = item.stat()
                key = (st.st_dev, st.st_ino)
                if key not in seen_inodes:
                    seen_inodes.add(key)
                    total += st.st_size
        except OSError:
            continue
    return total


def get_cache_summary(models: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate deduplicated local cache disk usage across scanned model entries."""
    seen_downloaded: dict[str, int] = {}
    seen_incomplete: dict[str, int] = {}
    for m in models:
        rid = str(m.get("repo_id") or "")
        if not rid:
            continue
        if m.get("downloaded"):
            seen_downloaded[rid] = max(seen_downloaded.get(rid, 0), int(m.get("disk_size_bytes") or 0))
        elif m.get("incomplete"):
            seen_incomplete[rid] = max(seen_incomplete.get(rid, 0), int(m.get("partial_size_bytes") or 0))
    total_bytes = sum(seen_downloaded.values()) + sum(seen_incomplete.values())
    return {
        "total_bytes": total_bytes,
        "total_human": _human_size(total_bytes),
        "cached_count": len(seen_downloaded),
        "incomplete_count": len(seen_incomplete),
    }


_INCOMPLETE_ACTIVE_GRACE_SEC = 600.0


def _has_fresh_incomplete(path: Path, min_age_sec: float = _INCOMPLETE_ACTIVE_GRACE_SEC) -> bool:
    """True if ``path`` holds any *.incomplete blob modified within ``min_age_sec`` (active download)."""
    if not path.is_dir():
        return False
    now = time.time()
    for inc in path.rglob("*.incomplete"):
        try:
            st = inc.stat()
        except OSError:
            continue
        if min_age_sec <= 0 or (now - st.st_mtime) < min_age_sec:
            return True
    return False


def delete_model_cache(repo_id: str) -> dict[str, Any]:
    """Safely remove a model's HF Hub cache and/or studio-local weights directory."""
    rid = (repo_id or "").strip()
    if not _is_valid_repo_id(rid):
        raise ValueError("Invalid repo_id format; expected 'owner/repo'.")

    from .runner import JOB_MANAGER

    with _DELETE_CACHE_LOCK:
        active = JOB_MANAGER.get_active_job()
        if active:
            detail = active.get("summary") or active.get("id") or "job"
            raise RuntimeError(
                f"Cannot delete cache for '{rid}' while a job is active ({active.get('kind', 'job')}: {detail}). "
                "Stop the active render or download first."
            )

        hf_root = HF_HUB_CACHE.resolve()
        models_root = MODELS_DIR.resolve()
        targets: list[Path] = []

        hf_raw = _hf_cache_dir_for_repo(rid)
        hf_target = hf_raw.resolve()
        if hf_raw.is_symlink():
            raise RuntimeError(f"Refusing to delete '{rid}': cache path is a symlink ({hf_raw}).")
        if hf_target.parent == hf_root and hf_target.name.startswith("models--") and hf_target.exists():
            targets.append(hf_target)

        for leaf in (rid.split("/")[-1], rid.replace("/", "--")):
            local_raw = MODELS_DIR / leaf
            local_target = local_raw.resolve()
            if local_raw.is_symlink():
                raise RuntimeError(f"Refusing to delete '{rid}': local model path is a symlink ({local_raw}).")
            if local_target.parent == models_root and local_target.exists() and local_target.is_dir():
                targets.append(local_target)

        if not targets:
            raise FileNotFoundError(f"No cached files found for {rid}")

        if any(_has_fresh_incomplete(t) for t in targets):
            raise RuntimeError(
                f"Cannot delete cache for '{rid}': a Hugging Face download appears to be in progress "
                f"(*.incomplete modified within the last {int(_INCOMPLETE_ACTIVE_GRACE_SEC // 60)} minutes). "
                "Wait for the download to finish or stop it first."
            )

        freed = 0
        removed: list[str] = []
        for t in targets:
            # Re-check right before the destructive call: a download may have started
            # between the check above and the removal.
            if _has_fresh_incomplete(t):
                raise RuntimeError(
                    f"Cannot delete cache for '{rid}': a download became active during cleanup. "
                    "Wait for it to finish or stop it first."
                )
            active = JOB_MANAGER.get_active_job()
            if active:
                detail = active.get("summary") or active.get("id") or "job"
                raise RuntimeError(
                    f"Cannot delete cache for '{rid}' while a job is active ({active.get('kind', 'job')}: {detail}). "
                    "Stop the active render or download first."
                )
            freed += _calc_dir_bytes(t)
            shutil.rmtree(t)
            removed.append(str(t))

        return {
            "repo_id": rid,
            "freed_bytes": freed,
            "freed_human": _human_size(freed),
            "removed": removed,
        }


def _snapshot_is_lora(snap_dir: Path | None) -> bool:
    """Cheaply detect LoRA adapter weights by peeking at safetensors header keys."""
    if not snap_dir or not snap_dir.is_dir():
        return False
    for path in sorted(snap_dir.glob("*.safetensors"))[:3]:
        try:
            with path.open("rb") as fh:
                header_len = struct.unpack("<Q", fh.read(8))[0]
                head = fh.read(min(header_len, 1_500_000))
            if any(tok in head for tok in (b"lora_down", b"lora_up", b"lora_A", b"lora_B")):
                return True
        except Exception:
            continue
    return False


def _infer_repo_metadata(repo_id: str, snap_dir: Path | None = None) -> dict[str, Any] | None:
    """Classify a local or HF media repo cleanly; returns None if it looks like a pure text LLM or non-MLX GGUF."""
    low = repo_id.lower()
    if any(tok in low for tok in _LLM_SKIP_TOKENS) and "qwen-image" not in low:
        return None
    if any(tok in low for tok in ("gguf", "-fp8", "_fp8")) and "mlx" not in low:
        return None

    unfiltered = any(kw in low for kw in _UNFILTERED_KEYWORDS)
    snap_files: set[str] = set()
    if snap_dir and snap_dir.is_dir():
        for p in snap_dir.iterdir():
            snap_files.add(p.name.lower())
        # Skip pure CausalLM / LLM snapshots without diffusers/LTX components
        cfg_file = snap_dir / "config.json"
        if cfg_file.is_file() and "audio_vae.safetensors" not in snap_files and "transformer" not in snap_files and "model_index.json" not in snap_files:
            try:
                cfg_data = json.loads(cfg_file.read_text(encoding="utf-8"))
                archs = " ".join(cfg_data.get("architectures") or []).lower()
                if "forcausallm" in archs or "vl" in archs or "qwen" in archs:
                    return None
            except Exception:
                pass

    is_ltx = "ltx" in low or "audio_vae.safetensors" in snap_files or "connector.safetensors" in snap_files
    is_lora = ("lora" in low and not is_ltx) or _snapshot_is_lora(snap_dir)

    if is_ltx and not ("lora" in low and "dmd" not in low and "mlx" not in low):
        family = "ltx-2.5" if ("2.5" in low or "duration_head.safetensors" in snap_files) else "ltx-2.3"
        meta: dict[str, Any] = {
            "engine": "ltx-2-mlx",
            "category": "unfiltered_video" if unfiltered else "video_audio",
            "role": "checkpoint",
            "family": family,
            "supports_t2i": False,
            "supports_i2i": False,
            "supports_t2v": True,
            "supports_i2v": True,
            "supports_audio": True,
            "unfiltered": unfiltered,
        }
        # 10eros / unfiltered LTX packs carry only the distilled transformer (no dev weights).
        if unfiltered and family == "ltx-2.3":
            meta["distilled_only"] = True
        return meta

    if is_lora or ("lora" in low and "ltx" in low and "mlx" not in low):
        if "ltx-2.5" in low or "ltx2.5" in low:
            fam, eng = "ltx-2.5", "ltx-2-mlx"
        elif "ltx" in low:
            fam, eng = "ltx-2.3", "ltx-2-mlx"
        elif "wan" in low:
            fam, eng = "wan2.2", "mlx-gen"
        elif "flux3" in low or "flux-3" in low:
            fam, eng = "flux3", "mlx-gen"
        elif "flux2" in low or "flux.2" in low:
            fam, eng = "flux2", "mlx-gen"
        elif "flux" in low:
            fam, eng = "flux", "mlx-gen"
        elif "qwen" in low:
            fam, eng = "qwen", "mlx-gen"
        else:
            fam, eng = "z-image", "mlx-gen"
        return {
            "engine": eng,
            "category": "lora",
            "role": "lora",
            "family": fam,
            "supports_t2i": fam in ("z-image", "flux", "flux2", "flux3", "qwen"),
            "supports_i2i": fam in ("z-image", "flux", "flux2", "flux3", "qwen"),
            "supports_t2v": fam in ("ltx-2.3", "ltx-2.5", "wan2.2"),
            "supports_i2v": fam in ("ltx-2.3", "ltx-2.5", "wan2.2"),
            "supports_audio": False,
            "unfiltered": unfiltered,
        }

    if any(k in low for k in ("wan", "bernini", "minimax-h3", "cogvideo")):
        if "bernini" in low:
            fam = "bernini"
        elif "minimax" in low:
            fam = "minimax-h3"
        else:
            fam = "wan2.2"
        return {
            "engine": "mlx-gen",
            "category": "unfiltered_video" if unfiltered else "video",
            "role": "checkpoint",
            "family": fam,
            "supports_t2i": False,
            "supports_i2i": False,
            "supports_t2v": True,
            "supports_i2v": True,
            "supports_audio": False,
            "unfiltered": unfiltered,
        }

    if any(k in low for k in ("seedvr2", "swiftvr")):
        return {
            "engine": "mlx-gen",
            "category": "upscaler",
            "role": "upscaler",
            "family": "seedvr2",
            "supports_t2i": False,
            "supports_i2i": False,
            "supports_t2v": False,
            "supports_i2v": False,
            "supports_audio": False,
            "unfiltered": False,
        }

    if any(k in low for k in ("z-image", "flux", "qwen-image", "ernie-image", "bonsai-image", "fibo", "krea", "shuttle")):
        if "flux-3" in low or "flux3" in low:
            fam = "flux3"
        elif "flux.2" in low or "flux2" in low:
            fam = "flux2"
        elif "flux" in low or "shuttle" in low:
            fam = "flux"
        elif "qwen" in low:
            fam = "qwen"
        else:
            fam = "z-image"
        is_unfiltered = unfiltered or ("shuttle" in low)
        return {
            "engine": "mlx-gen",
            "category": "unfiltered" if is_unfiltered else "image",
            "role": "checkpoint",
            "family": fam,
            "supports_t2i": True,
            "supports_i2i": True,
            "supports_t2v": False,
            "supports_i2v": False,
            "supports_audio": False,
            "unfiltered": is_unfiltered,
        }

    return None


def discover_local_models(existing_repo_ids: set[str]) -> list[dict[str, Any]]:
    """Auto-discover downloaded MLX media models in HF cache / studio models dir (0 network calls)."""
    discovered: list[dict[str, Any]] = []
    if HF_HUB_CACHE.is_dir():
        for repo_dir in sorted(HF_HUB_CACHE.glob("models--*")):
            parts = repo_dir.name[len("models--") :].split("--", 1)
            if len(parts) != 2:
                continue
            repo_id = f"{parts[0]}/{parts[1]}"
            if repo_id in existing_repo_ids:
                continue
            snaps_dir = repo_dir / "snapshots"
            if not snaps_dir.is_dir():
                continue
            snaps = sorted([p for p in snaps_dir.iterdir() if p.is_dir()], key=lambda p: p.stat().st_mtime, reverse=True)
            if not snaps:
                continue
            meta = _infer_repo_metadata(repo_id, snap_dir=snaps[0])
            if not meta:
                continue
            cache_info = _inspect_repo_cache(repo_id, is_lora=(meta["role"] == "lora"))
            if not cache_info["downloaded"]:
                continue
            discovered.append(
                {
                    "id": repo_id,
                    "repo_id": repo_id,
                    "name": f"{repo_id.split('/')[-1]} (Auto-Discovered)",
                    **meta,
                    "gated": False,
                    "est_ram_gb": _estimate_ram_gb(repo_id, meta["role"], meta["family"]),
                    "filename": None,
                    "description": f"Auto-discovered locally cached model at {cache_info['local_path']}.",
                    "default_steps_draft": 8 if meta["supports_t2v"] else 4,
                    "default_steps_hq": 15 if meta["supports_t2v"] else 12,
                    "auto_discovered": True,
                    **cache_info,
                }
            )
    return discovered


def _infer_model_license(entry: dict[str, Any]) -> tuple[str, bool]:
    """Return (license_label, commercial_ok) for catalog transparency."""
    explicit_lic = entry.get("license")
    explicit_ok = entry.get("commercial_ok")
    if isinstance(explicit_lic, str) and explicit_lic.strip():
        return explicit_lic.strip(), bool(explicit_ok)

    repo_low = str(entry.get("repo_id") or entry.get("id") or "").lower()
    fam_low = str(entry.get("family") or "").lower()
    engine_low = str(entry.get("engine") or "").lower()
    unfiltered = bool(entry.get("unfiltered"))

    if engine_low == "ml-sharp" or "apple/sharp" in repo_low:
        return "Apple Research", False
    if "flux.1-dev" in repo_low or "flux1-dev" in repo_low or fam_low == "flux.1-dev":
        return "FLUX.1 [dev] NC", False
    if "flux.2" in repo_low or "flux-3" in repo_low or fam_low == "flux.2-klein":
        return "FLUX Community", False
    if fam_low in {"ltx-2.3", "ltx-2.5"} or "ltx-" in repo_low:
        return ("Community", False) if unfiltered else ("LTX Community", True)
    if (
        fam_low in {"z-image", "wan2.2", "qwen-image", "seedvr2", "upscaler"}
        or any(tok in repo_low for tok in ("z-image", "wan2.2", "seedvr2", "qwen-image"))
    ):
        return ("Community", False) if unfiltered else ("Apache-2.0", True)
    return "Community", False


def _estimate_disk_gb(entry: dict[str, Any]) -> float:
    """Estimate download/cache disk size in GB for preflight space checks."""
    explicit = entry.get("est_disk_gb")
    if isinstance(explicit, (int, float)) and explicit > 0:
        return round(float(explicit), 1)
    repo_id = str(entry.get("repo_id") or entry.get("id") or "")
    engine = str(entry.get("engine") or "")
    role = str(entry.get("role") or "checkpoint")
    family = str(entry.get("family") or "")
    if repo_id == "apple/Sharp" or engine == "ml-sharp":
        return 2.8
    if role == "lora":
        return 0.5
    if role == "text_encoder":
        return 7.5
    ram = float(entry.get("est_ram_gb") or _estimate_ram_gb(repo_id, role, family))
    if family == "ltx-2.3":
        return round(max(2.0, ram * 0.95), 1)
    return round(max(1.0, ram * 0.85), 1)


def scan_hf_cache(omlx_online: bool = True) -> list[dict[str, Any]]:
    """Scan local HF hub cache & studio models dir with ZERO network calls + attach hardware fit."""
    catalog = load_catalog()
    token_ok = check_hf_token()
    total_ram_gb = detect_system_memory_gb()
    enriched: list[dict[str, Any]] = []
    seen_repos: set[str] = set()

    for entry in catalog:
        repo_id = (entry.get("repo_id") or entry.get("id") or "").strip()
        if not repo_id:
            continue
        seen_repos.add(repo_id)
        is_lora = entry.get("role") == "lora" or entry.get("category") == "lora"
        cache_info = _inspect_repo_cache(
            repo_id,
            is_lora=is_lora,
            preferred_file=entry.get("filename"),
        )
        fit = compute_hardware_fit(entry, total_ram_gb=total_ram_gb, omlx_online=omlx_online)
        lic_label, comm_ok = _infer_model_license(entry)
        item = dict(entry)
        item.setdefault("repo_id", repo_id)
        item.update(cache_info)
        item.update(fit)
        item["est_disk_gb"] = _estimate_disk_gb(entry)
        item["license"] = lic_label
        item["commercial_ok"] = comm_ok
        item["status_label"] = "Already Downloaded" if cache_info["downloaded"] else "Download Now"
        item["hf_token_present"] = token_ok
        item["auto_discovered"] = bool(entry.get("auto_discovered", False))
        enriched.append(item)

    for disc in discover_local_models(seen_repos):
        fit = compute_hardware_fit(disc, total_ram_gb=total_ram_gb, omlx_online=omlx_online)
        lic_label, comm_ok = _infer_model_license(disc)
        disc.update(fit)
        disc["est_disk_gb"] = _estimate_disk_gb(disc)
        disc["license"] = lic_label
        disc["commercial_ok"] = comm_ok
        disc["status_label"] = "Already Downloaded"
        disc["hf_token_present"] = token_ok
        enriched.append(disc)

    return enriched


def get_model_entry(model_id_or_repo: str) -> dict[str, Any] | None:
    """Return enriched entry by id or repo_id."""
    wanted = (model_id_or_repo or "").strip()
    if not wanted:
        return None
    for item in scan_hf_cache():
        if item.get("id") == wanted or item.get("repo_id") == wanted:
            copy = dict(item)
            copy["est_disk_gb"] = _estimate_disk_gb(copy)
            return copy
    return None


def _verify_safetensors_header(path: Path) -> str | None:
    """Return error string if safetensors header length/JSON is invalid, else None."""
    try:
        fsize = path.stat().st_size
        if fsize < 8:
            return f"{path.name}: file too small ({fsize} bytes)"
        with path.open("rb") as fh:
            hdr_len = struct.unpack("<Q", fh.read(8))[0]
            if hdr_len == 0 or hdr_len > min(64 * 1024 * 1024, fsize - 8):
                return f"{path.name}: corrupt header length ({hdr_len})"
            hdr_raw = fh.read(hdr_len)
            parsed = json.loads(hdr_raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                return f"{path.name}: header JSON is not an object"
        return None
    except Exception as exc:
        return f"{path.name}: {exc}"


def check_model_integrity(repo_id: str) -> dict[str, Any]:
    """Verify cached weight files are non-empty and safetensors headers parse cleanly."""
    entry = get_model_entry(repo_id)
    local_raw = (entry or {}).get("local_path") or ""
    if not local_raw:
        return {"repo_id": repo_id, "ok": False, "files_checked": 0, "errors": ["Model is not cached locally."]}
    local_path = Path(local_raw)
    if not local_path.exists():
        return {"repo_id": repo_id, "ok": False, "files_checked": 0, "errors": [f"Missing path: {local_path}"]}

    files = [local_path] if local_path.is_file() else [p for p in local_path.rglob("*") if p.is_file()]
    errors: list[str] = []
    checked = 0
    for f in files:
        if f.suffix.lower() not in WEIGHT_EXTENSIONS:
            continue
        checked += 1
        try:
            if f.stat().st_size == 0:
                errors.append(f"{f.name}: empty 0-byte weight file")
                continue
        except OSError as exc:
            errors.append(f"{f.name}: {exc}")
            continue
        if f.suffix.lower() == ".safetensors":
            err = _verify_safetensors_header(f)
            if err:
                errors.append(err)
    return {
        "repo_id": repo_id,
        "ok": checked > 0 and len(errors) == 0,
        "files_checked": checked,
        "errors": errors,
    }


def list_incomplete_downloads() -> list[dict[str, Any]]:
    """Scan local Hugging Face cache for stalled *.incomplete partial download blobs."""
    if not HF_HUB_CACHE.is_dir():
        return []
    hits: list[dict[str, Any]] = []
    for p in HF_HUB_CACHE.rglob("*.incomplete"):
        try:
            st = p.stat()
            hits.append(
                {
                    "path": str(p),
                    "name": p.name,
                    "size_bytes": int(st.st_size),
                    "size_mb": round(st.st_size / (1024 * 1024), 2),
                }
            )
        except OSError:
            continue
    return hits


def clean_incomplete_downloads(min_age_sec: float = _INCOMPLETE_ACTIVE_GRACE_SEC) -> dict[str, Any]:
    """Remove stalled *.incomplete download blobs inside HF_HUB_CACHE.

    Blobs modified within ``min_age_sec`` (default 10 minutes) are treated as active
    Hugging Face downloads and skipped instead of being deleted.
    """
    hits = list_incomplete_downloads()
    freed = 0
    removed = 0
    skipped_active = 0
    now = time.time()
    cache_root = HF_HUB_CACHE.resolve()
    for item in hits:
        p = Path(item["path"]).resolve()
        if cache_root not in p.parents or not p.name.endswith(".incomplete"):
            continue
        try:
            st = p.stat()
            if min_age_sec > 0 and (now - st.st_mtime) < min_age_sec:
                skipped_active += 1
                continue
            freed += st.st_size
            p.unlink(missing_ok=True)
            removed += 1
        except OSError:
            continue
    return {
        "removed": removed,
        "bytes_freed": freed,
        "mb_freed": round(freed / (1024 * 1024), 2),
        "skipped_active": skipped_active,
    }


def add_custom_model(
    repo_id: str,
    filename: str | None = None,
    family: str = "z-image",
    entry_type: str = "Unfiltered Model",
    name: str | None = None,
) -> dict[str, Any]:
    """Validate and permanently append/update a custom HF repo or LoRA in models.json."""
    repo_id = (repo_id or "").strip()
    if not _is_valid_repo_id(repo_id):
        raise ValueError("repo_id must be in 'owner/repo' Hugging Face format.")

    norm_family = family.strip().lower()
    et_low = entry_type.lower()
    is_lora = "lora" in et_low
    is_encoder = "encoder" in et_low
    is_video = norm_family in ("ltx-2.3", "ltx-2.5", "wan2.2", "bernini", "minimax-h3") or "video" in et_low

    if norm_family in ("ltx-2.3", "ltx-2.5"):
        engine = "ltx-2-mlx"
    elif is_encoder:
        engine = "hf"
    else:
        engine = "mlx-gen"

    if is_lora:
        category = "lora"
        role = "lora"
    elif is_encoder:
        category = "text_encoder"
        role = "text_encoder"
    elif is_video:
        category = "unfiltered_video" if ("unfiltered" in et_low or any(k in repo_id.lower() for k in _UNFILTERED_KEYWORDS)) else "video"
        role = "checkpoint"
    else:
        category = "unfiltered"
        role = "checkpoint"

    entry_id = f"{repo_id}:{filename.strip()}" if (is_lora and filename and filename.strip()) else repo_id
    unfiltered = ("unfiltered" in et_low) or any(k in repo_id.lower() for k in _UNFILTERED_KEYWORDS)

    new_entry: dict[str, Any] = {
        "id": entry_id,
        "repo_id": repo_id,
        "name": (name or "").strip() or f"{repo_id} ({entry_type})",
        "engine": engine,
        "category": category,
        "role": role,
        "family": norm_family,
        "supports_t2i": not is_video and not is_encoder and not is_lora,
        "supports_i2i": not is_video and not is_encoder and not is_lora,
        "supports_t2v": is_video and not is_encoder,
        "supports_i2v": is_video and not is_encoder,
        "supports_audio": norm_family in ("ltx-2.3", "ltx-2.5") and not is_lora and not is_encoder,
        "gated": False,
        "unfiltered": unfiltered,
        "est_ram_gb": _estimate_ram_gb(repo_id, role, norm_family),
        "filename": filename.strip() if filename and filename.strip() else None,
        "description": f"Custom {entry_type} added by user ({norm_family}).",
        "default_steps_draft": 8 if is_video else 4,
        "default_steps_hq": 15 if is_video else 12,
        "custom": True,
    }

    with _CATALOG_LOCK:
        catalog = load_catalog()
        catalog = [c for c in catalog if c.get("id") != entry_id]
        catalog.append(new_entry)
        save_catalog(catalog)
    return get_model_entry(entry_id) or new_entry


def import_discovered_model(entry: dict[str, Any]) -> dict[str, Any]:
    """Persist a model entry discovered by the HF Hub scanner into models.json."""
    repo_id = (entry.get("repo_id") or entry.get("id") or "").strip()
    if not _is_valid_repo_id(repo_id):
        raise ValueError("Invalid repo_id")

    record = {
        "id": entry.get("id") or repo_id,
        "repo_id": repo_id,
        "name": entry.get("name") or repo_id,
        "engine": entry.get("engine", "mlx-gen"),
        "category": entry.get("category", "image"),
        "role": entry.get("role", "checkpoint"),
        "family": entry.get("family", "z-image"),
        "supports_t2i": bool(entry.get("supports_t2i", False)),
        "supports_i2i": bool(entry.get("supports_i2i", False)),
        "supports_t2v": bool(entry.get("supports_t2v", False)),
        "supports_i2v": bool(entry.get("supports_i2v", False)),
        "supports_audio": bool(entry.get("supports_audio", False)),
        "gated": bool(entry.get("gated", False)),
        "unfiltered": bool(entry.get("unfiltered", False)),
        "est_ram_gb": int(entry.get("est_ram_gb") or _estimate_ram_gb(repo_id, entry.get("role", "checkpoint"), entry.get("family", ""))),
        "filename": entry.get("filename"),
        "description": entry.get("description") or f"Imported from Hugging Face Hub ({entry.get('family', 'mlx')}).",
        "default_steps_draft": int(entry.get("default_steps_draft") or (8 if entry.get("supports_t2v") else 4)),
        "default_steps_hq": int(entry.get("default_steps_hq") or (15 if entry.get("supports_t2v") else 12)),
        "custom": True,
    }
    with _CATALOG_LOCK:
        catalog = load_catalog()
        catalog = [c for c in catalog if c.get("id") != record["id"]]
        catalog.append(record)
        save_catalog(catalog)
    return get_model_entry(record["id"]) or record


def discover_hf_models(
    preset: str = "unfiltered_video",
    query: str = "",
    limit: int = 25,
    omlx_online: bool = True,
) -> list[dict[str, Any]]:
    """Explicit on-demand Hugging Face Hub scanner (only runs when user clicks Scan HF Hub)."""
    existing_ids = {
        repo_id
        for repo_id in ((m.get("repo_id") or m.get("id") or "").strip() for m in load_catalog())
        if repo_id
    }
    total_ram_gb = detect_system_memory_gb()
    preset = (preset or "all").strip().lower()
    q = (query or "").strip()

    urls: list[str] = []
    if q:
        from urllib.parse import quote_plus

        urls.append(f"https://huggingface.co/api/models?search={quote_plus(q)}&sort=downloads&direction=-1&limit={limit}")
    elif preset == "unfiltered_video":
        urls = [
            "https://huggingface.co/api/models?author=MLXBits&search=ltx&sort=downloads&direction=-1&limit=20",
            "https://huggingface.co/api/models?search=ltx-2.3+nsfw&sort=downloads&direction=-1&limit=12",
            "https://huggingface.co/api/models?search=wan2.2+nsfw&sort=downloads&direction=-1&limit=12",
        ]
    elif preset == "ltx":
        urls = [
            "https://huggingface.co/api/models?author=dgrauet&sort=downloads&direction=-1&limit=15",
            "https://huggingface.co/api/models?search=ltx-2.5+mlx&sort=downloads&direction=-1&limit=15",
            "https://huggingface.co/api/models?search=ltx-2.3+mlx&sort=downloads&direction=-1&limit=15",
        ]
    elif preset == "wan_video":
        urls = [
            "https://huggingface.co/api/models?author=AbstractFramework&search=wan&sort=downloads&direction=-1&limit=15",
            "https://huggingface.co/api/models?author=AbstractFramework&search=minimax&sort=downloads&direction=-1&limit=10",
            "https://huggingface.co/api/models?author=AbstractFramework&search=bernini&sort=downloads&direction=-1&limit=10",
        ]
    elif preset == "unfiltered_image":
        urls = [
            "https://huggingface.co/api/models?search=flux.1dev+abliterated&sort=downloads&direction=-1&limit=15",
            "https://huggingface.co/api/models?search=flux.2+klein+uncensored&sort=downloads&direction=-1&limit=15",
            "https://huggingface.co/api/models?search=z-image+uncensored&sort=downloads&direction=-1&limit=15",
        ]
    elif preset == "image":
        urls = [
            "https://huggingface.co/api/models?author=AbstractFramework&sort=downloads&direction=-1&limit=25",
            "https://huggingface.co/api/models?author=mlx-community&search=z-image&sort=downloads&direction=-1&limit=10",
        ]
    else:
        urls = [
            "https://huggingface.co/api/models?author=MLXBits&search=ltx&sort=downloads&direction=-1&limit=12",
            "https://huggingface.co/api/models?author=dgrauet&sort=downloads&direction=-1&limit=12",
            "https://huggingface.co/api/models?author=AbstractFramework&sort=downloads&direction=-1&limit=20",
        ]

    raw_items: list[dict[str, Any]] = []
    seen: set[str] = set()
    with httpx.Client(timeout=10.0, headers={"User-Agent": "ai-media-studio/1.0"}) as client:
        for url in urls:
            try:
                resp = client.get(url)
                resp.raise_for_status()
                payload = resp.json()
                if not isinstance(payload, list):
                    continue
                for m in payload:
                    if not isinstance(m, dict):
                        continue
                    rid = m.get("id")
                    if rid and rid not in seen:
                        seen.add(rid)
                        raw_items.append(m)
            except Exception:
                continue

    results: list[dict[str, Any]] = []
    for m in raw_items:
        rid = m.get("id")
        if not rid:
            continue
        low_rid = rid.lower()
        if preset == "unfiltered_image" and any(skip in low_rid for skip in ("gguf", "nf4", "fp4", "upsampler", "text-encoder", "text_encoder")):
            continue
        meta = _infer_repo_metadata(rid)
        if not meta:
            continue
        # For LTX packs from random authors, prefer MLX-compatible packs unless LoRA
        if meta["engine"] == "ltx-2-mlx" and meta["role"] == "checkpoint" and "mlx" not in rid.lower():
            continue
        downloads = _safe_int(m.get("downloads"), 0)
        likes = _safe_int(m.get("likes"), 0)
        entry: dict[str, Any] = {
            "id": rid,
            "repo_id": rid,
            "name": rid.split("/")[-1],
            **meta,
            "gated": bool(m.get("gated", False)),
            "est_ram_gb": _estimate_ram_gb(rid, meta["role"], meta["family"]),
            "downloads": downloads,
            "likes": likes,
            "already_in_catalog": rid in existing_ids,
            "description": f"HF Hub ({downloads:,} downloads) · {meta['family']} · {'Audio+Video' if meta['supports_audio'] else meta['role']}",
        }
        entry.update(compute_hardware_fit(entry, total_ram_gb=total_ram_gb, omlx_online=omlx_online))
        results.append(entry)
        if len(results) >= limit:
            break

    # Sort recommended & not-yet-in-catalog first, then by downloads
    results.sort(key=lambda x: (x["already_in_catalog"], x["hw_fit"] != "recommended", -x["downloads"]))
    return results
