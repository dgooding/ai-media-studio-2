"""Pure-Python / PIL optical camera finish to strip glossy 'AI look' from generated photos.

Runs in <150ms on a 1024x1024 image with zero extra dependencies beyond Pillow.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageEnhance, ImageOps


def _build_filmic_lut() -> list[int]:
    """256-entry RGB curve: lifts dead digital black (0->4) & soft-rolls highlights (255->249)."""
    lut: list[int] = []
    for i in range(256):
        x = i / 255.0
        # Gentle shadow toe lift kills crushed synthetic blacks
        y = 0.015 + 0.962 * x
        # Soft shoulder roll-off above 0.80 kills harsh HDR clipping
        if x > 0.80:
            t = (x - 0.80) / 0.20
            y -= 0.022 * (t * t)
        lut.append(max(0, min(255, int(round(y * 255.0)))))
    return lut


def _build_vignette_mask(width: int, height: int, falloff: float = 0.075) -> Image.Image:
    """Compute a smooth low-res radial optical vignette mask and upscale bilinearly."""
    sw, sh = 96, max(48, int(round(96 * height / max(1, width))))
    data = bytearray(sw * sh)
    cx = (sw - 1) * 0.5
    cy = (sh - 1) * 0.5
    inv_rx = 1.0 / max(1.0, cx)
    inv_ry = 1.0 / max(1.0, cy)
    for y in range(sh):
        dy = (y - cy) * inv_ry
        dy2 = dy * dy
        row = y * sw
        for x in range(sw):
            dx = (x - cx) * inv_rx
            r2 = min(1.8, dx * dx + dy2)
            # Subtle cos^4-like optical falloff matching 35mm/50mm glass
            atten = max(0.86, 1.0 - falloff * (r2 * 0.65))
            data[row + x] = max(0, min(255, int(round(atten * 255.0))))
    small = Image.frombytes("L", (sw, sh), bytes(data))
    return small.resize((width, height), resample=Image.Resampling.BILINEAR)


def _apply_luminance_grain(im: Image.Image, strength: float = 1.0) -> Image.Image:
    """Blend fine monochrome film/sensor grain weighted strongest in midtones."""
    w, h = im.size
    # Generate monochrome Gaussian noise fast via Pillow C implementation
    sigma = max(2.0, min(24.0, 9.5 * strength))
    noise_l = Image.effect_noise((w, h), sigma)
    # Weight grain mask by 4 * L * (1 - L) so bright highlights stay clean & shadows stay natural
    gray = ImageOps.grayscale(im)
    weight_lut = [max(0, min(255, int(round(255.0 * min(1.0, 4.0 * (i / 255.0) * (1.0 - i / 255.0) * 0.85 + 0.12))))) for i in range(256)]
    mask = gray.point(weight_lut)

    # Center noise slightly softer around 128 via subtle blend with neutral gray
    grain_rgb = Image.merge("RGB", (noise_l, noise_l, noise_l))
    neutral = Image.new("RGB", (w, h), (128, 128, 128))
    soft_grain = Image.blend(neutral, grain_rgb, 0.36 * max(0.2, min(1.6, strength)))
    grained = ImageChops.soft_light(im, soft_grain)
    return Image.composite(grained, im, mask)


def apply_real_camera_finish(image_path: Path, strength: float = 1.0) -> dict[str, Any]:
    """Apply subtle 35mm optical calibration (filmic curve, chroma tame, luminance grain, lens vignette)."""
    p = Path(image_path)
    if not p.is_file():
        raise FileNotFoundError(f"Image not found: {p}")
    s = max(0.0, min(1.5, float(strength)))
    if s <= 0.0:
        return {"applied": False, "strength": 0.0}

    with Image.open(p) as raw:
        # Capture ICC before exif_transpose: the transposed copy drops info keys.
        icc_profile = raw.info.get("icc_profile")
        oriented = ImageOps.exif_transpose(raw)

        # Alpha lives in RGBA/LA/PA bands, or in a palette PNG's tRNS chunk.
        has_alpha = oriented.mode in ("RGBA", "LA", "PA") or (
            oriented.mode == "P" and "transparency" in oriented.info
        )
        alpha = None
        if has_alpha:
            oriented = oriented.convert("RGBA")
            alpha = oriented.split()[-1]
        im = oriented.convert("RGB")
        w, h = im.size

        # 1. Neutralize oversaturated AI midtones into Leica/Portra documentary color science
        chroma_factor = 1.0 - (0.09 * min(1.2, s))
        im = ImageEnhance.Color(im).enhance(chroma_factor)

        # 2. Filmic tone curve (lift dead black, roll off harsh digital highlights)
        lut = _build_filmic_lut()
        curved = im.point(lut * 3)
        im = Image.blend(im, curved, min(1.0, s))

        # 3. Subtle radial optical micro-vignette
        vig = _build_vignette_mask(w, h, falloff=0.075 * min(1.2, s))
        vig_rgb = Image.merge("RGB", (vig, vig, vig))
        im = ImageChops.multiply(im, vig_rgb)

        # 4. Luminance-weighted fine organic sensor/film grain
        im = _apply_luminance_grain(im, strength=s)

    suffix = p.suffix.lower()
    if suffix == ".png":
        fmt = "PNG"
    elif suffix in (".jpg", ".jpeg"):
        fmt = "JPEG"
    elif suffix in (".webp",):
        fmt = "WEBP"
    elif suffix in (".tif", ".tiff"):
        fmt = "TIFF"
    elif suffix == ".bmp":
        fmt = "BMP"
    else:
        raise ValueError(f"Unsupported image extension for photo finish: {p.suffix!r}")

    # Re-attach alpha ONLY for alpha-capable formats; JPEG/BMP must stay RGB.
    if alpha is not None and suffix in (".png", ".webp", ".tif", ".tiff"):
        im.putalpha(alpha)

    save_kwargs: dict[str, Any] = {}
    if fmt == "JPEG":
        save_kwargs["quality"] = 95
    if icc_profile is not None:
        save_kwargs["icc_profile"] = icc_profile

    # Atomic write: encode to a sibling temp file, then os.replace over the
    # original. On any failure the temp file is removed so the original bytes
    # stay intact.
    tmp = p.with_name(p.name + ".tmp")
    try:
        im.save(tmp, format=fmt, **save_kwargs)
        os.replace(tmp, p)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise

    return {"applied": True, "strength": round(s, 2), "width": w, "height": h}
