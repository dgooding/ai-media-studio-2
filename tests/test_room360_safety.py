"""Regression tests for room360 runtime/SfM, temp-frame cleanup, and ffmpeg resolution."""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from studio_core import room360


def _write_jpg(path: Path, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 16), color).save(path, format="JPEG")


class TestRoom360RuntimeSfmRequirement(unittest.TestCase):
    def test_colmap_cli_without_sfm_python_not_installed(self) -> None:
        with patch.object(room360, "_find_brush_binary", return_value=Path("/x/brush")), \
             patch.object(room360, "_find_sfm_python", return_value=None), \
             patch.object(room360.shutil, "which", side_effect=lambda name: "/opt/homebrew/bin/colmap" if name == "colmap" else None):
            rt = room360.check_room360_runtime(Path("/tmp/studio"))
        self.assertFalse(rt["installed"])
        self.assertIsNone(rt["sfm_python"])
        self.assertEqual(rt["colmap_path"], "/opt/homebrew/bin/colmap")
        self.assertIn("pycolmap/colmap", rt["detail"])

    def test_sfm_python_and_brush_installed(self) -> None:
        with patch.object(room360, "_find_brush_binary", return_value=Path("/x/brush")), \
             patch.object(room360, "_find_sfm_python", return_value=Path("/x/sfm/python")), \
             patch.object(room360.shutil, "which", return_value=None):
            rt = room360.check_room360_runtime(Path("/tmp/studio"))
        self.assertTrue(rt["installed"])
        self.assertEqual(rt["sfm_python"], "/x/sfm/python")


class TestExtractSharpKeyframesTempDir(unittest.TestCase):
    def test_preseeded_raw_frames_ignored_and_temp_cleaned(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_dir = root / "out" / "images"
            stale_dir = root / "out" / "_raw_frames"
            stale_marker = stale_dir / "frame_00001.jpg"
            _write_jpg(stale_marker, (255, 0, 0))

            seen_raw_dirs: list[Path] = []

            def fake_run(cmd, **kwargs):
                raw_dir = Path(cmd[-1]).parent
                seen_raw_dirs.append(raw_dir)
                for i in range(8):
                    _write_jpg(raw_dir / f"frame_{i + 1:05d}.jpg", (0, 128, 255))
                return subprocess.CompletedProcess(cmd, 0, "", "")

            with patch.object(room360.subprocess, "run", side_effect=fake_run):
                selected = room360.extract_sharp_keyframes(
                    root / "walk.mp4", out_dir, target_frames=6, ffmpeg_bin="/fake/ffmpeg"
                )

            self.assertEqual(len(selected), 6)
            self.assertNotEqual(seen_raw_dirs[0], stale_dir)
            self.assertFalse(seen_raw_dirs[0].exists(), "per-call raw temp dir should be cleaned up")
            self.assertTrue(stale_marker.is_file(), "shared stale dir must not be touched")
            for dst in selected:
                self.assertTrue(dst.is_file())
                self.assertTrue(str(dst).startswith(str(out_dir)))

    def test_temp_dir_cleaned_on_ffmpeg_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_dir = root / "out" / "images"
            seen_raw_dirs: list[Path] = []

            def failing_run(cmd, **kwargs):
                seen_raw_dirs.append(Path(cmd[-1]).parent)
                return subprocess.CompletedProcess(cmd, 1, "", "boom")

            with patch.object(room360.subprocess, "run", side_effect=failing_run):
                with self.assertRaises(RuntimeError):
                    room360.extract_sharp_keyframes(
                        root / "walk.mp4", out_dir, target_frames=6, ffmpeg_bin="/fake/ffmpeg"
                    )

            self.assertTrue(seen_raw_dirs)
            self.assertFalse(seen_raw_dirs[0].exists(), "temp dir must be removed on error")


class TestFfmpegResolution(unittest.TestCase):
    def test_load_image_rgb_any_uses_find_ffmpeg_bin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "broken.png"
            bad.write_bytes(b"not a real image")
            cmds: list[list[str]] = []

            def fake_run(cmd, **kwargs):
                cmds.append(list(cmd))
                return subprocess.CompletedProcess(cmd, 1, "", "fail")

            with patch.object(room360, "find_ffmpeg_bin", return_value="/custom/ffmpeg") as mock_ff, \
                 patch.object(room360.subprocess, "run", side_effect=fake_run):
                with self.assertRaises(ValueError):
                    room360.load_image_rgb_any(bad)

            self.assertTrue(mock_ff.called)
            ffmpeg_cmds = [c for c in cmds if c and c[0] == "/custom/ffmpeg"]
            self.assertEqual(len(ffmpeg_cmds), 1)

    def test_extract_sharp_keyframes_defaults_to_find_ffmpeg_bin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_dir = root / "out" / "images"
            cmds: list[list[str]] = []

            def fake_run(cmd, **kwargs):
                cmds.append(list(cmd))
                return subprocess.CompletedProcess(cmd, 1, "", "fail")

            with patch.object(room360, "find_ffmpeg_bin", return_value="/custom/ffmpeg") as mock_ff, \
                 patch.object(room360.subprocess, "run", side_effect=fake_run):
                with self.assertRaises(RuntimeError):
                    room360.extract_sharp_keyframes(root / "walk.mp4", out_dir, target_frames=6)

            self.assertTrue(mock_ff.called)
            self.assertTrue(cmds)
            self.assertEqual(cmds[0][0], "/custom/ffmpeg")


if __name__ == "__main__":
    unittest.main()
