"""Regression tests for corrupt config.json safety (no silent overwrite)."""

from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio_core import config


class ConfigCorruptSafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.cfg_path = self.tmp_path / "config.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _backups(self) -> list[Path]:
        return sorted(self.tmp_path.glob("config.json.corrupt.*.bak"))

    def _assert_readonly_defaults(self, cfg: dict, expected: dict) -> None:
        self.assertIsInstance(cfg, dict)
        self.assertEqual(cfg.get("outputs_dir"), expected.get("outputs_dir", ""))
        self.assertEqual(cfg.get("total_ram_gb"), expected["total_ram_gb"])
        self.assertEqual(cfg.get("offline_lock"), True)

    def test_corrupt_json_returns_defaults_untouched_no_backups(self) -> None:
        raw = b'{"outputs_dir": "/Users/someone/private", "omlx_admin_token": "secret-token"'
        self.cfg_path.write_bytes(raw)
        defaults = config.default_config()
        with patch.object(config, "CONFIG_PATH", self.cfg_path), \
             patch.object(config, "save_config", side_effect=AssertionError("must not save")):
            for _ in range(4):
                cfg = config.load_config()
                self._assert_readonly_defaults(cfg, defaults)
        self.assertEqual(self.cfg_path.read_bytes(), raw)
        self.assertEqual(self._backups(), [])

    def test_non_dict_json_returns_defaults_untouched_no_backups(self) -> None:
        defaults = config.default_config()
        for raw in (b'["not", "a", "dict"]', b'"just a string"', b"42", b"null"):
            with self.subTest(raw=raw):
                self.cfg_path.write_bytes(raw)
                with patch.object(config, "CONFIG_PATH", self.cfg_path), \
                     patch.object(config, "save_config", side_effect=AssertionError("must not save")):
                    for _ in range(3):
                        cfg = config.load_config()
                        self._assert_readonly_defaults(cfg, defaults)
                self.assertEqual(self.cfg_path.read_bytes(), raw)
                self.assertEqual(self._backups(), [])

    def test_read_oserror_returns_defaults_untouched_no_backups(self) -> None:
        raw = b'{"outputs_dir": "/Volumes/SSD/Out", "omlx_admin_token": "keep-me"'
        self.cfg_path.write_bytes(raw)
        defaults = config.default_config()
        with patch.object(config, "CONFIG_PATH", self.cfg_path), \
             patch.object(config, "save_config", side_effect=AssertionError("must not save")), \
             patch.object(Path, "read_text", side_effect=OSError("permission denied")):
            for _ in range(3):
                cfg = config.load_config()
                self._assert_readonly_defaults(cfg, defaults)
        self.assertEqual(self.cfg_path.read_bytes(), raw)
        self.assertEqual(self._backups(), [])

    def test_symlink_config_returns_defaults_without_reading_or_overwriting(self) -> None:
        target = self.tmp_path / "real-config.json"
        raw = json.dumps({
            "outputs_dir": "/Volumes/SSD/Real",
            "hf_home": "/Volumes/SSD/HF",
            "omlx_admin_token": "symlink-secret",
        }).encode("utf-8")
        target.write_bytes(raw)
        self.cfg_path.symlink_to(target)
        defaults = config.default_config()
        with patch.object(config, "CONFIG_PATH", self.cfg_path), \
             patch.object(Path, "read_text", side_effect=AssertionError("must not read symlink")):
            cfg = config.load_config()
        self._assert_readonly_defaults(cfg, defaults)
        self.assertTrue(self.cfg_path.is_symlink())
        self.assertEqual(self.cfg_path.read_bytes(), raw)
        self.assertEqual(target.read_bytes(), raw)
        self.assertEqual(self._backups(), [])

    def test_fresh_install_creates_0600_config(self) -> None:
        self.assertFalse(self.cfg_path.exists())
        with patch.object(config, "CONFIG_PATH", self.cfg_path):
            cfg = config.load_config()
        self.assertTrue(self.cfg_path.is_file())
        self.assertFalse(self.cfg_path.is_symlink())
        self.assertEqual(stat.S_IMODE(self.cfg_path.stat().st_mode), 0o600)
        on_disk = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk["total_ram_gb"], cfg["total_ram_gb"])
        self.assertEqual(self._backups(), [])

    def test_save_over_corrupt_writes_0600_backup_with_exact_bytes(self) -> None:
        corrupt = b'{"outputs_dir": "/Volumes/SSD/Keep", "omlx_admin_token": "\xff\xfe-broken'
        self.cfg_path.write_bytes(corrupt)
        with patch.object(config, "CONFIG_PATH", self.cfg_path):
            config.save_config({"port": 7999, "outputs_dir": "/Volumes/SSD/New"})
        backups = self._backups()
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), corrupt)
        self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.cfg_path.stat().st_mode), 0o600)
        saved = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["port"], 7999)
        self.assertEqual(saved["outputs_dir"], "/Volumes/SSD/New")

    def test_save_over_valid_creates_no_corrupt_backup(self) -> None:
        self.cfg_path.write_text(json.dumps({"port": 7860}), encoding="utf-8")
        with patch.object(config, "CONFIG_PATH", self.cfg_path):
            config.save_config({"port": 7861})
        self.assertEqual(self._backups(), [])
        self.assertEqual(json.loads(self.cfg_path.read_text(encoding="utf-8"))["port"], 7861)
        self.assertEqual(stat.S_IMODE(self.cfg_path.stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
