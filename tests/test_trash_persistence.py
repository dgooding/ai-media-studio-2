"""Offline regression tests for trash pruning, restore validation, and index persistence.

Cycle 003 Backend #4: trash pruning could orphan index entries, restore could resurrect
dangling history entries when the trash file was missing/escaped, and >100 deletes
orphaned overflow files on disk. All tests run in temp dirs; no user files are touched.
"""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from studio_core import runner


class TrashPersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        self.outputs = self.root / "outputs"
        self.trash = self.outputs / ".trash"
        self.thumbs = self.outputs / ".thumbs"
        self.outputs.mkdir(parents=True)
        self.trash.mkdir(parents=True)
        self.thumbs.mkdir(parents=True)
        self.history_path = self.outputs / "history.json"

        self._patches = [
            mock.patch.object(runner, "OUTPUTS_DIR", self.outputs),
            mock.patch.object(runner, "TRASH_DIR", self.trash),
            mock.patch.object(runner, "THUMBS_DIR", self.thumbs),
            mock.patch.object(runner, "HISTORY_PATH", self.history_path),
            mock.patch.object(runner, "write_spotlight_comment"),
            mock.patch.object(runner, "studio_db"),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self) -> None:
        for p in reversed(self._patches):
            p.stop()
        self._td.cleanup()

    def _write_index(self, entries: list[dict]) -> None:
        (self.trash / "index.json").write_text(json.dumps(entries), encoding="utf-8")

    def _read_index(self) -> list[dict]:
        return json.loads((self.trash / "index.json").read_text(encoding="utf-8"))

    def test_expired_pruning_persists_index_and_skips_escaped_paths(self) -> None:
        expired_file = self.trash / "old.png"
        expired_file.write_bytes(b"old")
        fresh_file = self.trash / "fresh.png"
        fresh_file.write_bytes(b"fresh")
        outside_file = self.root / "outside.png"
        outside_file.write_bytes(b"outside")

        now = time.time()
        self._write_index(
            [
                {
                    "id": "old",
                    "trash_path": str(expired_file),
                    "deleted_ts": now - 60 * 86400,
                    "item": {"id": "old"},
                },
                {
                    "id": "escaped",
                    "trash_path": str(outside_file),
                    "deleted_ts": now - 60 * 86400,
                    "item": {"id": "escaped"},
                },
                {
                    "id": "fresh",
                    "trash_path": str(fresh_file),
                    "deleted_ts": now,
                    "item": {"id": "fresh"},
                },
            ]
        )

        kept = runner.list_trash_items()

        self.assertEqual([e["id"] for e in kept], ["fresh"])
        self.assertFalse(expired_file.exists())
        self.assertTrue(outside_file.exists(), "escaped trash_path must never be unlinked")
        self.assertEqual([e["id"] for e in self._read_index()], ["fresh"])

    def test_restore_rejects_missing_trash_file_and_removes_stale_entry(self) -> None:
        self.history_path.write_text("[]", encoding="utf-8")
        self._write_index(
            [
                {
                    "id": "missing",
                    "trash_path": str(self.trash / "gone.png"),
                    "deleted_ts": time.time(),
                    "item": {"id": "missing", "output_path": str(self.outputs / "gone.png")},
                }
            ]
        )

        with self.assertRaisesRegex(ValueError, "Trash file missing: missing"):
            runner.restore_history_item("missing")

        self.assertEqual(runner.load_history(), [])
        self.assertEqual(self._read_index(), [])

    def test_restore_rejects_escaped_trash_file_and_removes_stale_entry(self) -> None:
        self.history_path.write_text("[]", encoding="utf-8")
        outside_file = self.root / "escaped.png"
        outside_file.write_bytes(b"keep-me")
        self._write_index(
            [
                {
                    "id": "escaped",
                    "trash_path": str(outside_file),
                    "deleted_ts": time.time(),
                    "item": {"id": "escaped", "output_path": str(self.outputs / "escaped.png")},
                }
            ]
        )

        with self.assertRaisesRegex(ValueError, "Trash file missing: escaped"):
            runner.restore_history_item("escaped")

        self.assertTrue(outside_file.exists(), "escaped file must not be moved")
        self.assertFalse((self.outputs / "escaped.png").exists())
        self.assertEqual(runner.load_history(), [])
        self.assertEqual(self._read_index(), [])

    def test_restore_rejects_empty_output_path_and_removes_stale_entry(self) -> None:
        self.history_path.write_text("[]", encoding="utf-8")
        for entry_id, output_path in (("empty", ""), ("whitespace", "   ")):
            trash_file = self.trash / f"{entry_id}.png"
            trash_file.write_bytes(b"image-bytes")
            self._write_index(
                [
                    {
                        "id": entry_id,
                        "trash_path": str(trash_file),
                        "deleted_ts": time.time(),
                        "item": {"id": entry_id, "output_path": output_path},
                    }
                ]
            )

            with self.assertRaisesRegex(ValueError, f"Trash file missing: {entry_id}"):
                runner.restore_history_item(entry_id)

            self.assertTrue(trash_file.is_file(), "trash file must not be moved on empty output_path")
            self.assertEqual(runner.load_history(), [])
            self.assertEqual(self._read_index(), [])

    def test_eviction_over_100_unlinks_dropped_trash_files(self) -> None:
        now = time.time()
        entries = []
        for i in range(100):
            fp = self.trash / f"item_{i}.png"
            fp.write_bytes(b"x")
            entries.append(
                {
                    "id": f"item_{i}",
                    "trash_path": str(fp),
                    "deleted_ts": now,
                    "item": {"id": f"item_{i}", "output_path": str(self.outputs / f"item_{i}.png")},
                }
            )
        self._write_index(entries)

        new_output = self.outputs / "new.png"
        new_output.write_bytes(b"new-bytes")
        new_item = {"id": "new", "output_path": str(new_output)}
        self.history_path.write_text(json.dumps([new_item]), encoding="utf-8")

        result = runner.delete_history_item("new")
        self.assertTrue(result["restorable"])

        idx = self._read_index()
        self.assertEqual(len(idx), 100)
        self.assertEqual(idx[0]["id"], "new")
        # item_99 was the oldest (tail) and should be dropped + its file unlinked.
        self.assertNotIn("item_99", [e["id"] for e in idx])
        self.assertFalse((self.trash / "item_99.png").exists())
        self.assertTrue((self.trash / "item_0.png").exists())
        self.assertTrue((self.trash / "new_new.png").exists())

    def test_restore_rejects_orig_path_outside_outputs(self) -> None:
        self.history_path.write_text("[]", encoding="utf-8")
        trash_file = self.trash / "escaped_orig.png"
        trash_file.write_bytes(b"image-bytes")
        self._write_index(
            [
                {
                    "id": "esc1",
                    "trash_path": str(trash_file),
                    "deleted_ts": time.time(),
                    "item": {"id": "esc1", "output_path": str(self.root / "escaped.png")},
                }
            ]
        )

        with self.assertRaisesRegex(ValueError, "Invalid restore target: esc1"):
            runner.restore_history_item("esc1")

        self.assertTrue(trash_file.is_file(), "trash file must not be moved on invalid target")
        self.assertFalse((self.root / "escaped.png").exists())
        self.assertEqual(runner.load_history(), [])
        self.assertEqual(self._read_index(), [])

    def test_restore_rejects_orig_path_targeting_history_file(self) -> None:
        self.history_path.write_text("[]", encoding="utf-8")
        trash_file = self.trash / "hist.png"
        trash_file.write_bytes(b"image-bytes")
        self._write_index(
            [
                {
                    "id": "hist1",
                    "trash_path": str(trash_file),
                    "deleted_ts": time.time(),
                    "item": {"id": "hist1", "output_path": str(self.history_path)},
                }
            ]
        )

        with self.assertRaisesRegex(ValueError, "Invalid restore target: hist1"):
            runner.restore_history_item("hist1")

        self.assertTrue(trash_file.is_file())
        self.assertEqual(self.history_path.read_text(encoding="utf-8"), "[]")
        self.assertEqual(self._read_index(), [])

    def test_restore_rejects_orig_path_inside_trash_dir(self) -> None:
        self.history_path.write_text("[]", encoding="utf-8")
        trash_file = self.trash / "nested.png"
        trash_file.write_bytes(b"image-bytes")
        target_in_trash = self.trash / "evil_target.png"
        self._write_index(
            [
                {
                    "id": "trash1",
                    "trash_path": str(trash_file),
                    "deleted_ts": time.time(),
                    "item": {"id": "trash1", "output_path": str(target_in_trash)},
                }
            ]
        )

        with self.assertRaisesRegex(ValueError, "Invalid restore target: trash1"):
            runner.restore_history_item("trash1")

        self.assertTrue(trash_file.is_file())
        self.assertFalse(target_in_trash.exists())
        self.assertEqual(runner.load_history(), [])
        self.assertEqual(self._read_index(), [])

    def test_restore_rejects_symlink_trash_path(self) -> None:
        self.history_path.write_text("[]", encoding="utf-8")
        real_file = self.trash / "real.png"
        real_file.write_bytes(b"image-bytes")
        link = self.trash / "link.png"
        link.symlink_to(real_file)
        self._write_index(
            [
                {
                    "id": "sym1",
                    "trash_path": str(link),
                    "deleted_ts": time.time(),
                    "item": {"id": "sym1", "output_path": str(self.outputs / "sym1.png")},
                }
            ]
        )

        self.assertIsNone(runner._resolve_trash_file(str(link)))
        with self.assertRaisesRegex(ValueError, "Trash file missing: sym1"):
            runner.restore_history_item("sym1")

        self.assertTrue(real_file.is_file())
        self.assertFalse((self.outputs / "sym1.png").exists())
        self.assertEqual(self._read_index(), [])

    def test_restore_rejects_trash_path_targeting_index_json(self) -> None:
        self.history_path.write_text("[]", encoding="utf-8")
        index_file = self.trash / "index.json"
        index_file.write_text(
            json.dumps(
                [
                    {
                        "id": "idx1",
                        "trash_path": str(index_file),
                        "deleted_ts": time.time(),
                        "item": {"id": "idx1", "output_path": str(self.outputs / "idx1.png")},
                    }
                ]
            ),
            encoding="utf-8",
        )

        self.assertIsNone(runner._resolve_trash_file(str(index_file)))
        with self.assertRaisesRegex(ValueError, "Trash file missing: idx1"):
            runner.restore_history_item("idx1")

        self.assertTrue(index_file.is_file(), "trash index must never be moved")
        self.assertFalse((self.outputs / "idx1.png").exists())
        self.assertEqual(self._read_index(), [])

    def test_corrupt_deleted_ts_kept_without_crash(self) -> None:
        good_file = self.trash / "corrupt.png"
        good_file.write_bytes(b"keep")
        self._write_index(
            [
                {
                    "id": "corrupt",
                    "trash_path": str(good_file),
                    "deleted_ts": "not-a-number",
                    "item": {"id": "corrupt"},
                },
                {
                    "id": "nonfinite",
                    "trash_path": str(self.trash / "nan.png"),
                    "deleted_ts": "nan",
                    "item": {"id": "nonfinite"},
                },
            ]
        )

        kept = runner.list_trash_items()

        self.assertEqual([e["id"] for e in kept], ["corrupt", "nonfinite"])
        self.assertTrue(good_file.is_file(), "corrupt timestamp must keep the entry conservatively")

    def test_zero_deleted_ts_is_pruned_as_expired(self) -> None:
        zero_file = self.trash / "zero.png"
        zero_file.write_bytes(b"old")
        self._write_index(
            [
                {
                    "id": "zero",
                    "trash_path": str(zero_file),
                    "deleted_ts": 0,
                    "item": {"id": "zero"},
                }
            ]
        )

        kept = runner.list_trash_items()

        self.assertEqual(kept, [])
        self.assertFalse(zero_file.exists(), "deleted_ts=0 must be treated as expired, not now")
        self.assertEqual(self._read_index(), [])

    def test_soft_delete_and_restore_roundtrip(self) -> None:
        orig = self.outputs / "roundtrip.png"
        orig.write_bytes(b"image-bytes")
        item = {"id": "rt1", "output_path": str(orig), "prompt": "a red bicycle"}
        self.history_path.write_text(json.dumps([item]), encoding="utf-8")

        deleted = runner.delete_history_item("rt1")
        self.assertTrue(deleted["restorable"])
        self.assertFalse(orig.exists())
        self.assertEqual(runner.load_history(), [])
        idx = self._read_index()
        self.assertEqual([e["id"] for e in idx], ["rt1"])
        self.assertTrue(Path(idx[0]["trash_path"]).is_file())

        restored = runner.restore_history_item("rt1")
        self.assertEqual(restored["id"], "rt1")
        self.assertTrue(orig.is_file())
        self.assertEqual(orig.read_bytes(), b"image-bytes")
        self.assertEqual(self._read_index(), [])
        self.assertEqual([x["id"] for x in runner.load_history()], ["rt1"])


if __name__ == "__main__":
    unittest.main()
