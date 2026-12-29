"""Regression tests: catalog.py corruption, race, symlink and null-safety hardening (Cycle 008 #1).

Every test is strictly isolated: models.json, the HF hub cache and the studio models
directory are redirected into a TemporaryDirectory via mock.patch + addCleanup, and the
job manager is stubbed. The real models.json, outputs/ and sys.modules are never touched.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from studio_core import catalog


class _FakeJobManager:
    """Stub matching the real JobManager.get_active_job() surface used by catalog."""

    def __init__(self, active: dict | None = None) -> None:
        self._active = active
        self.calls = 0

    def get_active_job(self) -> dict | None:
        self.calls += 1
        return self._active


class CatalogIsolationTestCase(unittest.TestCase):
    """Base: redirects every on-disk path catalog touches into a temp dir."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.models_json = self.tmp / "models.json"
        self.models_dir = self.tmp / "models"
        self.hf_cache = self.tmp / "hf-cache"
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.hf_cache.mkdir(parents=True, exist_ok=True)

        for name, value in (
            ("MODELS_JSON_PATH", self.models_json),
            ("MODELS_DIR", self.models_dir),
            ("HF_HUB_CACHE", self.hf_cache),
        ):
            patcher = mock.patch.object(catalog, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.job_manager = _FakeJobManager()
        import sys

        import studio_core.runner as runner_mod

        runner_patcher = mock.patch.object(runner_mod, "JOB_MANAGER", self.job_manager)
        runner_patcher.start()
        self.addCleanup(runner_patcher.stop)
        self.assertTrue(hasattr(runner_mod, "JOB_MANAGER"))
        self.assertTrue(sys.modules.get("studio_core.runner") is runner_mod)

    def write_raw(self, text: str) -> None:
        self.models_json.write_text(text, encoding="utf-8")

    def corrupt_backups(self) -> list[Path]:
        return sorted(self.tmp.glob("models.json.corrupt.*.bak"))


class CorruptCatalogTests(CatalogIsolationTestCase):
    def test_corrupt_json_returns_defaults_without_overwrite(self) -> None:
        raw = "{ this is not json"
        self.write_raw(raw)
        result = catalog.load_catalog()
        self.assertEqual(len(result), len(catalog.DEFAULT_CATALOG))
        self.assertEqual(self.models_json.read_text(encoding="utf-8"), raw)
        self.assertEqual(self.corrupt_backups(), [])

    def test_non_list_root_returns_defaults_without_overwrite(self) -> None:
        raw = '{"id": "acme/model"}'
        self.write_raw(raw)
        result = catalog.load_catalog()
        self.assertEqual(len(result), len(catalog.DEFAULT_CATALOG))
        self.assertEqual(self.models_json.read_text(encoding="utf-8"), raw)

    def test_symlink_returns_defaults_and_never_writes_target(self) -> None:
        target = self.tmp / "real-models.json"
        target.write_text("[]", encoding="utf-8")
        os.symlink(target, self.models_json)
        result = catalog.load_catalog()
        self.assertEqual(len(result), len(catalog.DEFAULT_CATALOG))
        self.assertEqual(target.read_text(encoding="utf-8"), "[]")
        self.assertTrue(self.models_json.is_symlink())

    def test_stray_non_dict_entries_are_skipped(self) -> None:
        self.write_raw(json.dumps(["junk", 42, None, {"id": "acme/custom", "repo_id": "acme/custom"}]))
        result = catalog.load_catalog()
        ids = [e.get("id") for e in result]
        self.assertIn("acme/custom", ids)
        self.assertNotIn("junk", ids)

    def test_save_over_corrupt_creates_0600_backup_with_exact_bytes(self) -> None:
        raw = "{ broken"
        self.write_raw(raw)
        catalog.save_catalog([{"id": "acme/model", "repo_id": "acme/model"}])
        backups = self.corrupt_backups()
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), raw.encode("utf-8"))
        self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o600)

    def test_save_over_non_list_creates_backup(self) -> None:
        self.write_raw('{"nope": true}')
        catalog.save_catalog([{"id": "acme/model", "repo_id": "acme/model"}])
        self.assertEqual(len(self.corrupt_backups()), 1)

    def test_valid_list_overwrite_creates_no_backup(self) -> None:
        self.write_raw(json.dumps([{"id": "acme/model", "repo_id": "acme/model"}]))
        catalog.save_catalog([{"id": "acme/other", "repo_id": "acme/other"}])
        self.assertEqual(self.corrupt_backups(), [])

    def test_fresh_install_seed_failure_is_swallowed(self) -> None:
        with mock.patch.object(catalog, "atomic_write_json", side_effect=OSError("read-only fs")):
            result = catalog.load_catalog()
        self.assertEqual(len(result), len(catalog.DEFAULT_CATALOG))


