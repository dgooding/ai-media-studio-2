"""100% Local Apple Silicon 360° Room Reconstruction (Video / Multi-Photo -> SfM -> Metal Brush)."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageFilter, ImageStat


def _find_brush_binary(studio_home: Path) -> Path | None:
    candidates = [
        studio_home / "engines" / "room360" / "bin" / "brush",
        studio_home / "engines" / "room360" / "bin" / "brush_app",
    ]
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return c
    which = shutil.which("brush") or shutil.which("brush_app")
    return Path(which) if which else None


def _find_sfm_python(studio_home: Path) -> Path | None:
    cand = studio_home / "engines" / "room360" / ".venv" / "bin" / "python"
    if cand.is_file() and os.access(cand, os.X_OK):
        return cand
    return None


def check_room360_runtime(studio_home: Path) -> dict[str, Any]:
    """Report whether the optional local Apple Metal 360° room engine is installed."""
    brush_bin = _find_brush_binary(studio_home)
    sfm_py = _find_sfm_python(studio_home)
    colmap_bin = shutil.which("colmap")
    sfm_ready = bool(sfm_py or colmap_bin)
    installed = bool(brush_bin and sfm_ready)
    missing: list[str] = []
    if not brush_bin:
        missing.append("brush (Metal 3DGS)")
    if not sfm_ready:
        missing.append("pycolmap/colmap (SfM poses)")
    return {
        "installed": installed,
        "brush_path": str(brush_bin) if brush_bin else None,
        "sfm_python": str(sfm_py) if sfm_py else None,
        "colmap_path": colmap_bin,
        "detail": "Ready (Apple Metal Brush + SfM)" if installed else f"Missing: {', '.join(missing)}",
    }


def score_image_sharpness(img_path: Path) -> float:
    """Fast edge-variance sharpness score using PIL (zero NumPy required)."""
    try:
        with Image.open(img_path) as im:
            gray = im.convert("L")
            gray.thumbnail((480, 480))
            edges = gray.filter(ImageFilter.FIND_EDGES)
            stat = ImageStat.Stat(edges)
            return float(stat.var[0]) if stat.var else 0.0
    except Exception:
        return 0.0


def extract_sharp_keyframes(
    video_path: Path,
    out_images_dir: Path,
    *,
    target_frames: int = 60,
    ffmpeg_bin: str = "ffmpeg",
    log_cb: Callable[[str], None] | None = None,
) -> list[Path]:
    """Extract candidate frames from a walkthrough video and keep the sharpest evenly-spaced keyframes."""
    out_images_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = out_images_dir.parent / "_raw_frames"
    raw_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video_path),
        "-vf",
        "fps=2.5,scale='min(1600,iw)':-2",
        "-q:v",
        "2",
        str(raw_dir / "frame_%05d.jpg"),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg keyframe extraction failed: {(res.stderr or '').strip()[:240]}")

    candidates = sorted(raw_dir.glob("frame_*.jpg"))
    if len(candidates) < 6:
        raise ValueError(f"Video yielded only {len(candidates)} frames; need at least 6 frames for 360° reconstruction.")

    target = max(6, min(int(target_frames), len(candidates)))
    # Partition timeline into `target` buckets and pick the sharpest frame in each bucket
    selected: list[Path] = []
    bucket_size = len(candidates) / float(target)
    for b in range(target):
        lo = int(b * bucket_size)
        hi = max(lo + 1, int((b + 1) * bucket_size))
        group = candidates[lo:hi]
        best = max(group, key=score_image_sharpness)
        dst = out_images_dir / f"view_{b:04d}.jpg"
        shutil.copy2(best, dst)
        selected.append(dst)

    shutil.rmtree(raw_dir, ignore_errors=True)
    if log_cb:
        log_cb(f"Selected {len(selected)} sharpest keyframes from {len(candidates)} video frames.")
    return selected


def prepare_photo_set(photo_paths: list[Path], out_images_dir: Path) -> list[Path]:
    """Copy/normalize 6-120 room photos into out_images_dir for SfM + Brush."""
    out_images_dir.mkdir(parents=True, exist_ok=True)
    kept: list[Path] = []
    for idx, src in enumerate(photo_paths[:120]):
        p = Path(src)
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
            continue
        dst = out_images_dir / f"view_{idx:04d}.jpg"
        try:
            with Image.open(p) as im:
                rgb = im.convert("RGB")
                rgb.thumbnail((1600, 1600))
                rgb.save(dst, format="JPEG", quality=92)
            kept.append(dst)
        except Exception:
            continue
    if len(kept) < 6:
        raise ValueError(f"Need at least 6 valid room photos (got {len(kept)}).")
    return kept


def build_sfm_script() -> str:
    """Inline Python helper executed inside engines/room360/.venv using pycolmap."""
    return (
        "import pathlib, sys, pycolmap\n"
        "work = pathlib.Path(sys.argv[1])\n"
        "img_dir = work / 'images'\n"
        "db_path = work / 'database.db'\n"
        "sparse_dir = work / 'sparse'\n"
        "sparse_dir.mkdir(parents=True, exist_ok=True)\n"
        "print('Extracting SIFT features...', flush=True)\n"
        "pycolmap.extract_features(db_path, img_dir)\n"
        "print('Matching multi-view features...', flush=True)\n"
        "n_imgs = len(list(img_dir.glob('*.jpg')))\n"
        "if n_imgs <= 45:\n"
        "    pycolmap.match_exhaustive(db_path)\n"
        "else:\n"
        "    pycolmap.match_sequential(db_path)\n"
        "print('Solving 360 camera poses (SfM)...', flush=True)\n"
        "maps = pycolmap.incremental_mapping(db_path, img_dir, sparse_dir)\n"
        "if not maps:\n"
        "    raise SystemExit('SfM could not align cameras. Capture with slower motion and more overlap.')\n"
        "best_id = max(maps, key=lambda k: maps[k].num_reg_images())\n"
        "best = maps[best_id]\n"
        "out0 = sparse_dir / '0'\n"
        "out0.mkdir(parents=True, exist_ok=True)\n"
        "best.write(out0)\n"
        "print(f'Aligned {best.num_reg_images()} views, {best.num_points3D()} 3D points.', flush=True)\n"
    )
