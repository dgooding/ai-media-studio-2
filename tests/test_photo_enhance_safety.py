"""Safety tests for the hardened photo_enhance metrics/write path (Cycle 007 Backend #3).

The core .venv has no cv2 or numpy (photo_enhance.py runs under MLXGEN_PYTHON),
so these tests stub both via sys.modules, patch the heavy internal stages, and
exercise the sharpness-gain guard and the atomic PNG/JSON write logic directly.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image


class _FakeArray:
    """Shape-only stand-in for a numpy uint8 image array."""

    def __init__(self, shape=(32, 32, 3)):
        self.shape = shape

    def astype(self, *args, **kwargs):
        return self


def _install_fake_cv2_numpy(test_case: unittest.TestCase) -> None:
    """Patch stub numpy/cv2 modules into sys.modules for this test."""
    np_mod = types.ModuleType("numpy")
    np_mod.array = lambda data, dtype=None: _FakeArray((16, 16, 3))
    np_mod.uint8 = "uint8"
    np_mod.float32 = "float32"

    class _PermissiveModule(types.ModuleType):
        def __getattr__(self, name):
            return lambda *args, **kwargs: _FakeArray()

    cv2_mod = _PermissiveModule("cv2")
    patcher = mock.patch.dict(sys.modules, {"numpy": np_mod, "cv2": cv2_mod})
    patcher.start()
    test_case.addCleanup(patcher.stop)


def _make_args(tmp: Path, **overrides) -> argparse.Namespace:
    args = argparse.Namespace(
        input=str(tmp / "src.png"),
        output=str(tmp / "out" / "master.png"),
        scale=2,
        preset="ultra_10000x",
        detail=0.75,
        denoise=0.35,
        color=0.65,
        neural_image="",
        neural_mode="none",
        neural_blend=0.65,
        metrics_json=str(tmp / "meta" / "deep" / "nested" / "metrics.json"),
    )
    for key, value in overrides.items():
        setattr(args, key, value)
    return args


class PhotoEnhanceSafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.tmp = Path(tmpdir.name)

        src = self.tmp / "src.png"
        Image.new("RGB", (16, 16), (120, 60, 200)).save(src, format="PNG")

        import studio_core

        had_attr = hasattr(studio_core, "photo_enhance")
        orig_attr = getattr(studio_core, "photo_enhance", None)
        had_mod = "studio_core.photo_enhance" in sys.modules
        orig_mod = sys.modules.pop("studio_core.photo_enhance", None)

        def _restore_photo_enhance():
            if had_mod:
                sys.modules["studio_core.photo_enhance"] = orig_mod
            else:
                sys.modules.pop("studio_core.photo_enhance", None)
            if had_attr:
                setattr(studio_core, "photo_enhance", orig_attr)
            elif hasattr(studio_core, "photo_enhance"):
                delattr(studio_core, "photo_enhance")

        self.addCleanup(_restore_photo_enhance)
        _install_fake_cv2_numpy(self)
        from studio_core import photo_enhance

        self.mod = photo_enhance

        # Neutralize heavy cv2/numpy stages; keep the real save/metrics path.
        patches = [
            mock.patch.object(self.mod, "emit_progress", lambda pct, phase: None),
            mock.patch.object(self.mod, "_progressive_lanczos", lambda *a, **k: _FakeArray()),
            mock.patch.object(self.mod, "_edge_preserving_denoise", lambda *a, **k: _FakeArray()),
            mock.patch.object(self.mod, "_master_tone_and_color", lambda *a, **k: _FakeArray()),
            mock.patch.object(self.mod, "_frequency_clarity_and_edge_sharpen", lambda *a, **k: _FakeArray()),
            mock.patch.object(self.mod, "_fuse_neural", lambda *a, **k: _FakeArray()),
            mock.patch.object(Image, "fromarray", lambda arr, mode=None: Image.new("RGB", (32, 32), (180, 90, 40))),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def _run(self, before: float, after: float, **overrides):
        seq = [before, after]
        with mock.patch.object(self.mod, "_measure_sharpness", side_effect=lambda arr: seq.pop(0)):
            args = _make_args(self.tmp, **overrides)
            with contextlib.redirect_stdout(io.StringIO()):
                return self.mod.enhance_photo(args)

    def _assert_no_tmp_leftovers(self) -> None:
        leftovers = sorted(
            str(p.relative_to(self.tmp))
            for p in self.tmp.rglob("*")
            if p.name.endswith(".tmp") or p.name.startswith(".tmp")
        )
        self.assertEqual(leftovers, [], f"temp files left behind: {leftovers}")

    def test_flat_source_reports_zero_gain(self):
        # Old formula: (0.408 - 0.008) / 0.008 * 100 = 5000.0% spike on blank input.
        metrics = self._run(0.008, 0.408)
        self.assertEqual(metrics["sharpness_gain_pct"], 0.0)

    def test_normal_photo_gain_is_exact(self):
        metrics = self._run(120.0, 180.0)
        self.assertEqual(metrics["sharpness_gain_pct"], 50.0)

    def test_gain_clamped_to_500(self):
        metrics = self._run(1.0, 100.0)  # (100 - 1) / 1 * 100 = 9900 -> clamped
        self.assertEqual(metrics["sharpness_gain_pct"], 500.0)

    def test_nested_metrics_parent_created(self):
        metrics_path = Path(_make_args(self.tmp).metrics_json)
        self.assertFalse(metrics_path.parent.exists())
        metrics = self._run(120.0, 150.0)
        self.assertTrue(metrics_path.is_file())
        written = json.loads(metrics_path.read_text(encoding="utf-8"))
        self.assertEqual(written["sharpness_gain_pct"], metrics["sharpness_gain_pct"])
        self.assertEqual(written["src_w"], 16)
        self._assert_no_tmp_leftovers()

    def test_atomic_png_and_json_written(self):
        args = _make_args(self.tmp)
        metrics = self._run(120.0, 180.0)
        out_path = Path(args.output)
        self.assertTrue(out_path.is_file())
        with Image.open(out_path) as im:
            self.assertEqual(im.format, "PNG")
            self.assertEqual(im.size, (32, 32))
        metrics_path = Path(args.metrics_json)
        self.assertTrue(metrics_path.is_file())
        written = json.loads(metrics_path.read_text(encoding="utf-8"))
        self.assertEqual(written["sharpness_gain_pct"], metrics["sharpness_gain_pct"])
        self._assert_no_tmp_leftovers()

    def test_json_replace_failure_preserves_original_and_cleans_tmp(self):
        metrics_path = Path(_make_args(self.tmp).metrics_json)
        metrics_path.parent.mkdir(parents=True)
        original = b"ORIGINAL-JSON-BYTES"
        metrics_path.write_bytes(original)

        real_replace = os.replace

        def fake_replace(src, dst, *a, **k):
            if Path(dst) == metrics_path:
                raise OSError(28, "No space left on device")
            return real_replace(src, dst, *a, **k)

        with mock.patch.object(os, "replace", side_effect=fake_replace):
            with self.assertRaises(OSError):
                self._run(120.0, 180.0)

        self.assertEqual(metrics_path.read_bytes(), original)
        self._assert_no_tmp_leftovers()

    def test_png_replace_failure_preserves_original_and_cleans_tmp(self):
        args = _make_args(self.tmp)
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True)
        original = b"ORIGINAL-PNG-BYTES"
        out_path.write_bytes(original)

        real_replace = os.replace

        def fake_replace(src, dst, *a, **k):
            if Path(dst) == out_path:
                raise OSError(28, "No space left on device")
            return real_replace(src, dst, *a, **k)

        with mock.patch.object(os, "replace", side_effect=fake_replace):
            with self.assertRaises(OSError):
                self._run(120.0, 180.0)

        self.assertEqual(out_path.read_bytes(), original)
        self.assertFalse(Path(args.metrics_json).exists())  # JSON write never reached
        self._assert_no_tmp_leftovers()


if __name__ == "__main__":
    unittest.main()
