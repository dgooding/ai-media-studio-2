"""Regression tests: repo_id path-traversal validation in studio_core.catalog (Cycle 004 #1)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from studio_core import catalog


class RepoIdValidationTests(unittest.TestCase):
    def test_invalid_repo_ids_rejected_by_helper(self):
        for bad in ("acme/..", "acme/.", "../evil", "acme/foo/bar", "", "acme", "a b/c", "acme/..\\x"):
            self.assertFalse(catalog._is_valid_repo_id(bad), msg=bad)
        for good in ("acme/demo-model", "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4", "a_b/c.d-e"):
            self.assertTrue(catalog._is_valid_repo_id(good), msg=good)

    def test_add_custom_model_rejects_traversal_segments(self):
        for bad in ("acme/..", "acme/."):
            with self.assertRaises(ValueError):
                catalog.add_custom_model(bad)

    def test_import_discovered_model_rejects_traversal_segments(self):
        for bad in ("../evil", "acme/.."):
            with self.assertRaises(ValueError):
                catalog.import_discovered_model({"repo_id": bad})

    def test_delete_model_cache_rejects_traversal_segments(self):
        for bad in ("acme/.", "acme/.."):
            with self.assertRaises(ValueError):
                catalog.delete_model_cache(bad)

    def test_inspect_repo_cache_rejects_traversal_segments(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            models_dir = tmp / "models"
            hf_dir = tmp / "hf"
            models_dir.mkdir()
            hf_dir.mkdir()
            with mock.patch.object(catalog, "MODELS_DIR", models_dir), mock.patch.object(catalog, "HF_HUB_CACHE", hf_dir):
                for bad in ("acme/..", "acme/."):
                    info = catalog._inspect_repo_cache(bad)
                    self.assertFalse(info["downloaded"], msg=bad)
                    self.assertIsNone(info["local_path"], msg=bad)

    def test_inspect_repo_cache_detects_valid_local_model(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            models_dir = tmp / "models"
            hf_dir = tmp / "hf"
            repo_dir = models_dir / "demo-model"
            repo_dir.mkdir(parents=True)
            hf_dir.mkdir()
            (repo_dir / "model.safetensors").write_bytes(b"0" * 32)
            (repo_dir / "config.json").write_text("{}", encoding="utf-8")
            with mock.patch.object(catalog, "MODELS_DIR", models_dir), mock.patch.object(catalog, "HF_HUB_CACHE", hf_dir):
                info = catalog._inspect_repo_cache("acme/demo-model")
                self.assertTrue(info["downloaded"])
                self.assertEqual(Path(info["local_path"]).resolve(), repo_dir.resolve())

    def test_inspect_repo_cache_skips_symlink_escape_outside_models_dir(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            models_dir = tmp / "models"
            hf_dir = tmp / "hf"
            outside = tmp / "outside"
            models_dir.mkdir()
            hf_dir.mkdir()
            outside.mkdir()
            (outside / "model.safetensors").write_bytes(b"0" * 32)
            (outside / "config.json").write_text("{}", encoding="utf-8")
            (models_dir / "demo-model").symlink_to(outside, target_is_directory=True)
            with mock.patch.object(catalog, "MODELS_DIR", models_dir), mock.patch.object(catalog, "HF_HUB_CACHE", hf_dir):
                info = catalog._inspect_repo_cache("acme/demo-model")
                self.assertFalse(info["downloaded"])


if __name__ == "__main__":
    unittest.main()