class MissingRepoIdTests(CatalogIsolationTestCase):
    def test_entry_without_repo_id_survives_load_and_scan(self) -> None:
        self.write_raw(json.dumps([{"id": "acme/no-repo", "name": "No Repo"}]))
        loaded = catalog.load_catalog()
        self.assertIn("acme/no-repo", [e.get("id") for e in loaded])

        with mock.patch.object(catalog, "check_hf_token", return_value=False), \
             mock.patch.object(catalog, "detect_system_memory_gb", return_value=64):
            scanned = catalog.scan_hf_cache(omlx_online=False)
        repo_ids = [e.get("repo_id") for e in scanned]
        self.assertIn("acme/no-repo", repo_ids)
        for item in scanned:
            self.assertTrue(item.get("repo_id"))

    def test_get_model_entry_by_id_and_repo(self) -> None:
        self.write_raw(json.dumps([{"id": "acme/only-id", "name": "Only Id"}]))
        with mock.patch.object(catalog, "check_hf_token", return_value=False), \
             mock.patch.object(catalog, "detect_system_memory_gb", return_value=64):
            entry = catalog.get_model_entry("acme/only-id")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["repo_id"], "acme/only-id")
        self.assertIsNone(catalog.get_model_entry(""))
        self.assertIsNone(catalog.get_model_entry("nobody/here"))

    def test_discover_hf_models_tolerates_missing_repo_id(self) -> None:
        self.write_raw(json.dumps([{"id": "acme/no-repo", "name": "No Repo"}]))
        payload = [{"id": "acme/found", "downloads": 5, "likes": 1}]
        with mock.patch.object(catalog, "check_hf_token", return_value=False), \
             mock.patch.object(catalog, "detect_system_memory_gb", return_value=64), \
             mock.patch.object(catalog, "_infer_repo_metadata", return_value={"engine": "mlx-gen", "role": "checkpoint", "family": "z-image", "supports_audio": False}), \
             mock.patch.object(catalog, "compute_hardware_fit", return_value={"hw_fit": "fits"}), \
             mock.patch.object(catalog.httpx, "Client") as client_cls:
            client_cls.return_value.__enter__.return_value.get.return_value.json.return_value = payload
            client_cls.return_value.__enter__.return_value.get.return_value.raise_for_status.return_value = None
            results = catalog.discover_hf_models(preset="all", query="zzz", limit=5, omlx_online=False)
        self.assertEqual([r["repo_id"] for r in results], ["acme/found"])

    def test_discover_hf_models_skips_entries_without_id(self) -> None:
        """Verify entries without an 'id' key are silently skipped, not crash with KeyError."""
        self.write_raw(json.dumps([{"id": "acme/no-repo", "name": "No Repo"}]))
        payload = [
            {"id": "acme/found", "downloads": 5, "likes": 1},
            {"name": "no-id-entry", "downloads": 2, "likes": 0},  # missing "id"
            {"id": "acme/also-found", "downloads": 3, "likes": 2},
        ]
        with mock.patch.object(catalog, "check_hf_token", return_value=False), \
             mock.patch.object(catalog, "detect_system_memory_gb", return_value=64), \
             mock.patch.object(catalog, "_infer_repo_metadata", return_value={"engine": "mlx-gen", "role": "checkpoint", "family": "z-image", "supports_audio": False}), \
             mock.patch.object(catalog, "compute_hardware_fit", return_value={"hw_fit": "fits"}), \
             mock.patch.object(catalog.httpx, "Client") as client_cls:
            client_cls.return_value.__enter__.return_value.get.return_value.json.return_value = payload
            client_cls.return_value.__enter__.return_value.get.return_value.raise_for_status.return_value = None
            results = catalog.discover_hf_models(preset="all", query="zzz", limit=10, omlx_online=False)
        repo_ids = [r["repo_id"] for r in results]
        self.assertIn("acme/found", repo_ids)
        self.assertIn("acme/also-found", repo_ids)
        self.assertNotIn("no-id-entry", repo_ids)


class ConcurrentAddTests(CatalogIsolationTestCase):
    def test_concurrent_add_custom_model_preserves_all_entries(self) -> None:
        self.write_raw("[]")
        errors: list[BaseException] = []
        barrier = threading.Barrier(8)

        def worker(idx: int) -> None:
            try:
                barrier.wait()
                catalog.add_custom_model(f"acme/model-{idx}", family="z-image", entry_type="Unfiltered Model")
            except BaseException as exc:  # pragma: no cover - failure path
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        self.assertEqual(errors, [])
        saved = json.loads(self.models_json.read_text(encoding="utf-8"))
        ids = {e["id"] for e in saved if e.get("custom")}
        self.assertEqual(ids, {f"acme/model-{i}" for i in range(8)})


