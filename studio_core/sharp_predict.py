"""Standalone Apple SHARP 3DGS inference script (MPS/CPU, zero CUDA/gsplat dependency)."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path


def _resolve_device(device_str: str):
    """Resolve "default" to cuda/mps/cpu; fail fast on an explicitly unavailable device."""
    import torch

    if device_str == "default":
        if torch.cuda.is_available():
            return torch.device("cuda")
        if torch.backends.mps.is_available():
            return torch.device("mps")
        return torch.device("cpu")
    device = torch.device(device_str)
    if device.type == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("Requested device 'cuda' is not available on this machine.")
    if device.type == "mps" and not torch.backends.mps.is_available():
        raise RuntimeError("Requested device 'mps' is not available on this machine.")
    return device


def _save_ply_atomic(target: Path, save_fn) -> None:
    """Write via a unique sibling temp file + os.replace; remove the temp on any error."""
    fd, tmp_str = tempfile.mkstemp(dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp")
    os.close(fd)
    tmp = Path(tmp_str)
    try:
        save_fn(tmp)
        os.replace(tmp, target)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def predict_single(input_path: Path, output_ply: Path, checkpoint_path: Path, device_str: str) -> None:
    t0 = time.monotonic()
    # Fail fast on bad inputs before importing torch/sharp, creating dirs, or loading weights.
    if not input_path.is_file():
        raise FileNotFoundError(f"Input image not found: {input_path}")
    if not checkpoint_path.is_file():
        raise FileNotFoundError(f"Checkpoint not found: {checkpoint_path}")
    if output_ply.is_dir():
        raise IsADirectoryError(f"Output path is an existing directory: {output_ply}")

    device = _resolve_device(device_str)
    output_ply.parent.mkdir(parents=True, exist_ok=True)

    # Lazy heavy imports keep this module importable (and testable) without torch/sharp.
    import torch
    import torch.nn.functional as F

    from sharp.models import PredictorParams, create_predictor
    from sharp.utils import io
    from sharp.utils.gaussians import save_ply, unproject_gaussians

    with torch.no_grad():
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

        print(f"[SHARP] Saving PLY: {output_ply.name}", flush=True)
        _save_ply_atomic(
            output_ply,
            lambda tmp: save_ply(gaussians, f_px, (height, width), tmp),
        )
        elapsed = time.monotonic() - t0
        print(f"[SHARP] Done in {elapsed:.1f}s ({output_ply.stat().st_size / (1024*1024):.1f} MB)", flush=True)


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", required=True, type=Path)
    ap.add_argument("-o", "--output", required=True, type=Path)
    ap.add_argument("-c", "--checkpoint", required=True, type=Path)
    ap.add_argument("--device", default="default")
    return ap


def main() -> int:
    args = _build_parser().parse_args()
    predict_single(args.input, args.output, args.checkpoint, args.device)
    return 0


if __name__ == "__main__":
    sys.exit(main())
