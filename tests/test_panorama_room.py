"""Panorama Room (equirect -> cubemap) unit tests.

Covers the geometry invariants and the Brush 0.3.0 image-probe workaround.
No Brush/pycolmap execution here (runtime-gated e2e lives in
test_uploads_video_ply_and_plus.py).
"""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from studio_core.room360 import (
    _BRUSH_MIN_IMAGE_BYTES,
    _PANORAMA_FACES,
    equirect_to_cubemap,
)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


class PanoramaFacesBasisTests(unittest.TestCase):
    def test_all_faces_right_handed(self):
        self.assertEqual(len(_PANORAMA_FACES), 6)
        for name, d, r, u in _PANORAMA_FACES:
            with self.subTest(face=name):
                cx = _cross(r, u)
                for got, want in zip(cx, d):
                    self.assertAlmostEqual(got, want, places=9)

    def test_faces_cover_all_directions_once(self):
        dirs = sorted(d for _, d, _, _ in _PANORAMA_FACES)
        self.assertEqual(
            dirs,
            sorted([
                (1.0, 0.0, 0.0), (-1.0, 0.0, 0.0),
                (0.0, 1.0, 0.0), (0.0, -1.0, 0.0),
                (0.0, 0.0, 1.0), (0.0, 0.0, -1.0),
            ]),
        )


class EquirectToCubemapTests(unittest.TestCase):
    def _run(self, im: Image.Image, face_size: int = 32):
        td = tempfile.mkdtemp()
        src = Path(td) / "pano.png"
        im.save(src, format="PNG")
        out = Path(td) / "faces"
        faces = equirect_to_cubemap(src, out, face_size=face_size)
        return faces, out

    def test_six_faces_correct_size_and_padded_for_brush(self):
        faces, out = self._run(Image.new("RGB", (64, 32), (200, 30, 30)))
        self.assertEqual(len(faces), 6)
        for f in faces:
            p = Path(f["path"])
            self.assertTrue(p.is_file(), f["name"])
            with Image.open(p) as face_im:
                self.assertEqual(face_im.size, (32, 32))
            # Brush 0.3.0 read_exact(16387) probe: small JPEGs must be padded.
            self.assertGreaterEqual(p.stat().st_size, _BRUSH_MIN_IMAGE_BYTES, f["name"])
            self.assertGreaterEqual(p.stat().st_size, 16387, f["name"])

    def test_solid_color_faces(self):
        faces, _ = self._run(Image.new("RGB", (64, 32), (200, 30, 30)))
        for f in faces:
            with Image.open(f["path"]) as face_im:
                px = face_im.convert("RGB").getpixel((16, 16))
            self.assertGreater(px[0], 180, f["name"])
            self.assertLess(px[1], 70, f["name"])

    def test_ceiling_white_floor_black(self):
        im = Image.new("RGB", (64, 32))
        for y in range(32):
            c = (240, 240, 240) if y < 16 else (10, 10, 10)
            for x in range(64):
                im.putpixel((x, y), c)
        faces, _ = self._run(im)
        by_name = {f["name"]: f["path"] for f in faces}
        with Image.open(by_name["face_py.jpg"]) as top, Image.open(by_name["face_ny.jpg"]) as bot:
            self.assertGreater(top.convert("RGB").getpixel((16, 16))[0], 200)
            self.assertLess(bot.convert("RGB").getpixel((16, 16))[0], 80)

    def test_non_equirect_aspect_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "square.png"
            Image.new("RGB", (64, 64), (10, 20, 30)).save(src, format="PNG")
            with self.assertRaises(ValueError):
                equirect_to_cubemap(src, Path(td) / "faces", face_size=32)


class InstallAllIncludesRoom360Tests(unittest.TestCase):
    def test_install_all_disk_preflight_counts_room360(self):
        """'Install All' must include room360 in the needed/disk estimate."""
        from unittest import mock

        from studio_core import runner

        runtimes = {
            "mlxgen": {"installed": True, "est_disk_gb": 1.2},
            "ltx": {"installed": True, "est_disk_gb": 1.5},
            "sharp": {"installed": True, "est_disk_gb": 1.8},
            "room360": {"installed": False, "est_disk_gb": 1.2},
        }
        with mock.patch.object(runner, "get_runtimes_status", return_value=runtimes), \
             mock.patch.object(runner, "get_disk_space_info", return_value={"free_gb": 0.0}):
            with self.assertRaises(runner.InsufficientDiskSpaceError) as ctx:
                runner.start_engine_install_job("all")
        # room360 (1.2 GB) + 0.5 buffer; old code omitted room360 -> 0.5.
        self.assertAlmostEqual(ctx.exception.required_gb, 1.7, places=1)


class PanoramaDiskPreflightTests(unittest.TestCase):
    def test_panorama_job_disk_preflight_fails_fast(self):
        from unittest import mock

        from studio_core import runner
        from studio_core import room360 as room360_mod

        with mock.patch.object(room360_mod, "check_room360_runtime", return_value={"installed": True, "detail": "ok"}), \
             mock.patch.object(runner, "get_disk_space_info", return_value={"free_gb": 0.0}):
            with self.assertRaises(runner.InsufficientDiskSpaceError) as ctx:
                runner.start_panorama_room_job(image_path="x.png")
        self.assertAlmostEqual(ctx.exception.required_gb, 3.0, places=1)


if __name__ == "__main__":
    unittest.main()
