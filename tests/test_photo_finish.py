"""Unit tests for v1.5.1 True Camera (Anti-AI) photorealism pipeline."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageStat

import backend
from studio_core.photo_finish import apply_real_camera_finish
from studio_core.presets import get_preset


class TestTrueCameraFinish(unittest.TestCase):
    def test_true_camera_finish_rgb_and_rgba(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # High-saturation clipped synthetic test image
            img_path = Path(td) / "synth.png"
            im = Image.new("RGB", (256, 256), (255, 128, 0))
            im.save(img_path, format="PNG")

            res = apply_real_camera_finish(img_path, strength=1.0)
            self.assertTrue(res["applied"])
            with Image.open(img_path) as out:
                self.assertEqual(out.size, (256, 256))
                self.assertEqual(out.mode, "RGB")
                r_mean, g_mean, b_mean = ImageStat.Stat(out).mean
                # Clipped 255 highlight should be rolled off below 252
                self.assertLess(r_mean, 252.0)
                # Dead 0 blue channel should be lifted slightly
                self.assertGreater(b_mean, 1.0)
                # Grain introduces subtle non-zero variance
                self.assertGreater(ImageStat.Stat(out).stddev[1], 0.5)

            # Ensure RGBA images keep alpha mode and dimensions
            rgba_path = Path(td) / "synth_rgba.png"
            Image.new("RGBA", (128, 128), (120, 140, 160, 200)).save(rgba_path, format="PNG")
            res2 = apply_real_camera_finish(rgba_path, strength=0.8)
            self.assertTrue(res2["applied"])
            with Image.open(rgba_path) as out2:
                self.assertEqual(out2.mode, "RGBA")
                self.assertEqual(out2.size, (128, 128))

    def test_true_camera_preset_and_request_schema(self) -> None:
        preset = get_preset("img_true_camera", "image")
        self.assertEqual(preset["id"], "img_true_camera")
        self.assertIn("35mm", preset["directive"])
        self.assertIn("avoid AI buzzwords", preset["directive"])

        req = backend.ImageGenReq(prompt="test photo", real_camera_finish=True)
        self.assertTrue(req.real_camera_finish)


if __name__ == "__main__":
    unittest.main()
