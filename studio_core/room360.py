"""100% Local Apple Silicon 360° Room Reconstruction (Video / Multi-Photo -> SfM -> Metal Brush).

Also supports synthesizing an enclosed 3D room from a single 360° equirectangular
panorama by projecting it onto a cubemap, assigning each face a globally-aligned
camera pose on a shared cube, and training a Gaussian Splat on Apple Metal.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageFilter, ImageOps, ImageStat

from .config import find_ffmpeg_bin

# Radius of the synthetic camera cube. Absolute scale is arbitrary; all faces share
# one origin so the reconstruction is globally aligned by construction.
_PANORAMA_RADIUS = 5.0

# Right-handed cubemap camera axes: (face filename, forward d, right r, down u_down)
# with r x u_down = d (det = +1). Camera sits near origin looking outward so all
# 6 faces tile the full sphere into an enclosed, zero-void room.
_PANORAMA_FACES: list[tuple[str, tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = [
    ("face_nz.jpg", (0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, -1.0, 0.0)),
    ("face_pz.jpg", (0.0, 0.0, 1.0), (-1.0, 0.0, 0.0), (0.0, -1.0, 0.0)),
    ("face_px.jpg", (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0)),
    ("face_nx.jpg", (-1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, -1.0, 0.0)),
    ("face_py.jpg", (0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, -1.0)),
    ("face_ny.jpg", (0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
]

# Brush 0.3.0 probes image dimensions with read_exact() on a 16387-byte buffer
# (brush-dataset get_image_data). Any image file smaller than that dies with
# UnexpectedEof ("early eof") before training starts. Pad small JPEGs past the
# probe size with trailing NULs after the EOI marker — decoders stop at EOI and
# ignore trailing bytes, so the image itself is unchanged.
_BRUSH_MIN_IMAGE_BYTES = 32768


def _pad_image_file_for_brush(path: Path) -> None:
    try:
        size = path.stat().st_size
    except OSError:
        return
    if size < _BRUSH_MIN_IMAGE_BYTES:
        with open(path, "ab") as fh:
            fh.write(b"\x00" * (_BRUSH_MIN_IMAGE_BYTES - size))


def load_image_rgb_any(path: Path) -> Image.Image:
    """Open any photo (including macOS .heic/.heif) as an EXIF-oriented RGB PIL Image."""
    p = Path(path)
    try:
        with Image.open(p) as im:
            return ImageOps.exif_transpose(im).convert("RGB")
    except Exception as pil_err:
        tmp_dir = Path(tempfile.mkdtemp(prefix="studio_img_"))
        tmp_png = tmp_dir / "conv.png"
        try:
            sips = shutil.which("sips") or "/usr/bin/sips"
            if Path(sips).is_file():
                r = subprocess.run(
                    [sips, "-s", "format", "png", str(p), "--out", str(tmp_png)],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if r.returncode == 0 and tmp_png.is_file():
                    with Image.open(tmp_png) as im2:
                        return ImageOps.exif_transpose(im2).convert("RGB")
            try:
                ffmpeg = find_ffmpeg_bin()
            except Exception:
                ffmpeg = shutil.which("ffmpeg")
            if ffmpeg:
                r2 = subprocess.run(
                    [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(p), "-frames:v", "1", str(tmp_png)],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if r2.returncode == 0 and tmp_png.is_file():
                    with Image.open(tmp_png) as im3:
                        return im3.convert("RGB")
            raise ValueError(f"Unsupported or unreadable image '{p.name}': {pil_err}") from pil_err
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def _normalize(v: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = v
    n = math.sqrt(x * x + y * y + z * z) or 1.0
    return (x / n, y / n, z / n)


def _quat_from_two_vectors(v_from: tuple[float, float, float], v_to: tuple[float, float, float]) -> tuple[float, float, float, float]:
    """Minimal unit quaternion rotating v_from onto v_to (pure stdlib)."""
    ax, ay, az = _normalize(v_from)
    bx, by, bz = _normalize(v_to)
    dot = ax * bx + ay * by + az * bz
    if dot > 0.99999:
        return (1.0, 0.0, 0.0, 0.0)
    if dot < -0.99999:
        return (0.0, 1.0, 0.0, 0.0)
    cx = ay * bz - az * by
    cy = az * bx - ax * bz
    cz = ax * by - ay * bx
    w = 1.0 + dot
    n = math.sqrt(w * w + cx * cx + cy * cy + cz * cz) or 1.0
    return (w / n, cx / n, cy / n, cz / n)


def _equirect_sample(im: Image.Image, u: float, v: float) -> tuple[int, int, int]:
    """Bilinear-sample an equirect image at normalized (u in [0,1] longitude, v in [0,1] latitude, v=0 top)."""
    W, H = im.size
    x = u * (W - 1)
    y = v * (H - 1)
    x0 = int(math.floor(x))
    y0 = int(math.floor(y))
    x1 = min(x0 + 1, W - 1)
    y1 = min(y0 + 1, H - 1)
    dx = x - x0
    dy = y - y0
    px = im.load()

    def lerp(ca: tuple[int, int, int], cb: tuple[int, int, int], t: float) -> tuple[int, int, int]:
        return tuple(int(round(ca[k] + (cb[k] - ca[k]) * t)) for k in range(3))

    top = lerp(px[x0, y0], px[x1, y0], dx)
    bottom = lerp(px[x0, y1], px[x1, y1], dx)
    return lerp(top, bottom, dy)


def equirect_to_cubemap(image_path: Path, out_dir: Path, face_size: int = 512) -> list[dict[str, Any]]:
    """Split an equirectangular panorama into 6 right-handed cubemap faces (+X,-X,+Z,-Z,+Y,-Y).

    Each face is rendered as seen from the origin looking outward along `direction`
    with image +X along `right` and image +Y along `down` (det([r, u_down, d]) = +1).
    """
    src = Path(image_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    im = load_image_rgb_any(src)
    _w, _h = im.size
    if _h <= 0 or not (1.9 <= (_w / _h) <= 2.1):
        raise ValueError(
            f"Panorama must be equirectangular (~2:1 aspect); got {_w}x{_h}. "
            "Export a 360° photo (e.g. iPhone Pano) and try again."
        )
    faces: list[dict[str, Any]] = []
    try:
        import numpy as np  # type: ignore

        arr = np.asarray(im, dtype=np.float32)
        H, W = arr.shape[:2]
        half = (face_size - 1) / 2.0
        coords = (np.arange(face_size, dtype=np.float32) - half) / max(1.0, half)
        ss, tt = np.meshgrid(coords, coords)
        for name, d, r, u in _PANORAMA_FACES:
            d = _normalize(d)
            r = _normalize(r)
            u = _normalize(u)
            vx = d[0] + ss * r[0] + tt * u[0]
            vy = d[1] + ss * r[1] + tt * u[1]
            vz = d[2] + ss * r[2] + tt * u[2]
            nrm = np.sqrt(vx * vx + vy * vy + vz * vz)
            nrm = np.where(nrm < 1e-8, 1.0, nrm)
            vx /= nrm; vy /= nrm; vz /= nrm
            lon = np.arctan2(vx, vz)
            lat = np.arcsin(np.clip(vy, -1.0, 1.0))
            u_lon = (lon + math.pi) / (2.0 * math.pi)
            v_lat = (math.pi / 2.0 - lat) / math.pi
            x = np.clip(u_lon * (W - 1), 0.0, W - 1.0)
            y = np.clip(v_lat * (H - 1), 0.0, H - 1.0)
            x0 = np.floor(x).astype(np.int32)
            y0 = np.floor(y).astype(np.int32)
            x1 = np.minimum(x0 + 1, W - 1)
            y1 = np.minimum(y0 + 1, H - 1)
            dx = (x - x0)[..., None]
            dy = (y - y0)[..., None]
            top = arr[y0, x0] * (1.0 - dx) + arr[y0, x1] * dx
            bot = arr[y1, x0] * (1.0 - dx) + arr[y1, x1] * dx
            rgb = np.clip(np.rint(top * (1.0 - dy) + bot * dy), 0, 255).astype(np.uint8)
            path = out_dir / name
            Image.fromarray(rgb, mode="RGB").save(path, format="JPEG", quality=92)
            _pad_image_file_for_brush(path)
            faces.append({"name": name, "path": str(path), "direction": d, "right": r, "down": u})
        return faces
    except ImportError:
        pass

    for name, d, r, u in _PANORAMA_FACES:
        d = _normalize(d)
        r = _normalize(r)
        u = _normalize(u)
        face = Image.new("RGB", (face_size, face_size))
        fpx = face.load()
        half = (face_size - 1) / 2.0
        for j in range(face_size):
            t = (j - half) / max(1.0, half)
            for i in range(face_size):
                s = (i - half) / max(1.0, half)
                vx = d[0] + s * r[0] + t * u[0]
                vy = d[1] + s * r[1] + t * u[1]
                vz = d[2] + s * r[2] + t * u[2]
                nrm = math.sqrt(vx * vx + vy * vy + vz * vz) or 1.0
                vx, vy, vz = vx / nrm, vy / nrm, vz / nrm
                lon = math.atan2(vx, vz)
                lat = math.asin(max(-1.0, min(1.0, vy)))
                u_lon = (lon + math.pi) / (2.0 * math.pi)
                v_lat = (math.pi / 2.0 - lat) / math.pi
                fpx[i, j] = _equirect_sample(im, u_lon, v_lat)
        path = out_dir / name
        face.save(path, format="JPEG", quality=92)
        _pad_image_file_for_brush(path)
        faces.append({"name": name, "path": str(path), "direction": d, "right": r, "down": u})
    return faces


def _panorama_colmap_script() -> str:
    """Inline Python (run in the room360 SfM venv with pycolmap) that writes a
    right-handed colmap sparse/0 reconstruction + seeded sphere points3D."""
    return (
        "import json, math, sys\n"
        "from pathlib import Path\n"
        "import numpy as np\n"
        "from PIL import Image\n"
        "import pycolmap\n"
        "work = Path(sys.argv[1])\n"
        "radius = float(sys.argv[2])\n"
        "faces = json.loads(sys.argv[3])\n"
        "face_size = int(sys.argv[4])\n"
        "sparse_dir = work / 'sparse' / '0'\n"
        "sparse_dir.mkdir(parents=True, exist_ok=True)\n"
        "rec = pycolmap.Reconstruction()\n"
        "cam = pycolmap.Camera.create_from_model_name(1, 'PINHOLE', float(face_size) / 2.0, face_size, face_size)\n"
        "rec.add_camera_with_trivial_rig(cam)\n"
        "for idx, f in enumerate(faces, start=1):\n"
        "    d = np.array(f['direction'], dtype=np.float64)\n"
        "    r = np.array(f['right'], dtype=np.float64)\n"
        "    u = np.array(f['down'], dtype=np.float64)\n"
        "    R = np.stack([r, u, d], axis=0)\n"
        "    if np.linalg.det(R) < 0:\n"
        "        raise RuntimeError(f'Left-handed rotation for {f[\"name\"]}')\n"
        "    # Small baseline offset behind origin gives valid multi-view ray intersections\n"
        "    C = -0.15 * d\n"
        "    t = -R @ C\n"
        "    im = pycolmap.Image()\n"
        "    im.image_id = idx\n"
        "    im.name = f['name']\n"
        "    im.camera_id = 1\n"
        "    rig = pycolmap.Rigid3d(pycolmap.Rotation3d(R), t)\n"
        "    rec.add_image_with_trivial_frame(im, rig)\n"
        "    # Seed ~256 colored 3D points per cubemap face on the sphere of radius `radius`\n"
        "    img_path = work / 'images' / f['name']\n"
        "    if img_path.is_file():\n"
        "        arr = np.asarray(Image.open(img_path).convert('RGB'), dtype=np.uint8)\n"
        "        grid = np.linspace(-0.92, 0.92, 16)\n"
        "        for sy in grid:\n"
        "            for sx in grid:\n"
        "                ray = d + sx * r + sy * u\n"
        "                ray = ray / (np.linalg.norm(ray) or 1.0)\n"
        "                xyz = ray * radius\n"
        "                px = int(max(0, min(face_size - 1, round((sx + 1.0) * 0.5 * (face_size - 1)))))\n"
        "                py = int(max(0, min(face_size - 1, round((sy + 1.0) * 0.5 * (face_size - 1)))))\n"
        "                rgb = arr[py, px].astype(np.uint8)\n"
        "                rec.add_point3D(xyz, pycolmap.Track(), rgb)\n"
        "rec.write_binary(str(sparse_dir))\n"
        "print(f'Wrote colmap sparse/0: {len(faces)} right-handed cameras, {rec.num_points3D()} 3D points.', flush=True)\n"
    )


def build_panorama_colmap(
    work_dir: Path,
    faces: list[dict[str, Any]],
    sfm_python: Path,
    radius: float = _PANORAMA_RADIUS,
    face_size: int = 512,
) -> Path:
    """Write a colmap sparse/0 for the 6 panorama face cameras using pycolmap."""
    work_dir = Path(work_dir)
    images_dir = work_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    script = _panorama_colmap_script()
    cmd = [str(sfm_python), "-c", script, str(work_dir), str(radius), json.dumps(faces), str(face_size)]
    _r = subprocess.run(cmd, capture_output=True, text=True)
    if _r.returncode != 0:
        _tail = ((_r.stderr or "") + (_r.stdout or "")).strip()[-2000:]
        raise RuntimeError(f"Panorama COLMAP pose build failed (exit {_r.returncode}): {_tail or 'no output'}")
    return work_dir


def build_panorama_room(
    image_path: str,
    *,
    room_name: str = "",
    face_size: int = 512,
    quality: str = "balanced",
    studio_home: Path | None = None,
    outputs_dir: Path | None = None,
    run_subprocess_cb: Callable[[list[str], tuple[int, int]], Any] | None = None,
    progress_cb: Callable[[str, int], None] | None = None,
) -> dict[str, Any]:
    """Synthesize an enclosed 3D room from one 360° equirectangular panorama.

    Pipeline: equirect -> 6 right-handed cubemap faces -> synthetic colmap poses
    with seeded sphere points3D -> Apple Metal Brush training -> floor leveling /
    floater pruning -> .spz compression. Returns history-style metadata.
    """
    from .splat_post import condition_room_splat, encode_spz

    studio_home = Path(studio_home or Path.cwd())
    outputs_dir = Path(outputs_dir or (studio_home / "outputs"))
    rt = check_room360_runtime(studio_home)
    if not rt["installed"]:
        raise RuntimeError(
            f"360° Room Engine not installed ({rt['detail']}). "
            "Run ./setup.sh --only room360."
        )

    src = Path(image_path)
    if not src.is_file():
        raise ValueError(f"Panorama image not found: {image_path}")

    qual_steps = {"fast": 6000, "balanced": 12000, "ultra": 20000}.get((quality or "balanced").lower(), 12000)

    item_id = uuid.uuid4().hex[:10]
    work_dir = studio_home / "tmp_room360" / f"pano_{item_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    out_ply = outputs_dir / f"panorama_{item_id}.ply"
    out_spz = outputs_dir / f"panorama_{item_id}.spz"
    cover_path = outputs_dir / f"panorama_{item_id}_cover.jpg"
    label_name = (room_name or "").strip() or f"Panorama Room ({src.stem})"

    try:
        if progress_cb:
            progress_cb("Projecting panorama onto cubemap faces…", 8)
        images_dir = work_dir / "images"
        faces = equirect_to_cubemap(src, images_dir, face_size=face_size)

        cover_src = images_dir / "face_nz.jpg"
        if cover_src.is_file():
            outputs_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cover_src, cover_path)

        if progress_cb:
            progress_cb("Building right-handed COLMAP camera poses…", 18)
        build_panorama_colmap(work_dir, faces, rt["sfm_python"], radius=_PANORAMA_RADIUS, face_size=face_size)

        brush_out_dir = work_dir / "brush_out"
        brush_out_dir.mkdir(parents=True, exist_ok=True)
        brush_cmd = [
            str(rt["brush_path"]),
            str(work_dir),
            "--total-steps",
            str(qual_steps),
            "--export-every",
            str(qual_steps),
            "--sh-degree",
            "3",
            "--export-path",
            str(brush_out_dir),
            "--export-name",
            "room.ply",
        ]
        if progress_cb:
            progress_cb(f"Training panorama room on Apple Metal ({qual_steps} steps)…", 25)
        if run_subprocess_cb is not None:
            run_subprocess_cb(brush_cmd, (25, 88))
        else:
            _br = subprocess.run(brush_cmd, capture_output=True, text=True)
            if _br.returncode != 0:
                _tail = ((_br.stderr or "") + (_br.stdout or "")).strip()[-2000:]
                raise RuntimeError(f"Brush training failed (exit {_br.returncode}): {_tail or 'no output'}")

        trained_ply = brush_out_dir / "room.ply"
        if not trained_ply.is_file():
            cands = sorted(brush_out_dir.glob("*.ply"), key=lambda p: p.stat().st_mtime, reverse=True)
            if cands:
                trained_ply = cands[0]
        if not trained_ply.is_file():
            raise RuntimeError("Brush finished without producing a .ply output.")

        if progress_cb:
            progress_cb("Leveling floor, pruning floaters & compressing .SPZ…", 92)
        cond = condition_room_splat(trained_ply, out_ply, level_floor=True, prune_floaters=True, room_mode="walk")
        spz_stats = encode_spz(out_ply, out_spz)

        return {
            "id": item_id,
            "media_type": "world_3d",
            "mode": "panorama_360",
            "engine": "brush-metal",
            "prompt": f"360° Panorama Room · {label_name}",
            "model": f"Brush Metal ({qual_steps // 1000}K)",
            "draft_preview": False,
            "width": 1600,
            "height": 900,
            "gaussian_count": int(cond.get("point_count") or 0),
            "sh_degree": int(cond.get("sh_degree", 3)),
            "room_mode": "walk",
            "source_image": str(cover_path) if cover_path.is_file() else None,
            "source_url": f"/outputs/{cover_path.name}" if cover_path.is_file() else None,
            "output_path": str(out_spz),
            "output_url": f"/outputs/{out_spz.name}",
            "ply_url": f"/outputs/{out_ply.name}",
            "spz_url": f"/outputs/{out_spz.name}",
            "meta_url": f"/outputs/{out_ply.with_suffix('.meta.json').name}",
            "compression_ratio": spz_stats.get("compression_ratio"),
            "machine": _machine_info_stub(),
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def _machine_info_stub() -> str:
    import platform as _plat

    return f"{_plat.machine()}-{_plat.system().lower()}"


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
    # The python SfM pipeline (build_panorama_colmap / pycolmap) requires sfm_python;
    # a colmap CLI alone cannot satisfy cmd[0] for that pipeline.
    sfm_ready = bool(sfm_py)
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
    ffmpeg_bin: str | None = None,
    log_cb: Callable[[str], None] | None = None,
) -> list[Path]:
    """Extract candidate frames from a walkthrough video and keep the sharpest evenly-spaced keyframes."""
    if not ffmpeg_bin:
        ffmpeg_bin = find_ffmpeg_bin()
    out_images_dir.mkdir(parents=True, exist_ok=True)
    # Unique per-call scratch directory so stale frames from prior runs never leak in.
    raw_dir = Path(tempfile.mkdtemp(prefix="room360_frames_"))
    try:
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
            # Short clips (<2.4s at 2.5 fps) can still have plenty of native frames.
            for f in candidates:
                f.unlink(missing_ok=True)
            fallback_cmd = [
                ffmpeg_bin,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(video_path),
                "-vf",
                "scale='min(1600,iw)':-2",
                "-frames:v",
                "120",
                "-q:v",
                "2",
                str(raw_dir / "frame_%05d.jpg"),
            ]
            res_fb = subprocess.run(fallback_cmd, capture_output=True, text=True, check=False)
            if res_fb.returncode != 0:
                raise RuntimeError(f"ffmpeg fallback extraction failed: {(res_fb.stderr or '').strip()[:240]}")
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

        if log_cb:
            log_cb(f"Selected {len(selected)} sharpest keyframes from {len(candidates)} video frames.")
        return selected
    finally:
        shutil.rmtree(raw_dir, ignore_errors=True)


def prepare_photo_set(photo_paths: list[Path], out_images_dir: Path) -> list[Path]:
    """Copy/normalize 6-120 room photos (including macOS HEIC/HEIF) into out_images_dir for SfM + Brush."""
    out_images_dir.mkdir(parents=True, exist_ok=True)
    kept: list[Path] = []
    allowed = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".avif", ".bmp", ".tif", ".tiff"}
    for idx, src in enumerate(photo_paths[:120]):
        p = Path(src)
        if not p.is_file():
            continue
        if p.suffix.lower() not in allowed:
            continue
        dst = out_images_dir / f"view_{idx:04d}.jpg"
        try:
            rgb = load_image_rgb_any(p)
            rgb.thumbnail((1600, 1600))
            rgb.save(dst, format="JPEG", quality=92)
            _pad_image_file_for_brush(dst)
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
