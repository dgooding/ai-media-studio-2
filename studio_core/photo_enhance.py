"""Subprocess Photo Enhance 10,000x optical mastering & neural identity/color fusion worker.

NOTE: Invoked directly by script path via `.venv-mlxgen/bin/python` (`MLXGEN_PYTHON`),
so it must ONLY import stdlib + `cv2`, `numpy`, and `PIL` (no `studio_core` package imports).
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps


PRESET_PROFILES: dict[str, dict[str, float]] = {
    "ultra_10000x": {
        "denoise_mult": 0.90,
        "wb_strength": 0.20,
        "clahe_clip": 2.1,
        "clahe_blend": 0.48,
        "contrast": 0.22,
        "mid_clarity": 0.28,
        "sharp_mult": 1.05,
        "vibrance": 0.22,
    },
    "portrait_studio": {
        "denoise_mult": 1.15,
        "wb_strength": 0.16,
        "clahe_clip": 1.6,
        "clahe_blend": 0.34,
        "contrast": 0.14,
        "mid_clarity": 0.16,
        "sharp_mult": 0.85,
        "vibrance": 0.14,
    },
    "cinematic_hdr": {
        "denoise_mult": 0.85,
        "wb_strength": 0.18,
        "clahe_clip": 2.6,
        "clahe_blend": 0.60,
        "contrast": 0.34,
        "mid_clarity": 0.34,
        "sharp_mult": 1.08,
        "vibrance": 0.28,
    },
    "restore_old": {
        "denoise_mult": 1.35,
        "wb_strength": 0.28,
        "clahe_clip": 2.3,
        "clahe_blend": 0.52,
        "contrast": 0.26,
        "mid_clarity": 0.24,
        "sharp_mult": 0.95,
        "vibrance": 0.18,
    },
    "landscape_crisp": {
        "denoise_mult": 0.70,
        "wb_strength": 0.22,
        "clahe_clip": 2.2,
        "clahe_blend": 0.50,
        "contrast": 0.24,
        "mid_clarity": 0.36,
        "sharp_mult": 1.22,
        "vibrance": 0.26,
    },
}


def emit_progress(pct: int, phase: str) -> None:
    print(json.dumps({"type": "enhance_progress", "pct": int(pct), "phase": phase}), flush=True)


def _measure_sharpness(rgb_u8: np.ndarray) -> float:
    """Measure Laplacian variance at normalized <= 1024px long edge for scale-fair comparisons."""
    h, w = rgb_u8.shape[:2]
    long_edge = max(h, w)
    sample = rgb_u8
    if long_edge > 1024:
        scale = 1024.0 / float(long_edge)
        nw = max(32, int(round(w * scale)))
        nh = max(32, int(round(h * scale)))
        sample = cv2.resize(rgb_u8, (nw, nh), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(sample, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    lap = cv2.Laplacian(gray, cv2.CV_32F, ksize=3)
    return round(float(lap.var()) * 10000.0, 2)


def _compute_target_size(src_w: int, src_h: int, scale: int, max_dim: int = 4096) -> tuple[int, int]:
    tw = max(32, src_w * scale)
    th = max(32, src_h * scale)
    long_edge = max(tw, th)
    if long_edge > max_dim:
        ratio = max_dim / float(long_edge)
        tw = max(32, int(round(tw * ratio)))
        th = max(32, int(round(th * ratio)))
    return tw, th


def _progressive_lanczos(rgb_u8: np.ndarray, out_w: int, out_h: int, scale: int) -> np.ndarray:
    h, w = rgb_u8.shape[:2]
    if w == out_w and h == out_h:
        return rgb_u8.copy()
    if scale >= 4 and max(w, h) * 2 <= max(out_w, out_h):
        mid_w = max(w, min(out_w, w * 2))
        mid_h = max(h, min(out_h, h * 2))
        step1 = cv2.resize(rgb_u8, (mid_w, mid_h), interpolation=cv2.INTER_LANCZOS4)
        # Subtle inter-stage unsharp micro-lift before second 2x step
        blur = cv2.GaussianBlur(step1, (0, 0), sigmaX=1.0)
        step1 = np.clip(step1.astype(np.float32) * 1.25 - blur.astype(np.float32) * 0.25, 0, 255).astype(np.uint8)
        return cv2.resize(step1, (out_w, out_h), interpolation=cv2.INTER_LANCZOS4)
    return cv2.resize(rgb_u8, (out_w, out_h), interpolation=cv2.INTER_LANCZOS4)


def _edge_preserving_denoise(rgb_u8: np.ndarray, denoise: float, mult: float) -> np.ndarray:
    strength = max(0.0, min(1.0, denoise)) * mult
    if strength < 0.04:
        return rgb_u8
    h, w = rgb_u8.shape[:2]
    if max(h, w) <= 1600:
        h_lum = max(1.5, min(11.0, 2.0 + strength * 6.5))
        h_col = max(1.5, min(11.0, 2.0 + strength * 7.0))
        denoised = cv2.fastNlMeansDenoisingColored(rgb_u8, None, h_lum, h_col, 7, 15)
        alpha = min(0.85, 0.35 + strength * 0.45)
        return cv2.addWeighted(denoised, alpha, rgb_u8, 1.0 - alpha, 0.0)
    sigma_color = 14.0 + strength * 28.0
    filtered = cv2.bilateralFilter(rgb_u8, d=7, sigmaColor=sigma_color, sigmaSpace=5.0)
    alpha = min(0.70, 0.25 + strength * 0.40)
    return cv2.addWeighted(filtered, alpha, rgb_u8, 1.0 - alpha, 0.0)


def _fuse_neural(
    base_u8: np.ndarray,
    neural_path: Path,
    neural_mode: str,
    blend: float,
) -> np.ndarray:
    with Image.open(neural_path) as nim:
        neural_rgb = np.array(ImageOps.exif_transpose(nim).convert("RGB"), dtype=np.uint8)
    out_h, out_w = base_u8.shape[:2]
    if neural_rgb.shape[:2] != (out_h, out_w):
        neural_rgb = cv2.resize(neural_rgb, (out_w, out_h), interpolation=cv2.INTER_LANCZOS4)

    base_f = base_u8.astype(np.float32) / 255.0
    neur_f = neural_rgb.astype(np.float32) / 255.0

    if neural_mode == "seedvr2":
        w_n = max(0.5, min(0.95, blend))
        fused = w_n * neur_f + (1.0 - w_n) * base_f
        return np.clip(np.round(fused * 255.0), 0, 255).astype(np.uint8)

    # CIE-LAB frequency-separation fusion for z-image neural re-detail:
    # Locks >= 75% original chroma + low-frequency structure while injecting crisp AI micro-detail.
    b_lab = cv2.cvtColor(base_f, cv2.COLOR_RGB2LAB)
    n_lab = cv2.cvtColor(neur_f, cv2.COLOR_RGB2LAB)

    w = max(0.0, min(1.0, blend))
    b_l, b_a, b_b = cv2.split(b_lab)
    n_l, n_a, n_b = cv2.split(n_lab)

    # Keep 75% original chroma so color & skin tones never drift
    chroma_w = 0.25 * w
    out_a = np.clip((1.0 - chroma_w) * b_a + chroma_w * n_a, -127.0, 127.0)
    out_b = np.clip((1.0 - chroma_w) * b_b + chroma_w * n_b, -127.0, 127.0)

    b_low = cv2.GaussianBlur(b_l, (0, 0), sigmaX=18.0)
    n_low = cv2.GaussianBlur(n_l, (0, 0), sigmaX=18.0)
    b_high = b_l - b_low
    n_high = n_l - n_low

    low_w = 0.30 * w
    fused_low = (1.0 - low_w) * b_low + low_w * n_low
    fused_high = (1.0 - 0.35 * w) * b_high + (0.85 * w) * n_high
    out_l = np.clip(fused_low + fused_high, 0.0, 100.0).astype(np.float32)

    fused_lab = cv2.merge([out_l, out_a.astype(np.float32), out_b.astype(np.float32)])
    fused_rgb = cv2.cvtColor(fused_lab, cv2.COLOR_LAB2RGB)
    return np.clip(np.round(fused_rgb * 255.0), 0, 255).astype(np.uint8)


def _master_tone_and_color(
    rgb_u8: np.ndarray,
    profile: dict[str, float],
    color_weight: float,
) -> np.ndarray:
    rgb_f = rgb_u8.astype(np.float32) / 255.0
    cw = float(max(0.0, min(1.0, color_weight)))

    # 1. Subtle highlight-safe gray-world white-balance blend (<= 25%)
    means = rgb_f.mean(axis=(0, 1)).astype(np.float32)
    gray_mean = float(means.mean())
    if gray_mean > 0.02 and float(means.min()) > 0.01:
        gains = np.clip(gray_mean / np.maximum(means, 1e-4), 0.85, 1.18).astype(np.float32)
        wb = np.clip(rgb_f * gains.reshape(1, 1, 3), 0.0, 1.0)
        wb_alpha = float(min(0.25, profile["wb_strength"] * (0.4 + 0.6 * cw)))
        rgb_f = ((1.0 - wb_alpha) * rgb_f + wb_alpha * wb).astype(np.float32)

    # 2. Gentle percentile dynamic-range expansion (0.4% - 99.6%)
    lum = 0.2126 * rgb_f[:, :, 0] + 0.7152 * rgb_f[:, :, 1] + 0.0722 * rgb_f[:, :, 2]
    lo_raw, hi_raw = np.percentile(lum, [0.4, 99.6])
    lo, hi = float(lo_raw), float(hi_raw)
    if hi - lo > 0.15:
        stretched = np.clip((rgb_f - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)
        stretch_alpha = float(0.28 + 0.35 * cw)
        rgb_f = ((1.0 - stretch_alpha) * rgb_f + stretch_alpha * stretched).astype(np.float32)

    # 3. CIE-LAB CLAHE + smooth filmic S-curve contrast on L
    lab = cv2.cvtColor(np.clip(rgb_f, 0.0, 1.0).astype(np.float32), cv2.COLOR_RGB2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)

    l_u8 = np.clip(np.round(l_ch * (255.0 / 100.0)), 0, 255).astype(np.uint8)
    clip_lim = max(1.1, profile["clahe_clip"] * (0.55 + 0.55 * cw))
    clahe = cv2.createCLAHE(clipLimit=clip_lim, tileGridSize=(8, 8))
    l_clahe = clahe.apply(l_u8).astype(np.float32) * np.float32(100.0 / 255.0)
    clahe_alpha = float(profile["clahe_blend"] * (0.35 + 0.65 * cw))
    l_mix = ((1.0 - clahe_alpha) * l_ch + clahe_alpha * l_clahe).astype(np.float32)

    # Filmic S-curve in normalized [0, 1] luminance
    ln = np.clip(l_mix / 100.0, 0.0, 1.0).astype(np.float32)
    c_amt = float(profile["contrast"] * (0.4 + 0.6 * cw))
    s_curve = ln - c_amt * np.sin(np.float32(2.0 * np.pi) * ln) / np.float32(2.0 * np.pi)
    ln_out = np.clip(ln + c_amt * 0.45 * (s_curve - ln), 0.0, 1.0)
    ln_pivot = np.clip(0.5 + (ln - 0.5) * (1.0 + c_amt * 0.55), 0.0, 1.0)
    l_final = np.clip((0.5 * ln_out + 0.5 * ln_pivot) * 100.0, 0.0, 100.0).astype(np.float32)

    lab_out = cv2.merge([l_final, a_ch.astype(np.float32), b_ch.astype(np.float32)])
    rgb_tone = np.clip(cv2.cvtColor(lab_out, cv2.COLOR_LAB2RGB), 0.0, 1.0).astype(np.float32)

    # 4. Adaptive filmic vibrance in HSV
    vib = float(profile["vibrance"] * (0.25 + 0.90 * cw))
    if vib > 0.01:
        hsv = cv2.cvtColor(rgb_tone, cv2.COLOR_RGB2HSV)
        h_ch, s_ch, v_ch = cv2.split(hsv)
        s_boost = np.clip(s_ch + vib * (1.0 - s_ch) * np.sqrt(np.clip(s_ch, 0.0, 1.0)), 0.0, 1.0).astype(np.float32)
        rgb_tone = np.clip(cv2.cvtColor(cv2.merge([h_ch, s_boost, v_ch]), cv2.COLOR_HSV2RGB), 0.0, 1.0).astype(np.float32)

    return np.clip(np.round(rgb_tone * 255.0), 0, 255).astype(np.uint8)


def _frequency_clarity_and_edge_sharpen(
    rgb_u8: np.ndarray,
    profile: dict[str, float],
    detail_weight: float,
) -> np.ndarray:
    dw = max(0.0, min(1.0, detail_weight))
    if dw <= 0.01:
        return rgb_u8

    rgb_f = rgb_u8.astype(np.float32) / 255.0
    lab = cv2.cvtColor(rgb_f, cv2.COLOR_RGB2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)

    # Mid-scale local contrast clarity (sigma=9)
    blur_mid = cv2.GaussianBlur(l_ch, (0, 0), sigmaX=9.0)
    l_mid = l_ch - blur_mid
    mid_gain = profile["mid_clarity"] * (0.25 + 0.95 * dw)

    # Fine-scale edge-gated micro-sharpness (sigma=1.35)
    blur_fine = cv2.GaussianBlur(l_ch, (0, 0), sigmaX=1.35)
    l_fine = l_ch - blur_fine

    gx = cv2.Sobel(l_ch / 100.0, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(l_ch / 100.0, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy)
    edge_mask = np.clip(mag * 4.5, 0.15, 1.0)
    edge_mask = cv2.GaussianBlur(edge_mask, (0, 0), sigmaX=1.2)

    fine_gain = float((0.35 + 1.15 * dw) * profile["sharp_mult"])
    l_out = np.clip(l_ch + mid_gain * l_mid + fine_gain * edge_mask * l_fine, 0.0, 100.0).astype(np.float32)

    rgb_out = np.clip(cv2.cvtColor(cv2.merge([l_out, a_ch.astype(np.float32), b_ch.astype(np.float32)]), cv2.COLOR_LAB2RGB), 0.0, 1.0)
    return np.clip(np.round(rgb_out * 255.0), 0, 255).astype(np.uint8)


def enhance_photo(args: argparse.Namespace) -> dict[str, Any]:
    profile = PRESET_PROFILES.get(args.preset, PRESET_PROFILES["ultra_10000x"])

    emit_progress(10, "Loading & analyzing source photo…")
    with Image.open(args.input) as im:
        src_rgb = np.array(ImageOps.exif_transpose(im).convert("RGB"), dtype=np.uint8)

    src_h, src_w = src_rgb.shape[:2]
    out_w, out_h = _compute_target_size(src_w, src_h, args.scale)

    emit_progress(25, f"Progressive Lanczos supersampling ({src_w}×{src_h} → {out_w}×{out_h})…")
    work = _progressive_lanczos(src_rgb, out_w, out_h, args.scale)
    # Measure baseline sharpness at identical output grid for scale-fair Before/After gain
    sharpness_before = _measure_sharpness(work)

    emit_progress(40, "Edge-preserving denoise & artifact cleanup…")
    work = _edge_preserving_denoise(work, args.denoise, profile["denoise_mult"])

    if args.neural_image and args.neural_mode != "none":
        npath = Path(args.neural_image)
        if npath.is_file():
            emit_progress(55, "Fusing AI neural micro-detail with identity & color lock…")
            work = _fuse_neural(work, npath, args.neural_mode, args.neural_blend)

    emit_progress(70, "Dynamic range, white-balance & CIE-LAB CLAHE…")
    work = _master_tone_and_color(work, profile, args.color)

    emit_progress(85, "Multi-scale frequency clarity & edge-gated sharpening…")
    work = _frequency_clarity_and_edge_sharpen(work, profile, args.detail)

    emit_progress(96, "Saving mastered PNG & computing quality metrics…")
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Atomic PNG write: unique sibling temp file + os.replace; temp removed on failure.
    fd, png_tmp_str = tempfile.mkstemp(dir=str(out_path.parent), prefix=f".{out_path.name}.", suffix=".tmp")
    os.close(fd)
    png_tmp = Path(png_tmp_str)
    try:
        Image.fromarray(work, mode="RGB").save(png_tmp, format="PNG", compress_level=6)
        os.replace(png_tmp, out_path)
    except BaseException:
        try:
            png_tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    sharpness_after = _measure_sharpness(work)
    # Blank/flat sources have a near-zero baseline; report 0.0% instead of an
    # explosive spike, and clamp normal gains to a sane [-100, 500] band.
    if sharpness_before < 1.0 and sharpness_after < 1.0:
        sharpness_gain_pct = 0.0
    else:
        sharpness_gain_pct = round(
            max(-100.0, min(500.0, ((sharpness_after - sharpness_before) / max(1.0, sharpness_before)) * 100.0)),
            1,
        )
    metrics: dict[str, Any] = {
        "src_w": src_w,
        "src_h": src_h,
        "out_w": out_w,
        "out_h": out_h,
        "sharpness_before": sharpness_before,
        "sharpness_after": sharpness_after,
        "sharpness_gain_pct": sharpness_gain_pct,
    }
    if args.metrics_json:
        metrics_path = Path(args.metrics_json)
        metrics_path.parent.mkdir(parents=True, exist_ok=True)
        fd, json_tmp_str = tempfile.mkstemp(dir=str(metrics_path.parent), prefix=f".{metrics_path.name}.", suffix=".tmp")
        json_tmp = Path(json_tmp_str)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(metrics))
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(json_tmp, metrics_path)
        except BaseException:
            try:
                json_tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    print(json.dumps({"type": "enhance_metrics", **metrics}), flush=True)
    emit_progress(100, "Enhancement complete")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Media Studio Photo Enhance 10,000x Optical Mastering Worker")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--scale", type=int, choices=[1, 2, 4], default=2)
    parser.add_argument(
        "--preset",
        choices=list(PRESET_PROFILES.keys()),
        default="ultra_10000x",
    )
    parser.add_argument("--detail", type=float, default=0.75)
    parser.add_argument("--denoise", type=float, default=0.35)
    parser.add_argument("--color", type=float, default=0.65)
    parser.add_argument("--neural-image", default="")
    parser.add_argument("--neural-mode", choices=["none", "zimage", "seedvr2"], default="none")
    parser.add_argument("--neural-blend", type=float, default=0.65)
    parser.add_argument("--metrics-json", default="")
    args = parser.parse_args()
    enhance_photo(args)


if __name__ == "__main__":
    main()
