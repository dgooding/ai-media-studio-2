"""Offline regression tests for oMLX offload, ffmpeg helper, and engine routing."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from studio_core import catalog, omlx, runner


class TestOmlxAndRouting(unittest.TestCase):
    def test_offload_preserves_needs_restore_on_failure_returns(self) -> None:
        fake_status = {
            "online": True,
            "model_id": "big-model",
            "model_memory_gb": 30.0,
            "active_requests": 0,
            "loaded_models": ["big-model"],
        }
        fake_mem = {"available_gb": 5.0, "used_gb": 59.0, "total_gb": 64.0, "percent": 92.0}
        fake_cfg = {"omlx_admin_token": "", "small_llm_max_gb": 12.0}
        missing_plist = Path("/nonexistent/omlx.plist")

        with patch.object(omlx, "cancel_scheduled_omlx_restore", return_value=True), \
             patch.object(omlx, "get_omlx_status", return_value=fake_status), \
             patch.object(omlx, "get_memory_telemetry", return_value=fake_mem), \
             patch.object(omlx, "load_config", return_value=fake_cfg), \
             patch.object(omlx, "OMLX_PLIST", missing_plist), \
             patch.object(omlx, "OMLX_BIN", Path("/bin/true")), \
             patch.object(omlx.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "boom")):
            res = omlx.offload_omlx_if_needed(required_gb=20.0, force=True)
            self.assertFalse(res["offloaded"])
            self.assertTrue(res["needs_restore"])

        with patch.object(omlx, "cancel_scheduled_omlx_restore", return_value=True), \
             patch.object(omlx, "get_omlx_status", return_value=fake_status), \
             patch.object(omlx, "get_memory_telemetry", return_value=fake_mem), \
             patch.object(omlx, "load_config", return_value=fake_cfg), \
             patch.object(omlx, "OMLX_PLIST", missing_plist), \
             patch.object(omlx, "OMLX_BIN", Path("/nonexistent/omlx")):
            res = omlx.offload_omlx_if_needed(required_gb=20.0, force=True)
            self.assertFalse(res["offloaded"])
            self.assertTrue(res["needs_restore"])

    def test_extract_video_frame_uses_find_ffmpeg_bin(self) -> None:
        with patch.object(omlx, "find_ffmpeg_bin", return_value="/custom/ffmpeg") as mock_ff, \
             patch.object(omlx.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "")) as mock_run:
            self.assertIsNone(omlx._extract_video_frame(Path("/tmp/fake.mp4")))
            self.assertTrue(mock_ff.called)
            self.assertEqual(mock_run.call_args_list[0].args[0][0], "/custom/ffmpeg")
            self.assertEqual(mock_run.call_args_list[1].args[0][0], "/custom/ffmpeg")

    def test_download_engine_allowlist(self) -> None:
        with patch.object(runner, "get_model_entry", return_value={"repo_id": "x/y", "engine": "bogus"}):
            with self.assertRaises(ValueError):
                runner.start_download_job("x/y")

        with patch.object(runner, "get_model_entry", return_value={"repo_id": "x/y", "engine": "hf"}), \
             patch.object(runner.JOB_MANAGER, "start_job", return_value="stub_id"):
            self.assertEqual(runner.start_download_job("x/y"), "stub_id")

    def test_video_engine_allowlist_and_default(self) -> None:
        with patch.object(runner, "_ensure_model_available", return_value={"repo_id": "x/y", "engine": "hf"}), \
             patch.object(runner, "_resolve_model_arg", return_value=("x/y", {"repo_id": "x/y", "engine": "hf"})), \
             patch.object(runner, "load_config", return_value={}):
            with self.assertRaises(ValueError):
                runner.start_video_job(prompt="hi", model="x/y")

        with patch.object(runner, "_ensure_model_available", return_value={"repo_id": "x/y", "engine": None}), \
             patch.object(runner, "_resolve_model_arg", return_value=("x/y", {"repo_id": "x/y", "engine": None})), \
             patch.object(runner, "load_config", return_value={}), \
             patch.object(runner.JOB_MANAGER, "start_job", return_value="vid_stub"):
            self.assertEqual(runner.start_video_job(prompt="hi", model="x/y"), "vid_stub")

    def test_catalog_license_metadata_and_fresh_mac_empty_cache(self) -> None:
        empty_cache = {"downloaded": False, "incomplete": False, "disk_size_bytes": 0, "disk_size_human": "0 B", "local_path": None}
        with patch.object(catalog, "_inspect_repo_cache", return_value=empty_cache), \
             patch.object(catalog, "discover_local_models", return_value=[]):
            models = catalog.scan_hf_cache(omlx_online=False)

        self.assertGreater(len(models), 0)
        by_id = {m["id"]: m for m in models}
        for m in models:
            self.assertFalse(m["downloaded"])
            self.assertIn("license", m)
            self.assertIn("commercial_ok", m)

        self.assertEqual(by_id["AbstractFramework/z-image-turbo-8bit"]["license"], "Apache-2.0")
        self.assertTrue(by_id["AbstractFramework/z-image-turbo-8bit"]["commercial_ok"])
        self.assertEqual(by_id["apple/Sharp"]["license"], "Apple Research")
        self.assertFalse(by_id["apple/Sharp"]["commercial_ok"])
        self.assertFalse(by_id["darknight9121/FLUX.2-klein-base-9B-bucket-uncensored"]["commercial_ok"])


if __name__ == "__main__":
    unittest.main()
