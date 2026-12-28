"""Hermetic tests: enhance history must only claim a neural engine when blending actually ran.

Regression guard for the Stage-3 mislabel bug: when the Stage 2 neural subprocess exited 0
without writing its output file, the --neural-image args were correctly skipped, but
_finalize_enhance still recorded the requested engine in meta["neural_engine"] and the
model label — claiming SeedVR2/Z-Image blending that never occurred.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio_core import runner


class TestEnhanceNeuralLabel(unittest.TestCase):
    def _run_enhance(self, tmp: Path, mode: str, neural_writes_output: bool) -> tuple[dict, list[list[str]]]:
        """Run start_enhance_job fully synchronously with every external edge faked.

        Returns (history meta, list of subprocess cmd lists).
        """
        from PIL import Image

        src = tmp / "src.png"
        Image.new("RGB", (64, 64), (120, 90, 60)).save(src)

        outputs = tmp / "outputs"
        outputs.mkdir()
        fake_bin = tmp / "mlxgen"
        fake_bin.write_text("#!/bin/sh\nexit 0\n")
        fake_bin.chmod(0o755)

        cmds: list[list[str]] = []
        saved_meta: list[dict] = []

        def fake_run_subprocess(job_id, cmd, **kwargs):
            cmds.append([str(c) for c in cmd])
            if any("photo_enhance.py" in str(c) for c in cmd):
                # Optical mastering stage: simulate a successful run.
                out = Path(cmd[cmd.index("--output") + 1])
                metrics_path = Path(cmd[cmd.index("--metrics-json") + 1])
                out.write_bytes(b"\x89PNG\r\n\x1a\n")  # only .exists() is checked
                metrics_path.write_text(
                    json.dumps(
                        {
                            "src_w": 64,
                            "src_h": 64,
                            "out_w": 128,
                            "out_h": 128,
                            "sharpness_before": 1.0,
                            "sharpness_after": 2.0,
                            "sharpness_gain_pct": 100.0,
                        }
                    )
                )
                post_hook = kwargs.get("post_hook")
                return post_hook() if post_hook else {"ok": True}
            # Neural stage (mlxgen): write its output only when simulated to succeed.
            if neural_writes_output:
                Path(cmd[cmd.index("--output") + 1]).write_bytes(b"\x89PNG\r\n\x1a\n")
            return {"ok": True}

        def fake_start_job(kind, summary, fn, **kwargs):
            fn("test-job")  # run synchronously, no worker thread
            return "test-job"

        with patch.object(runner, "OUTPUTS_DIR", outputs), patch.object(
            runner, "MLXGEN_BIN", fake_bin
        ), patch.object(runner, "get_model_entry", lambda repo: {"downloaded": True}), patch.object(
            runner,
            "load_config",
            lambda: {"auto_offload_omlx": False, "mlx_low_ram": True, "mlx_cache_limit_gb": 0},
        ), patch.object(runner.JOB_MANAGER, "_run_subprocess", fake_run_subprocess), patch.object(
            runner.JOB_MANAGER, "_emit", lambda *a, **k: None
        ), patch.object(runner.JOB_MANAGER, "start_job", fake_start_job), patch.object(
            runner, "save_history_item", lambda meta: saved_meta.append(meta)
        ), patch.object(runner, "get_machine_info", lambda: {"os": "test"}):
            runner.start_enhance_job(input_image=str(src), mode=mode, scale=2, use_qwen_vision=False)

        self.assertTrue(saved_meta, "history item was not saved")
        return saved_meta[0], cmds

    @staticmethod
    def _optical_cmd(cmds: list[list[str]]) -> list[str]:
        return next(c for c in cmds if any("photo_enhance.py" in x for x in c))

    def test_seedvr2_missing_neural_output_claims_optical_only(self) -> None:
        """Stage 2 exits 0 without writing its output: history must not claim SeedVR2."""
        with tempfile.TemporaryDirectory() as td:
            meta, cmds = self._run_enhance(Path(td), mode="seedvr2", neural_writes_output=False)
            self.assertEqual(meta["neural_engine"], "none")
            self.assertEqual(meta["model"], "Optical Pro Master (OpenCV LAB)")
            self.assertNotIn("--neural-image", self._optical_cmd(cmds))

    def test_seedvr2_with_neural_output_claims_seedvr2(self) -> None:
        """Control: neural output exists -> unchanged behavior (engine claimed, blend args passed)."""
        with tempfile.TemporaryDirectory() as td:
            meta, cmds = self._run_enhance(Path(td), mode="seedvr2", neural_writes_output=True)
            self.assertEqual(meta["neural_engine"], "seedvr2")
            self.assertIn("SeedVR2", meta["model"])
            opt_cmd = self._optical_cmd(cmds)
            self.assertIn("--neural-image", opt_cmd)
            self.assertIn("seedvr2", opt_cmd)

    def test_optical_mode_never_claims_neural(self) -> None:
        """Regression guard: optical mode was always engine-free."""
        with tempfile.TemporaryDirectory() as td:
            meta, cmds = self._run_enhance(Path(td), mode="optical", neural_writes_output=False)
            self.assertEqual(meta["neural_engine"], "none")
            self.assertEqual(meta["model"], "Optical Pro Master (OpenCV LAB)")
            for c in cmds:
                self.assertNotIn("--neural-image", c)


if __name__ == "__main__":
    unittest.main()