"""Offline regression tests for Wave 3: atomic writes, JobManager retention, storage, upload, path validation."""

from __future__ import annotations

import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import backend
from studio_core import config, runner


class TestWave3StorageAndSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(backend.app, base_url="http://127.0.0.1")

    def test_atomic_write_json_mode_and_no_leftover_tmp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "config.json"
            config.atomic_write_json(target, {"offline_lock": True}, mode=0o600)
            self.assertTrue(target.is_file())
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            tmps = list(Path(td).glob("*.tmp"))
            self.assertEqual(tmps, [])

    def test_job_manager_prunes_completed_jobs_to_cap(self) -> None:
        jm = runner.JobManager()
        now = time.time()
        with jm._lock:
            jm._active_job_id = "active_keep"
            jm._jobs["active_keep"] = {"id": "active_keep", "status": "running", "logs": [], "started_at": now}
            jm._jobs["queued_keep"] = {"id": "queued_keep", "status": "queued", "logs": [], "started_at": now}
            for i in range(120):
                jid = f"done_{i:03d}"
                jm._jobs[jid] = {
                    "id": jid,
                    "status": "done",
                    "logs": [],
                    "started_at": now + i,
                    "finished_at": now + i,
                }
            jm._prune_completed_jobs_locked()
            self.assertIn("active_keep", jm._jobs)
            self.assertIn("queued_keep", jm._jobs)
            done_left = [k for k, v in jm._jobs.items() if v.get("status") == "done"]
            self.assertEqual(len(done_left), jm.MAX_COMPLETED_JOBS)
            self.assertNotIn("done_000", jm._jobs)
            self.assertIn("done_119", jm._jobs)

    def test_storage_summary_and_reclaim_validation(self) -> None:
        s_resp = self.client.get("/api/storage/summary")
        self.assertEqual(s_resp.status_code, 200)
        for key in ("outputs_bytes", "thumbs_bytes", "uploads_bytes", "hf_cache_bytes", "engines_bytes", "disk"):
            self.assertIn(key, s_resp.json())

        bad = self.client.post("/api/storage/reclaim", json={"targets": ["models"]})
        self.assertEqual(bad.status_code, 400)

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            thumbs = td_path / ".thumbs"
            uploads = td_path / "uploads"
            thumbs.mkdir()
            uploads.mkdir()
            (thumbs / "old.jpg").write_bytes(b"jpgdata")
            (uploads / "upload_stale.png").write_bytes(b"pngdata")
            with patch.object(runner, "OUTPUTS_DIR", td_path), \
                 patch.object(runner, "THUMBS_DIR", thumbs), \
                 patch.object(runner, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "HISTORY_PATH", td_path / "history.json"):
                ok = self.client.post("/api/storage/reclaim", json={"targets": ["thumbs", "uploads"]})
            self.assertEqual(ok.status_code, 200, ok.text)
            self.assertGreater(ok.json()["bytes_freed"], 0)
            self.assertFalse((thumbs / "old.jpg").exists())
            self.assertFalse((uploads / "upload_stale.png").exists())

    def test_upload_oversize_returns_413_and_cleans_up(self) -> None:
        before = set(backend.UPLOADS_DIR.glob("upload_*")) if backend.UPLOADS_DIR.exists() else set()
        big_data = b"x" * (backend.MAX_UPLOAD_BYTES + 1024)
        resp = self.client.post("/api/upload", files={"file": ("big.png", big_data, "image/png")})
        self.assertEqual(resp.status_code, 413)
        after = set(backend.UPLOADS_DIR.glob("upload_*")) if backend.UPLOADS_DIR.exists() else set()
        self.assertEqual(before, after)

    def test_config_rejects_system_storage_paths(self) -> None:
        resp1 = self.client.post("/api/config", json={"outputs_dir": "/System/Library"})
        self.assertEqual(resp1.status_code, 400)
        resp2 = self.client.post("/api/config", json={"hf_home": "/etc/hf"})
        self.assertEqual(resp2.status_code, 400)


if __name__ == "__main__":
    unittest.main()
