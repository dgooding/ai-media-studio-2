"""Regression tests: catalog cleanup/download safety guards (Cycle 004 Catalog #2)."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from studio_core import catalog
from studio_core import runner as runner_mod


class _FakeJobManager:
    """Stub matching the real JobManager.get_active_job() surface used by catalog."""

    def __init__(self, active: dict | None = None) -> None:
        self._active = active
        self.calls = 0

    def get_active_job(self) -> dict | None:
        self.calls += 1
        return self._active


class RepoIdValidationTests(unittest.TestCase):
    def test_trailing_newline_rejected(self) -> None:
        self.assertFalse(catalog._is_valid_repo_id("acme/model\n"))
        self.assertFalse(catalog._is_valid_repo_id("acme/model\r\n"))
        self.assertFalse(catalog._is_valid_repo_id("acme/mo\ndel"))
        self.assertTrue(catalog._is_valid_repo_id("acme/model"))

    def test_add_custom_model_none_and_blank_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            catalog.add_custom_model(None)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            catalog.add_custom_model("   ")

    def test_delete_model_cache_embedded_newline_rejected(self) -> None:
        # Leading/trailing whitespace is stripped, but an embedded newline must still fail validation.
        with self.assertRaises(ValueError):
            catalog.delete_model_cache("acme/mo\ndel")


class CleanIncompleteDownloadsTests(unittest.TestCase):
    def test_fresh_incomplete_skipped_and_stale_deleted(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td) / "hf_hub"
            blobs = cache_dir / "models--acme--demo" / "blobs"
            blobs.mkdir(parents=True)
            now = time.time()
            fresh = blobs / "fresh.incomplete"
            fresh.write_bytes(b"x" * 16)
            stale = blobs / "stale.incomplete"
            stale.write_bytes(b"x" * 64)
            old = now - 3600
            os.utime(stale, (old, old))

            with mock.patch.object(catalog, "HF_HUB_CACHE", cache_dir):
                res = catalog.clean_incomplete_downloads()
                self.assertEqual(res["removed"], 1)
                self.assertEqual(res["bytes_freed"], 64)
                self.assertEqual(res["mb_freed"], round(64 / (1024 * 1024), 2))
                self.assertEqual(res["skipped_active"], 1)
                self.assertFalse(stale.exists())
                self.assertTrue(fresh.exists())

                # Explicit zero grace removes the fresh blob as well.
                res2 = catalog.clean_incomplete_downloads(min_age_sec=0)
                self.assertEqual(res2["removed"], 1)
                self.assertEqual(res2["skipped_active"], 0)
                self.assertFalse(fresh.exists())

    def test_custom_min_age_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td) / "hf_hub"
            blobs = cache_dir / "models--acme--demo" / "blobs"
            blobs.mkdir(parents=True)
            p = blobs / "mid.incomplete"
            p.write_bytes(b"x" * 8)
            ts = time.time() - 30
            os.utime(p, (ts, ts))

            with mock.patch.object(catalog, "HF_HUB_CACHE", cache_dir):
                res = catalog.clean_incomplete_downloads(min_age_sec=60)
                self.assertEqual(res["removed"], 0)
                self.assertEqual(res["skipped_active"], 1)
                self.assertTrue(p.exists())
                res2 = catalog.clean_incomplete_downloads(min_age_sec=10)
                self.assertEqual(res2["removed"], 1)
                self.assertFalse(p.exists())


class DeleteModelCacheSafetyTests(unittest.TestCase):
    def _setup(self, td: str, incomplete_age: float | None) -> tuple[Path, Path, Path]:
        tmp = Path(td)
        hf_dir = tmp / "hf"
        models_dir = tmp / "models"
        models_dir.mkdir()
        repo_dir = hf_dir / "models--acme--demo"
        blobs = repo_dir / "blobs"
        blobs.mkdir(parents=True)
        (blobs / "weights.bin").write_bytes(b"0" * 32)
        if incomplete_age is not None:
            inc = blobs / "ab.incomplete"
            inc.write_bytes(b"partial")
            ts = time.time() - incomplete_age
            os.utime(inc, (ts, ts))
        return hf_dir, models_dir, repo_dir

    def test_refuses_when_fresh_incomplete_present(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hf_dir, models_dir, repo_dir = self._setup(td, incomplete_age=0.0)
            with mock.patch.object(catalog, "HF_HUB_CACHE", hf_dir), mock.patch.object(catalog, "MODELS_DIR", models_dir):
                with self.assertRaises(RuntimeError) as ctx:
                    catalog.delete_model_cache("acme/demo")
                self.assertIn("incomplete", str(ctx.exception).lower())
                self.assertTrue(repo_dir.exists())

    def test_refuses_when_active_job_running(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hf_dir, models_dir, repo_dir = self._setup(td, incomplete_age=3600.0)
            fake = _FakeJobManager({"id": "j1", "kind": "download", "summary": "Download acme/demo"})
            with (
                mock.patch.object(catalog, "HF_HUB_CACHE", hf_dir),
                mock.patch.object(catalog, "MODELS_DIR", models_dir),
                mock.patch.object(runner_mod, "JOB_MANAGER", fake),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    catalog.delete_model_cache("acme/demo")
                self.assertIn("active", str(ctx.exception).lower())
                self.assertEqual(fake.calls, 1)
                self.assertTrue(repo_dir.exists())

    def test_succeeds_when_idle_and_incomplete_stale(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hf_dir, models_dir, repo_dir = self._setup(td, incomplete_age=3600.0)
            local_dir = models_dir / "demo"
            local_dir.mkdir()
            (local_dir / "model.safetensors").write_bytes(b"0" * 16)
            fake = _FakeJobManager(None)
            with (
                mock.patch.object(catalog, "HF_HUB_CACHE", hf_dir),
                mock.patch.object(catalog, "MODELS_DIR", models_dir),
                mock.patch.object(runner_mod, "JOB_MANAGER", fake),
            ):
                res = catalog.delete_model_cache("acme/demo")
                self.assertEqual(res["repo_id"], "acme/demo")
                self.assertGreater(res["freed_bytes"], 0)
                self.assertEqual(len(res["removed"]), 2)
                self.assertFalse(repo_dir.exists())
                self.assertFalse(local_dir.exists())
                # One check up front plus one re-check per removed target (TOCTOU guard).
                self.assertEqual(fake.calls, 1 + len(res["removed"]))

    def test_succeeds_when_idle_and_no_incomplete(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hf_dir, models_dir, repo_dir = self._setup(td, incomplete_age=None)
            with mock.patch.object(catalog, "HF_HUB_CACHE", hf_dir), mock.patch.object(catalog, "MODELS_DIR", models_dir):
                res = catalog.delete_model_cache("acme/demo")
                self.assertEqual(res["repo_id"], "acme/demo")
                self.assertFalse(repo_dir.exists())

    def test_real_job_manager_exposes_get_active_job(self) -> None:
        self.assertTrue(callable(getattr(runner_mod.JOB_MANAGER, "get_active_job", None)))


if __name__ == "__main__":
    unittest.main()
