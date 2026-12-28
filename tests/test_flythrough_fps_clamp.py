"""Hermetic tests: flythrough encoder fps clamp must match recorded history meta.

Regression for the Cycle 011/012 audit note: `export_world_flythrough_mp4`
clamped fps to 12-60 for the ffmpeg `-framerate` argument but recorded the
raw unclamped value in `meta["fps"]`, so history could claim a different
frame rate than the encoded video actually has (reachable by any direct
caller; the HTTP route is Pydantic-guarded).
"""
from __future__ import annotations

import base64
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from studio_core import runner


def _fake_frame() -> str:
    return "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8-fake-jpeg-bytes").decode()


class FlythroughFpsClampTests(unittest.TestCase):
    def _run_export(self, fps):
        frames = [_fake_frame() for _ in range(6)]
        captured: dict = {}
        tmp_outputs = Path(tempfile.mkdtemp(prefix="studio_flythrough_test_"))
        self.addCleanup(shutil.rmtree, tmp_outputs, ignore_errors=True)

        def fake_encode(ffmpeg_bin, input_args, out_mp4, **kwargs):
            captured["input_args"] = list(input_args)
            captured["out_mp4"] = Path(out_mp4)
            captured["tmp_outputs"] = tmp_outputs
            Path(out_mp4).write_bytes(b"fake-mp4")
            return "fake-encoder"

        with mock.patch.object(runner, "OUTPUTS_DIR", tmp_outputs), mock.patch.object(
            runner, "_find_ffmpeg_bin", return_value="ffmpeg"
        ), mock.patch.object(
            runner, "_encode_mp4_with_videotoolbox_fallback", side_effect=fake_encode
        ), mock.patch.object(
            runner, "save_history_item"
        ) as save_hist, mock.patch.object(
            runner, "get_machine_info", return_value={"os": "test"}
        ):
            meta = runner.export_world_flythrough_mp4(frames, fps=fps)
        return meta, captured, save_hist

    @staticmethod
    def _framerate_arg(captured):
        args = captured["input_args"]
        return args[args.index("-framerate") + 1]

    def test_low_fps_clamped_to_12_and_meta_matches(self):
        meta, captured, save_hist = self._run_export(5)
        self.assertEqual(self._framerate_arg(captured), "12")
        self.assertEqual(meta["fps"], 12)
        save_hist.assert_called_once_with(meta)

    def test_high_fps_clamped_to_60_and_meta_matches(self):
        meta, captured, save_hist = self._run_export(120)
        self.assertEqual(self._framerate_arg(captured), "60")
        self.assertEqual(meta["fps"], 60)
        save_hist.assert_called_once_with(meta)

    def test_in_range_fps_unchanged(self):
        meta, captured, _ = self._run_export(24)
        self.assertEqual(self._framerate_arg(captured), "24")
        self.assertEqual(meta["fps"], 24)

    def test_meta_fps_always_equals_encoder_framerate(self):
        for fps in (1, 11, 12, 30, 60, 61, 240):
            with self.subTest(fps=fps):
                meta, captured, _ = self._run_export(fps)
                self.assertEqual(meta["fps"], int(self._framerate_arg(captured)))
                self.assertTrue(12 <= meta["fps"] <= 60)

    def test_temp_frame_dir_cleaned_up(self):
        meta, captured, _ = self._run_export(24)
        self.assertFalse(list(captured["tmp_outputs"].glob(".tmp_3dfly_*")))
        self.assertTrue(captured["out_mp4"].is_file())


if __name__ == "__main__":
    unittest.main()