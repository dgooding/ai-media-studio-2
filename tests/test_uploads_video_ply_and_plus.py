"""Comprehensive regression tests for video upload, HEIC, ASCII/BE/LE PLY, SPZ clean, 360° room, and + buttons."""

from __future__ import annotations

import io
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import backend
from studio_core.config import find_ffmpeg_bin
from studio_core.room360 import (
    _PANORAMA_FACES,
    check_room360_runtime,
    equirect_to_cubemap,
    extract_sharp_keyframes,
    build_panorama_colmap,
)
from studio_core.splat_post import (
    encode_spz,
    read_ply_gaussians,
    render_splat_preview_png,
    validate_splat_file,
    write_ply_gaussians,
)


def _make_ascii_ply(path: Path, count: int = 40) -> Path:
    lines = [
        "ply",
        "format ascii 1.0",
        f"element vertex {count}",
        "property float x",
        "property float y",
        "property float z",
        "property float red",
        "property float green",
        "property float blue",
        "end_header",
    ]
    for i in range(count):
        x = (i % 8) * 0.2 - 0.8
        y = 0.5 if i < 32 else -0.5
        z = (i // 8) * 0.2 - 0.5
        lines.append(f"{x:.4f} {y:.4f} {z:.4f} 0.8 0.4 0.2")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


def _make_binary_ply(path: Path, count: int = 50, n_floaters: int = 5) -> Path:
    positions = []
    dc = []
    opacities = []
    scales = []
    rotations = []
    for i in range(count):
        positions.append((((i % 10) - 5) * 0.2, 1.2, ((i // 10) - 2) * 0.2))
        dc.append((0.3, 0.2, 0.1))
        opacities.append(2.5)
        scales.append((-3.2, -3.2, -3.2))
        rotations.append((1.0, 0.0, 0.0, 0.0))
    for j in range(n_floaters):
        positions.append((0.1 * j, -1.5, 0.2 * j))
        dc.append((0.0, 0.0, 0.0))
        opacities.append(-6.0)
        scales.append((2.0, -5.0, -5.0))
        rotations.append((1.0, 0.0, 0.0, 0.0))
    return write_ply_gaussians(path, {
        "count": len(positions),
        "sh_degree": 0,
        "positions": positions,
        "dc": dc,
        "opacities": opacities,
        "scales": scales,
        "rotations": rotations,
        "sh_rest": [],
    })


def _make_test_video(path: Path, duration: float = 1.5, fps: int = 24, size: str = "320x240") -> Path:
    ffmpeg = find_ffmpeg_bin()
    subprocess.run(
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"testsrc=duration={duration}:size={size}:rate={fps}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return path


class TestUploadsVideoPlyAndPlus(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(backend.app, base_url="http://127.0.0.1:7860")

    def test_head_requests_on_static_routes(self) -> None:
        for route in ("/", "/styles.css", "/app.js", "/theme.js", "/splat_viewer.js", "/splat_sort_worker.js", "/tooltips.js", "/favicon.ico"):
            r = self.client.head(route)
            self.assertEqual(r.status_code, 200, f"HEAD {route} returned {r.status_code}")

    def test_heic_upload_and_conversion(self) -> None:
        sips = shutil.which("sips") or "/usr/bin/sips"
        if not Path(sips).is_file():
            self.skipTest("sips not available")
        created: list[Path] = []
        try:
            with tempfile.TemporaryDirectory() as td:
                src_png = Path(td) / "src.png"
                dst_heic = Path(td) / "photo.heic"
                Image.new("RGB", (64, 48), (40, 120, 220)).save(src_png, format="PNG")
                r = subprocess.run([sips, "-s", "format", "heic", str(src_png), "--out", str(dst_heic)], capture_output=True, text=True)
                if r.returncode != 0 or not dst_heic.is_file():
                    self.skipTest("sips could not encode HEIC on this system")
                resp = self.client.post("/api/upload", files={"file": ("photo.heic", dst_heic.read_bytes(), "image/heic")})
                self.assertEqual(resp.status_code, 200, resp.text)
                data = resp.json()
                self.assertEqual(data["width"], 64)
                self.assertEqual(data["height"], 48)
                self.assertTrue(data["filename"].endswith(".png"))
                created.append(Path(data["path"]))
        finally:
            for p in created:
                p.unlink(missing_ok=True)

    def test_video_upload_mp4_mov_and_invalid(self) -> None:
        bad = self.client.post("/api/upload/video", files={"file": ("bad.mp4", b"not a video", "video/mp4")})
        self.assertEqual(bad.status_code, 400)

        created_paths: list[Path] = []
        created_ids: list[str] = []
        try:
            with tempfile.TemporaryDirectory() as td:
                for ext in (".mp4", ".mov"):
                    vp = _make_test_video(Path(td) / f"clip{ext}", duration=1.0, fps=24)
                    resp = self.client.post(
                        "/api/upload/video?import_to_library=true",
                        files={"file": (f"clip{ext}", vp.read_bytes(), "video/mp4")},
                    )
                    self.assertEqual(resp.status_code, 200, resp.text)
                    data = resp.json()
                    self.assertEqual(data["width"], 320)
                    self.assertEqual(data["height"], 240)
                    self.assertGreater(data["duration_sec"], 0.5)
                    self.assertTrue(Path(data["first_frame_path"]).is_file())
                    self.assertTrue(Path(data["last_frame_path"]).is_file())
                    self.assertIsNotNone(data["history_item"])
                    created_paths.extend([
                        Path(data["video_path"]),
                        Path(data["first_frame_path"]),
                        Path(data["last_frame_path"]),
                        Path(data["history_item"]["output_path"]),
                    ])
                    created_ids.append(data["history_item"]["id"])
        finally:
            for hid in created_ids:
                self.client.delete(f"/api/history/{hid}")
            for p in created_paths:
                p.unlink(missing_ok=True)

    def test_ascii_ply_import_preview_and_spz_clean(self) -> None:
        created_ids: list[str] = []
        created_paths: list[Path] = []
        try:
            with tempfile.TemporaryDirectory() as td:
                # 1. ASCII PLY with float [0..1] RGB -> normalized to binary LE + preview PNG
                ascii_ply = _make_ascii_ply(Path(td) / "cloud_ascii.ply", count=40)
                val = validate_splat_file(ascii_ply)
                self.assertEqual(val["ply_encoding"], "ascii")
                self.assertEqual(val["gaussian_count"], 40)

                imp = self.client.post(
                    "/api/world/import-splat",
                    files={"file": ("cloud_ascii.ply", ascii_ply.read_bytes(), "application/octet-stream")},
                )
                self.assertEqual(imp.status_code, 200, imp.text)
                item = imp.json()
                created_ids.append(item["id"])
                created_paths.append(Path(item["output_path"]))
                self.assertTrue(item.get("source_url", "").endswith("_preview.png"))
                self.assertTrue(Path(item["source_image"]).is_file())
                created_paths.append(Path(item["source_image"]))

                # Verify normalized output is binary_little_endian
                norm_val = validate_splat_file(Path(item["output_path"]))
                self.assertEqual(norm_val["ply_encoding"], "binary_little_endian")

                # 2. SPZ import + /api/world/clean directly on .spz
                bin_ply = _make_binary_ply(Path(td) / "room.ply", count=60, n_floaters=8)
                spz_path = Path(td) / "room.spz"
                encode_spz(bin_ply, spz_path)
                spz_imp = self.client.post(
                    "/api/world/import-splat",
                    files={"file": ("room.spz", spz_path.read_bytes(), "application/octet-stream")},
                )
                self.assertEqual(spz_imp.status_code, 200, spz_imp.text)
                s_item = spz_imp.json()
                created_ids.append(s_item["id"])
                s_out = Path(s_item["output_path"])
                created_paths.extend([s_out, s_out.with_suffix(".ply"), s_out.with_suffix(".meta.json")])
                if s_item.get("source_image"):
                    created_paths.append(Path(s_item["source_image"]))

                cl = self.client.post("/api/world/clean", json={"splat_path": s_item["output_url"]})
                self.assertEqual(cl.status_code, 200, cl.text)
                cl_data = cl.json()
                for key in ("output_url", "meta_url", "ply_url", "spz_url"):
                    url = cl_data.get(key) or ""
                    if url.startswith("/outputs/"):
                        created_paths.append(backend.OUTPUTS_DIR / url.removeprefix("/outputs/"))
                self.assertGreaterEqual(cl_data["removed_floaters"], 8)
                self.assertTrue(cl_data["output_url"].endswith(".spz"))

                # 3. Preview helper direct test
                prev_out = Path(td) / "direct_prev.png"
                render_splat_preview_png(bin_ply, prev_out)
                self.assertTrue(prev_out.is_file())
                self.assertGreater(prev_out.stat().st_size, 500)
        finally:
            for hid in created_ids:
                self.client.delete(f"/api/history/{hid}")
            for p in created_paths:
                p.unlink(missing_ok=True)

    def test_import_media_unified_endpoint(self) -> None:
        created_ids: list[str] = []
        created_paths: list[Path] = []
        try:
            buf = io.BytesIO()
            Image.new("RGB", (32, 32), (10, 200, 120)).save(buf, format="PNG")
            r_img = self.client.post("/api/import/media", files={"file": ("sample.png", buf.getvalue(), "image/png")})
            self.assertEqual(r_img.status_code, 200, r_img.text)
            d_img = r_img.json()
            self.assertEqual(d_img["media_type"], "image")
            created_ids.append(d_img["item"]["id"])
            created_paths.append(Path(d_img["item"]["output_path"]))
            if d_img.get("upload", {}).get("path"):
                created_paths.append(Path(d_img["upload"]["path"]))
        finally:
            for hid in created_ids:
                self.client.delete(f"/api/history/{hid}")
            for p in created_paths:
                p.unlink(missing_ok=True)

    def test_short_video_keyframe_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vp = _make_test_video(Path(td) / "short.mp4", duration=1.0, fps=24)
            out_dir = Path(td) / "frames"
            views = extract_sharp_keyframes(vp, out_dir, target_frames=10, ffmpeg_bin=find_ffmpeg_bin())
            self.assertGreaterEqual(len(views), 6)

    def test_panorama_right_handed_cubemap_and_colmap(self) -> None:
        for name, d, r, u in _PANORAMA_FACES:
            # r x u should equal d (det([r, u, d]) == +1)
            cx = r[1] * u[2] - r[2] * u[1]
            cy = r[2] * u[0] - r[0] * u[2]
            cz = r[0] * u[1] - r[1] * u[0]
            dot = cx * d[0] + cy * d[1] + cz * d[2]
            self.assertAlmostEqual(dot, 1.0, places=5, msg=f"Face {name} is not right-handed")

        rt = check_room360_runtime(backend.STUDIO_HOME)
        if not rt["installed"]:
            self.skipTest("room360 engine not installed")

        with tempfile.TemporaryDirectory() as td:
            pano = Path(td) / "pano.png"
            Image.new("RGB", (512, 256), (90, 120, 160)).save(pano, format="PNG")
            work = Path(td) / "work"
            faces = equirect_to_cubemap(pano, work / "images", face_size=128)
            self.assertEqual(len(faces), 6)
            build_panorama_colmap(work, faces, rt["sfm_python"], face_size=128)
            self.assertTrue((work / "sparse" / "0" / "cameras.bin").is_file())
            self.assertTrue((work / "sparse" / "0" / "images.bin").is_file())
            self.assertTrue((work / "sparse" / "0" / "points3D.bin").is_file())

    def test_room360_emit_uses_valid_payload_dict(self) -> None:
        src = Path(backend.STUDIO_HOME / "studio_core" / "runner.py").read_text(encoding="utf-8")
        self.assertNotIn('JOB_MANAGER._emit(job_id, "Preparing room views…", 5.0)', src)
        self.assertIn('JOB_MANAGER._emit(job_id, "progress", {"progress": 5,', src)

    def test_ui_plus_buttons_and_gallery_3d_filter_present(self) -> None:
        html = (backend.STUDIO_HOME / "web" / "index.html").read_text(encoding="utf-8")
        js = (backend.STUDIO_HOME / "web" / "app.js").read_text(encoding="utf-8")
        for eid in (
            "easy-plus-btn", "img-plus-btn", "vid-plus-btn", "vid-uploaded-video-card",
            "gallery-import-btn", "smp-pic-plus-btn", "smp-import-btn",
        ):
            self.assertIn(f'id="{eid}"', html)
        self.assertIn('data-type="world_3d"', html)
        self.assertIn("window.killActiveJob = killActiveJob", js)


if __name__ == "__main__":
    unittest.main()
