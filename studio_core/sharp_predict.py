"""Standalone Apple SHARP 3DGS inference script (MPS/CPU, zero CUDA/gsplat dependency)."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import torch
import torch.nn.functional as F

from sharp.models import PredictorParams, create_predictor
from sharp.utils import io
from sharp.utils.gaussians import save_ply, unproject_gaussians


@torch.no_grad()
def predict_single(input_path: Path, output_ply: Path, checkpoint_path: Path, device_str: str) -> None:
    t0 = time.monotonic()
    if device_str == "default":
        if torch.cuda.is_available():
            device = torch.device("cuda")
        elif torch.backends.mps.is_available():
            device = torch.device("mps")
        else:
            device = torch.device("cpu")
    else:
        device = torch.device(device_str)

    print(f"[SHARP] Loading checkpoint: {checkpoint_path.name} on {device}", flush=True)
    state_dict = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    predictor = create_predictor(PredictorParams())
    predictor.load_state_dict(state_dict)
    predictor.eval()
    predictor.to(device)

    print(f"[SHARP] Loading image: {input_path.name}", flush=True)
    image, _, f_px = io.load_rgb(input_path)
    height, width = image.shape[:2]

    internal_shape = (1536, 1536)
    image_pt = torch.from_numpy(image.copy()).float().to(device).permute(2, 0, 1) / 255.0
    disparity_factor = torch.tensor([f_px / width]).float().to(device)
    image_resized_pt = F.interpolate(
        image_pt[None],
        size=(internal_shape[1], internal_shape[0]),
        mode="bilinear",
        align_corners=True,
    )

    print("[SHARP] Predicting 3D Gaussians…", flush=True)
    gaussians_ndc = predictor(image_resized_pt, disparity_factor)

    intrinsics = torch.tensor(
        [
            [f_px, 0, width / 2, 0],
            [0, f_px, height / 2, 0],
            [0, 0, 1, 0],
            [0, 0, 0, 1],
        ],
        dtype=torch.float32,
        device=device,
    )
    intrinsics_resized = intrinsics.clone()
    intrinsics_resized[0] *= internal_shape[0] / width
    intrinsics_resized[1] *= internal_shape[1] / height

    gaussians = unproject_gaussians(
        gaussians_ndc, torch.eye(4, device=device), intrinsics_resized, internal_shape
    )

    output_ply.parent.mkdir(parents=True, exist_ok=True)
    print(f"[SHARP] Saving PLY: {output_ply.name}", flush=True)
    save_ply(gaussians, f_px, (height, width), output_ply)
    elapsed = time.monotonic() - t0
    print(f"[SHARP] Done in {elapsed:.1f}s ({output_ply.stat().st_size / (1024*1024):.1f} MB)", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", required=True, type=Path)
    ap.add_argument("-o", "--output", required=True, type=Path)
    ap.add_argument("-c", "--checkpoint", required=True, type=Path)
    ap.add_argument("--device", default="mps")
    args = ap.parse_args()
    predict_single(args.input, args.output, args.checkpoint, args.device)
    return 0


if __name__ == "__main__":
    sys.exit(main())
