"""Regression tests: single-transaction bulk sync and safe seed parsing in db.py (Cycle 008 #2).

Every test is strictly isolated: each database lives in a TemporaryDirectory (addCleanup),
every call passes db_path explicitly, and get_db_path is patched as a safety net so even a
code path that forgets db_path lands in the temp dir. The real studio_index.db, outputs/
and sys.modules are never touched.
"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from studio_core import db


class DbIsolationTestCase(unittest.TestCase):
    """Base: redirects every database path into a temp dir."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.db_path = self.tmp / "studio_index.db"
        patcher = mock.patch.object(db, "get_db_path", return_value=self.db_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def start_counting_connect(self) -> list:
        """Patch db._connect with a counting wrapper around the real implementation."""
        calls: list = []
        real_connect = db._connect

        def counting_connect(path: Path | None = None) -> sqlite3.Connection:
            calls.append(path)
            return real_connect(path)

        patcher = mock.patch.object(db, "_connect", new=counting_connect)
        patcher.start()
        self.addCleanup(patcher.stop)
        return calls

    def rows(self, sql: str) -> list:
        conn = sqlite3.connect(str(self.db_path))
        try:
            return conn.execute(sql).fetchall()
        finally:
            conn.close()


class SyncHistoryBulkTests(DbIsolationTestCase):
    def test_bulk_sync_uses_single_connection_and_writes_all_rows(self) -> None:
        calls = self.start_counting_connect()
        items = [
            {"id": "a1", "model": "m1", "prompt": "alpha", "media_type": "image", "seed": 1, "width": 512, "height": 512},
            {"id": "a2", "model": "m2", "prompt": "beta", "media_type": "video", "seed": 2},
            {"id": "a3", "model": "m3", "prompt": "gamma"},
            {"no_id": "malformed"},  # missing id -> skipped
            {"id": "   "},  # blank id -> skipped
            "not-a-dict",  # wrong type -> skipped
            None,  # wrong type -> skipped
        ]
        count = db.sync_history_to_db(items, db_path=self.db_path)
        self.assertEqual(count, 3)
        self.assertEqual(len(calls), 1, "bulk sync must open exactly one connection")
        self.assertEqual(calls[0], self.db_path)
        assets = [r[0] for r in self.rows("SELECT id FROM assets ORDER BY id")]
        self.assertEqual(assets, ["a1", "a2", "a3"])
        fts = [r[0] for r in self.rows("SELECT id FROM assets_fts ORDER BY id")]
        self.assertEqual(fts, ["a1", "a2", "a3"])

    def test_empty_input_opens_no_connection(self) -> None:
        calls = self.start_counting_connect()
        self.assertEqual(db.sync_history_to_db([], db_path=self.db_path), 0)
        self.assertEqual(calls, [])

    def test_all_invalid_input_opens_no_connection(self) -> None:
        calls = self.start_counting_connect()
        self.assertEqual(db.sync_history_to_db([{"no_id": 1}, "junk", None, 42], db_path=self.db_path), 0)
        self.assertEqual(calls, [])

    def test_failure_midway_rolls_back_the_whole_transaction(self) -> None:
        items = [
            {"id": "ok1", "model": "m", "prompt": "p"},
            {"id": "bad", "width": "not-a-number"},  # int("not-a-number") raises ValueError
            {"id": "ok2", "model": "m", "prompt": "p2"},
        ]
        with self.assertRaises(ValueError):
            db.sync_history_to_db(items, db_path=self.db_path)
        self.assertEqual(self.rows("SELECT id FROM assets"), [])
        self.assertEqual(self.rows("SELECT id FROM assets_fts"), [])

    def test_single_upsert_still_works_after_refactor(self) -> None:
        db.upsert_asset({"id": "solo", "model": "m", "prompt": "hello"}, db_path=self.db_path)
        self.assertEqual(self.rows("SELECT id, prompt FROM assets"), [("solo", "hello")])
        self.assertEqual(self.rows("SELECT id FROM assets_fts"), [("solo",)])
        # Idempotent re-upsert updates in place instead of duplicating.
        db.upsert_asset({"id": "solo", "model": "m", "prompt": "hello v2"}, db_path=self.db_path)
        self.assertEqual(self.rows("SELECT prompt FROM assets"), [("hello v2",)])
        self.assertEqual(len(self.rows("SELECT id FROM assets_fts")), 1)


class FindDuplicateSeedTests(DbIsolationTestCase):
    def test_invalid_seeds_return_none_without_raising(self) -> None:
        for bad in ("abc", "", True, False, -1, None, -5, "  ", object(), [1]):
            with self.subTest(seed=repr(bad)):
                self.assertIsNone(db.find_duplicate_asset("m", "p", bad, db_path=self.db_path))

    def test_valid_int_and_numeric_string_seeds_match(self) -> None:
        db.upsert_asset(
            {"id": "dup1", "model": "acme/m", "prompt": "a cat", "seed": 42, "width": 1024, "height": 1024},
            db_path=self.db_path,
        )
        hit = db.find_duplicate_asset("acme/m", "a cat", 42, 1024, 1024, db_path=self.db_path)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["id"], "dup1")
        hit_str = db.find_duplicate_asset("acme/m", "a cat", "42", 1024, 1024, db_path=self.db_path)
        self.assertIsNotNone(hit_str)
        self.assertEqual(hit_str["id"], "dup1")

    def test_different_seed_does_not_match(self) -> None:
        db.upsert_asset(
            {"id": "dup1", "model": "acme/m", "prompt": "a cat", "seed": 42, "width": 1024, "height": 1024},
            db_path=self.db_path,
        )
        self.assertIsNone(db.find_duplicate_asset("acme/m", "a cat", 43, 1024, 1024, db_path=self.db_path))

    def test_bool_seed_never_matches_existing_seed_one(self) -> None:
        db.upsert_asset({"id": "one", "model": "m", "prompt": "p", "seed": 1}, db_path=self.db_path)
        self.assertIsNone(db.find_duplicate_asset("m", "p", True, db_path=self.db_path))
        self.assertIsNotNone(db.find_duplicate_asset("m", "p", 1, db_path=self.db_path))


if __name__ == "__main__":
    unittest.main()