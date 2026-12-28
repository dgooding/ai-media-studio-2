"""Hermetic tests: reclaim_storage reports honest warnings when the uploads scan is skipped.

Regression: a corrupt history.json or trash index makes collect_referenced_upload_paths
fail closed (ok=False). reclaim_storage used to silently skip the uploads scan and still
return a success-shaped payload, so the UI toasted "Reclaimed 0.0 MB" as if the reclaim
had completed. It must now surface a `warnings` list instead.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import backend
from studio_core import runner


def _make_tree(td: Path) -> dict[str, Path]:
    uploads = td / "uploads"
    uploads.mkdir()
    thumbs = td / ".thumbs"
    thumbs.mkdir()
    trash = td / ".trash"
    trash.mkdir()
    hist = td / "history.json"
    return {"uploads": uploads, "thumbs": thumbs, "trash": trash, "hist": hist}


def _patched(paths: dict[str, Path]):
    return (
        patch.object(runner, "OUTPUTS_DIR", paths["uploads"].parent),
        patch.object(runner, "UPLOADS_DIR", paths["uploads"]),
        patch.object(runner, "THUMBS_DIR", paths["thumbs"]),
        patch.object(runner, "TRASH_DIR", paths["trash"]),
        patch.object(runner, "HISTORY_PATH", paths["hist"]),
        patch.object(runner, "get_storage_summary", lambda: {}),
    )


class TestReclaimWarnings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(backend.app, base_url="http://127.0.0.1")

    def test_corrupt_history_warning_blocks_upload_deletion(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            paths = _make_tree(Path(td).resolve())
            paths["hist"].write_text("{not valid json", encoding="utf-8")
            managed = {
                "upload_gone.png": b"u" * 10,
                "room_gone.jpg": b"r" * 20,
                "splat_gone.ply": b"p" * 30,
            }
            for name, data in managed.items():
                (paths["uploads"] / name).write_bytes(data)

            p1, p2, p3, p4, p5, p6 = _patched(paths)
            with p1, p2, p3, p4, p5, p6:
                res = runner.reclaim_storage(["uploads"])

            self.assertEqual(res["bytes_freed"], 0)
            self.assertEqual(len(res["warnings"]), 1)
            self.assertIn("history.json", res["warnings"][0])
            for name in managed:
                self.assertTrue((paths["uploads"] / name).exists(), f"{name} must survive")

    def test_corrupt_trash_index_surfaces_warning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            paths = _make_tree(Path(td).resolve())
            paths["hist"].write_text(json.dumps([]), encoding="utf-8")
            (paths["trash"] / "index.json").write_text("[not-an-object", encoding="utf-8")
            (paths["uploads"] / "upload_gone.png").write_bytes(b"u" * 10)

            p1, p2, p3, p4, p5, p6 = _patched(paths)
            with p1, p2, p3, p4, p5, p6:
                res = runner.reclaim_storage(["uploads"])

            self.assertEqual(res["bytes_freed"], 0)
            self.assertEqual(len(res["warnings"]), 1)
            self.assertTrue((paths["uploads"] / "upload_gone.png").exists())

    def test_healthy_history_reclaims_without_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            paths = _make_tree(Path(td).resolve())
            paths["hist"].write_text(json.dumps([{"id": "h1", "input_image": str(paths["uploads"] / "upload_keep.png")}]), encoding="utf-8")
            (paths["uploads"] / "upload_keep.png").write_bytes(b"k" * 5)
            (paths["uploads"] / "upload_gone.png").write_bytes(b"g" * 7)

            p1, p2, p3, p4, p5, p6 = _patched(paths)
            with p1, p2, p3, p4, p5, p6:
                res = runner.reclaim_storage(["uploads"])

            self.assertEqual(res["warnings"], [])
            self.assertEqual(res["bytes_freed"], 7)
            self.assertTrue((paths["uploads"] / "upload_keep.png").exists())
            self.assertFalse((paths["uploads"] / "upload_gone.png").exists())

    def test_backend_endpoint_passes_warnings_through(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            paths = _make_tree(Path(td).resolve())
            paths["hist"].write_text("{broken", encoding="utf-8")
            (paths["uploads"] / "upload_gone.png").write_bytes(b"u" * 10)

            p1, p2, p3, p4, p5, p6 = _patched(paths)
            with p1, p2, p3, p4, p5, p6:
                resp = self.client.post("/api/storage/reclaim", json={"targets": ["uploads"]})

            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertEqual(body["bytes_freed"], 0)
            self.assertEqual(len(body["warnings"]), 1)
            self.assertTrue((paths["uploads"] / "upload_gone.png").exists())


if __name__ == "__main__":
    unittest.main()