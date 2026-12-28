"""Regression tests for SQLite migration backups of WAL-mode studio_index.db."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio_core import db


def _make_v1_wal_db(db_path: Path, *, keep_writer: bool = False):
    """Create a version=1 WAL database whose recent commit lives only in -wal."""
    writer = sqlite3.connect(str(db_path))
    writer.execute("PRAGMA journal_mode=WAL;")
    writer.execute("PRAGMA wal_autocheckpoint=0;")
    writer.execute(
        """
        CREATE TABLE assets (
            id TEXT PRIMARY KEY,
            media_type TEXT,
            model TEXT,
            prompt TEXT,
            seed INTEGER,
            width INTEGER,
            height INTEGER,
            file_size_bytes INTEGER,
            favorite INTEGER DEFAULT 0,
            rating INTEGER DEFAULT 0,
            output_path TEXT,
            created_at TEXT,
            dedupe_key TEXT
        )
        """
    )
    writer.execute("INSERT INTO assets (id, prompt) VALUES ('a1', 'wal-only-row')")
    writer.execute("PRAGMA user_version = 1;")
    writer.commit()
    if keep_writer:
        return writer
    writer.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    writer.close()
    return None


class TestMigrationBackup(unittest.TestCase):
    def test_backup_includes_rows_still_in_wal_and_is_integrity_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "studio_index.db"
            writer = _make_v1_wal_db(db_path, keep_writer=True)
            try:
                wal_path = Path(f"{db_path}-wal")
                self.assertTrue(wal_path.is_file() and wal_path.stat().st_size > 0)

                with patch.object(db, "SCHEMA_VERSION", 2):
                    conn = db._connect(db_path)
                    try:
                        version = conn.execute("PRAGMA user_version;").fetchone()[0]
                        self.assertEqual(version, 2)
                    finally:
                        conn.close()
            finally:
                writer.close()

            bak = Path(tmp) / "studio_index.db.v1.bak"
            self.assertTrue(bak.is_file())
            bak_conn = sqlite3.connect(str(bak))
            try:
                self.assertEqual(bak_conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
                self.assertEqual(bak_conn.execute("PRAGMA user_version;").fetchone()[0], 1)
                row = bak_conn.execute("SELECT prompt FROM assets WHERE id = 'a1';").fetchone()
                self.assertEqual(row[0], "wal-only-row")
            finally:
                bak_conn.close()

    def test_failed_backup_skips_gracefully_and_leaves_no_bak(self) -> None:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("running as root: read-only file permissions are not enforced")
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "studio_index.db"
            _make_v1_wal_db(db_path)
            bak = Path(tmp) / "studio_index.db.v1.bak"
            bak.write_bytes(b"stale-or-partial")
            bak.chmod(0o444)
            try:
                with patch.object(db, "SCHEMA_VERSION", 2):
                    conn = db._connect(db_path)
                    try:
                        version = conn.execute("PRAGMA user_version;").fetchone()[0]
                        self.assertEqual(version, 2)
                        self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
                    finally:
                        conn.close()
                self.assertFalse(bak.exists())
            finally:
                if bak.exists():
                    bak.chmod(0o644)
                    bak.unlink()


if __name__ == "__main__":
    unittest.main()