class NullMetadataTests(CatalogIsolationTestCase):
    def test_null_downloads_and_likes_do_not_crash(self) -> None:
        self.write_raw("[]")
        payload = [{"id": "acme/nulls", "downloads": None, "likes": None}]
        with mock.patch.object(catalog, "detect_system_memory_gb", return_value=64), \
             mock.patch.object(catalog, "_infer_repo_metadata", return_value={"engine": "mlx-gen", "role": "checkpoint", "family": "z-image", "supports_audio": False}), \
             mock.patch.object(catalog, "compute_hardware_fit", return_value={"hw_fit": "fits"}), \
             mock.patch.object(catalog.httpx, "Client") as client_cls:
            client_cls.return_value.__enter__.return_value.get.return_value.json.return_value = payload
            client_cls.return_value.__enter__.return_value.get.return_value.raise_for_status.return_value = None
            results = catalog.discover_hf_models(preset="all", query="zzz", limit=5, omlx_online=False)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["downloads"], 0)
        self.assertEqual(results[0]["likes"], 0)
        self.assertIn("0 downloads", results[0]["description"])

    def test_non_list_and_non_dict_payloads_are_ignored(self) -> None:
        self.write_raw("[]")
        with mock.patch.object(catalog, "detect_system_memory_gb", return_value=64), \
             mock.patch.object(catalog.httpx, "Client") as client_cls:
            get = client_cls.return_value.__enter__.return_value.get.return_value
            get.raise_for_status.return_value = None
            get.json.return_value = {"error": "not a list"}
            self.assertEqual(catalog.discover_hf_models(preset="all", query="zzz", omlx_online=False), [])
            get.json.return_value = ["junk", 7, None]
            self.assertEqual(catalog.discover_hf_models(preset="all", query="zzz", omlx_online=False), [])


class DeleteCacheSafetyTests(CatalogIsolationTestCase):
    def _make_hf_target(self, repo_id: str) -> Path:
        target = self.hf_cache / f"models--{repo_id.replace('/', '--')}"
        (target / "blobs").mkdir(parents=True, exist_ok=True)
        (target / "blobs" / "model.safetensors").write_bytes(b"x" * 16)
        return target

    def test_blocks_on_fresh_incomplete_in_models_dir_leaf(self) -> None:
        leaf = self.models_dir / "mymodel"
        leaf.mkdir(parents=True, exist_ok=True)
        (leaf / "partial.incomplete").write_bytes(b"x" * 8)
        with self.assertRaises(RuntimeError) as ctx:
            catalog.delete_model_cache("acme/mymodel")
        self.assertIn("in progress", str(ctx.exception))
        self.assertTrue(leaf.exists())

    def test_blocks_on_active_job(self) -> None:
        self._make_hf_target("acme/active")
        self.job_manager._active = {"id": "job-1", "kind": "render", "summary": "rendering"}
        with self.assertRaises(RuntimeError) as ctx:
            catalog.delete_model_cache("acme/active")
        self.assertIn("job is active", str(ctx.exception))
        self.assertTrue((self.hf_cache / "models--acme--active").exists())

    def test_rechecks_job_immediately_before_removal(self) -> None:
        target = self._make_hf_target("acme/racy")
        self.assertIsNone(self.job_manager.get_active_job())
        self.job_manager._active = {"id": "job-2", "kind": "download"}
        with self.assertRaises(RuntimeError):
            catalog.delete_model_cache("acme/racy")
        self.assertTrue(target.exists())

    def test_refuses_symlinked_cache_path(self) -> None:
        outside = self.tmp / "outside"
        outside.mkdir(parents=True, exist_ok=True)
        os.symlink(outside, self.hf_cache / "models--acme--linked")
        with self.assertRaises(RuntimeError) as ctx:
            catalog.delete_model_cache("acme/linked")
        self.assertIn("symlink", str(ctx.exception))
        self.assertTrue(outside.exists())

    def test_deletes_clean_cache_and_reports_freed(self) -> None:
        target = self._make_hf_target("acme/clean")
        result = catalog.delete_model_cache("acme/clean")
        self.assertEqual(result["repo_id"], "acme/clean")
        self.assertGreater(result["freed_bytes"], 0)
        self.assertFalse(target.exists())


class InspectRepoCacheTests(CatalogIsolationTestCase):
    def test_vanished_snapshot_dir_is_skipped(self) -> None:
        repo_dir = self.hf_cache / "models--acme--ghost"
        snaps = repo_dir / "snapshots"
        snaps.mkdir(parents=True, exist_ok=True)
        ghost = snaps / "abc123"
        ghost.mkdir()

        real_stat = Path.stat
        real_is_dir = Path.is_dir

        def flaky_stat(self: Path, **kwargs: object) -> os.stat_result:
            if self == ghost:
                raise FileNotFoundError(2, "No such file or directory")
            return real_stat(self, **kwargs)

        with mock.patch.object(Path, "stat", flaky_stat), \
             mock.patch.object(Path, "is_dir", lambda self: real_is_dir(self) and self != ghost):
            info = catalog._inspect_repo_cache("acme/ghost")
        self.assertFalse(info["downloaded"])
        self.assertEqual(info["disk_size_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
