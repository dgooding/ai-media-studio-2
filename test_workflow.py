#!/usr/bin/env python3
"""End-to-end verification workflow for AI Media Studio + local oMLX Qwen 4 VLM.

MANUAL ONLY: downloads models, renders real images/video (GPU time + network),
needs oMLX running. NOT part of CI. The automated suite is:
    .venv/bin/python -W default -m unittest discover -s tests
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

STUDIO_HOME = Path(__file__).resolve().parent
if str(STUDIO_HOME) not in sys.path:
    sys.path.insert(0, str(STUDIO_HOME))

from studio_core.catalog import scan_hf_cache
from studio_core.config import get_memory_telemetry, load_config
from studio_core.omlx import (
    enhance_prompt_local,
    get_omlx_status,
    inspect_output_local,
    suggest_i2v_motion_local,
)
from studio_core.runner import (
    JOB_MANAGER,
    start_download_job,
    start_image_job,
    start_promote_hq_job,
    start_video_job,
)

SEED_IDEA = "a vintage brass mechanical clockwork owl perched on a rain-slicked Tokyo rooftop at dawn"


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify AI Media Studio Draft -> Qwen4 VLM -> HQ/I2V pipeline")
    parser.add_argument("--promote-hq", action="store_true", help="Also run HQ promotion on the draft image")
    parser.add_argument("--i2v", action="store_true", help="Also run I2V generation if a video model is cached")
    parser.add_argument("--seed", type=int, default=424242, help="Deterministic seed for verification")
    args = parser.parse_args()

    cfg = load_config()
    print("[1/5] Config & Memory:", json.dumps({"total_ram_gb": cfg["total_ram_gb"], "ltx_default_quant": cfg["ltx_default_quant"], "ltx_low_ram": cfg["ltx_low_ram"], "mlx_cache_limit_gb": cfg["mlx_cache_limit_gb"], "ram": get_memory_telemetry()}))

    omlx = get_omlx_status()
    print("[2/5] Local oMLX Qwen 4 status:", json.dumps(omlx))

    enh = enhance_prompt_local(SEED_IDEA, media_type="image")
    image_prompt = enh["enhanced_prompt"]
    print(f"[2/5] Enhanced image prompt (fallback={enh.get('fallback')}): {image_prompt}")

    models = scan_hf_cache()
    cached_img = [m for m in models if m["category"] == "image" and m["role"] == "checkpoint" and m["downloaded"]]
    if cached_img:
        chosen_img_model = cached_img[0]["id"]
        print(f"[3/5] Using already-cached image model: {chosen_img_model}")
    else:
        chosen_img_model = "AbstractFramework/z-image-turbo-8bit"
        print(f"[3/5] No cached image model found; downloading {chosen_img_model}...")
        dl_job = start_download_job(chosen_img_model)
        dl_res = JOB_MANAGER.wait_for_job(dl_job, timeout=1800)
        print("[3/5] Download complete:", json.dumps(dl_res))

    print("[4/5] Generating 512x512 Draft Preview image...")
    img_job = start_image_job(
        prompt=image_prompt,
        model=chosen_img_model,
        draft_preview=True,
        width=512,
        height=512,
        seed=args.seed,
    )
    img_res = JOB_MANAGER.wait_for_job(img_job, timeout=900)
    out_png = Path(img_res["output_path"])
    assert out_png.exists(), f"Missing output PNG: {out_png}"
    with Image.open(out_png) as im:
        im.verify()
    with Image.open(out_png) as im:
        print(f"[4/5] Draft PNG verified: {out_png} ({im.size[0]}x{im.size[1]}, format={im.format})")

    print("[5/5] Passing Draft PNG to local oMLX Qwen 4 VLM (inspect + I2V motion)...")
    qa = inspect_output_local(out_png, image_prompt)
    print("[5/5] Qwen 4 VLM Inspection:", json.dumps(qa, indent=2))

    motion = suggest_i2v_motion_local(out_png, user_hint="owl turns head and brass wings shimmer in morning drizzle", sync_audio=True)
    print("[5/5] Qwen 4 VLM I2V Motion Prompt:", json.dumps(motion, indent=2))

    if args.promote_hq:
        print("[OPT] Promoting Draft Preview to HQ (locked seed)...")
        hq_job = start_promote_hq_job(img_res["id"], use_seedvr2=True)
        hq_res = JOB_MANAGER.wait_for_job(hq_job, timeout=1200)
        print("[OPT] HQ Image verified:", json.dumps(hq_res))

    if args.i2v:
        cached_vid = [m for m in scan_hf_cache() if m["category"] in ("video_audio", "video") and m["downloaded"]]
        if not cached_vid:
            print("[OPT] Skipping --i2v: no video checkpoint downloaded in local cache yet.")
        else:
            vid_model = cached_vid[0]["id"]
            print(f"[OPT] Running Draft I2V with {vid_model}...")
            vid_job = start_video_job(
                prompt=motion["motion_prompt"],
                model=vid_model,
                image_path=str(out_png),
                draft_preview=True,
                sync_audio=bool(cached_vid[0].get("supports_audio")),
                seed=args.seed,
            )
            vid_res = JOB_MANAGER.wait_for_job(vid_job, timeout=1800)
            print("[OPT] Draft I2V verified:", json.dumps(vid_res))

    # Confirm zero lingering mlxgen/ltx-2-mlx child processes
    ps_check = subprocess.run(["pgrep", "-fl", "mlxgen|ltx-2-mlx"], capture_output=True, text=True)
    lingering = [ln for ln in ps_check.stdout.splitlines() if ln.strip()]
    assert not lingering, f"Lingering MLX processes found: {lingering}"
    print("[PASS] Zero lingering MLX render processes. RAM telemetry:", json.dumps(get_memory_telemetry()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
