"""Safety tests for the hardened photo-finish pipeline (Cycle 007 Backend #1).

Covers: ICC preservation, alpha handling across RGBA/LA/palette-P sources,
alpha-capable vs non-alpha output formats, EXIF orientation transposition,
atomic write semantics (original bytes intact + no .tmp leftovers on failure),
and strength=0 no-op behavior.
"""
from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from studio_core.photo_finish import apply_real_camera_finish

# Minimal stand-in ICC payload; Pillow stores and round-trips the bytes verbatim.
_FAKE_ICC = b"\x00\x00\x02\x0c" + b"openbot-test-icc-profile" * 4


def _write_content_as(path: Path, fmt: str, im: Image.Image, **kwargs) -> None:
    """Write `im` encoded as `fmt` into a file named `path` (extension may lie
    about the content, mimicking generators that mislabel RGBA output)."""
    buf = io.BytesIO()
    im.save(buf, format=fmt, **kwargs)
    path.write_bytes(buf.getvalue())


class TestPhotoFinishAlphaSafety(unittest.TestCase):
    def test_rgba_png_keeps_alpha(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "rgba.png"
            _write_content_as(p, "PNG", Image.new("RGBA", (32, 24), (200, 100, 50, 128)))
            res = apply_real_camera_finish(p, strength=1.0)
            self.assertTrue(res["applied"])
            with Image.open(p) as out:
                self.assertEqual(out.mode, "RGBA")
                self.assertEqual(out.size, (32, 24))
                # Alpha band preserved exactly through the RGB processing chain.
                self.assertEqual(out.getchannel("A").getextrema(), (128, 128))

    def test_la_png_keeps_alpha(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "la.png"
            _write_content_as(p, "PNG", Image.new("LA", (32, 24), (120, 90)))
            res = apply_real_camera_finish(p, strength=1.0)
            self.assertTrue(res["applied"])
            with Image.open(p) as out:
                self.assertIn(out.mode, ("RGBA", "LA"))
                alpha = out.getchannel("A")
                self.assertEqual(alpha.getextrema(), (90, 90))

    def test_palette_png_with_transparency_keeps_alpha(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "pal.png"
            im = Image.new("P", (32, 24), 0)
            im.putpalette([i % 256 for i in range(768)])
            im.info["transparency"] = 0
            _write_content_as(p, "PNG", im)
            with Image.open(p) as chk:
                self.assertEqual(chk.mode, "P")
                self.assertIn("transparency", chk.info)
            res = apply_real_camera_finish(p, strength=1.0)
            self.assertTrue(res["applied"])
            with Image.open(p) as out:
                # tRNS alpha (fully transparent index 0) must survive as real alpha.
                self.assertEqual(out.mode, "RGBA")
                self.assertEqual(out.getchannel("A").getextrema(), (0, 0))


class TestPhotoFinishFormatSafety(unittest.TestCase):
    def _capture_save_kwargs(self):
        """Spy on Image.save to assert the exact encoder kwargs used."""
        real_save = Image.Image.save
        captured: dict = {}

        def spy(self, fp, *args, **kwargs):
            captured.update(kwargs)
            return real_save(self, fp, *args, **kwargs)

        return captured, mock.patch.object(Image.Image, "save", spy)

    def test_rgba_to_jpg_succeeds_as_rgb_high_quality(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "rgba.jpg"
            # RGBA content under a .jpg name: the old code crashed here with
            # "cannot write mode RGBA as JPEG".
            _write_content_as(p, "PNG", Image.new("RGBA", (32, 24), (200, 100, 50, 128)))
            captured, patch = self._capture_save_kwargs()
            with patch:
                res = apply_real_camera_finish(p, strength=1.0)
            self.assertTrue(res["applied"])
            self.assertEqual(captured.get("format"), "JPEG")
            self.assertEqual(captured.get("quality"), 95)
            with Image.open(p) as out:
                self.assertEqual(out.format, "JPEG")
                self.assertEqual(out.mode, "RGB")
                self.assertEqual(out.size, (32, 24))

    def test_la_to_jpg_succeeds_as_rgb_high_quality(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "la.jpg"
            _write_content_as(p, "PNG", Image.new("LA", (32, 24), (120, 90)))
            captured, patch = self._capture_save_kwargs()
            with patch:
                res = apply_real_camera_finish(p, strength=1.0)
            self.assertTrue(res["applied"])
            self.assertEqual(captured.get("format"), "JPEG")
            self.assertEqual(captured.get("quality"), 95)
            with Image.open(p) as out:
                self.assertEqual(out.format, "JPEG")
                self.assertEqual(out.mode, "RGB")

    def test_rgba_bmp_drops_alpha_without_crash(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "rgba.bmp"
            _write_content_as(p, "PNG", Image.new("RGBA", (32, 24), (200, 100, 50, 128)))
            res = apply_real_camera_finish(p, strength=1.0)
            self.assertTrue(res["applied"])
            with Image.open(p) as out:
                self.assertEqual(out.format, "BMP")
                self.assertEqual(out.mode, "RGB")


class TestPhotoFinishMetadata(unittest.TestCase):
    def test_exif_orientation_6_transposes_dimensions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "orient.jpg"
            im = Image.new("RGB", (64, 32), (10, 20, 30))
            exif = Image.Exif()
            exif[274] = 6  # Rotate 90 degrees CW for display
            _write_content_as(p, "JPEG", im, exif=exif, quality=95)
            with Image.open(p) as chk:
                self.assertEqual(chk.size, (64, 32))
            res = apply_real_camera_finish(p, strength=1.0)
            self.assertTrue(res["applied"])
            self.assertEqual((res["width"], res["height"]), (32, 64))
            with Image.open(p) as out:
                self.assertEqual(out.size, (32, 64))

    def test_icc_profile_preserved_on_png_and_jpg(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cases = [("icc.png", "PNG", {}), ("icc.jpg", "JPEG", {"quality": 95})]
            for name, fmt, kwargs in cases:
                with self.subTest(fmt=fmt):
                    p = Path(td) / name
                    _write_content_as(
                        p, fmt, Image.new("RGB", (32, 24), (90, 80, 70)),
                        icc_profile=_FAKE_ICC, **kwargs,
                    )
                    res = apply_real_camera_finish(p, strength=1.0)
                    self.assertTrue(res["applied"])
                    with Image.open(p) as out:
                        self.assertEqual(out.info.get("icc_profile"), _FAKE_ICC)


class TestPhotoFinishAtomicity(unittest.TestCase):
    def test_save_error_preserves_original_bytes_and_no_tmp_leftovers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "orig.png"
            _write_content_as(p, "PNG", Image.new("RGB", (32, 24), (10, 200, 30)))
            before = p.read_bytes()

            def exploding_save(self, fp, *args, **kwargs):
                # Simulate a crash mid-encode: temp file exists with garbage.
                Path(fp).write_bytes(b"partial-garbage")
                raise OSError("simulated disk failure")

            with mock.patch.object(Image.Image, "save", exploding_save):
                with self.assertRaises(OSError):
                    apply_real_camera_finish(p, strength=1.0)

            self.assertEqual(p.read_bytes(), before)
            leftovers = [f.name for f in Path(td).iterdir() if ".tmp" in f.name]
            self.assertEqual(leftovers, [])

    def test_strength_zero_is_noop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "noop.png"
            _write_content_as(p, "PNG", Image.new("RGB", (32, 24), (10, 20, 30)))
            before = p.read_bytes()
            mtime_before = p.stat().st_mtime_ns
            res = apply_real_camera_finish(p, strength=0)
            self.assertFalse(res["applied"])
            self.assertEqual(res["strength"], 0.0)
            self.assertEqual(p.read_bytes(), before)
            self.assertEqual(p.stat().st_mtime_ns, mtime_before)
            self.assertEqual([f.name for f in Path(td).iterdir() if ".tmp" in f.name], [])


if __name__ == "__main__":
    unittest.main()
