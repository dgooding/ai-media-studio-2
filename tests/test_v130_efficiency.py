"""Offline regression tests for v1.3.0 local efficiency & Apple Silicon upgrades."""

from __future__ import annotations

import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import backend
from studio_core import catalog, config, db, runner


class TestV130Efficiency(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(backend.app, base_url="http://127.0.0.1")

    def test_sqlite_fts5_search_eta_dedupe_and_pending_queue(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "studio_index.db"
            item = {
                "id": "asset1",
                "media_type": "image",
                "model": "AbstractFramework/z-image-turbo-8bit",
                "prompt": "emerald waterfall in misty iceland canyon",
                "seed": 123,
                "width": 1024,
                "height": 1024,
                "file_size_bytes": 4096,
                "favorite": True,
                "rating": 5,
            }
            db.upsert_asset(item, db_path=db_path)
            hits = db.search_assets_fts("waterfall", db_path=db_path)
            self.assertEqual(hits, ["asset1"])

            dup = db.find_duplicate_asset(item["model"], item["prompt"], 123, 1024, 1024, db_path=db_path)
            self.assertIsNotNone(dup)
            self.assertEqual(dup["id"], "asset1")

            db.record_render_stat(item["model"], "image", 10.0, db_path=db_path)
            db.record_render_stat(item["model"], "image", 14.0, db_path=db_path)
            eta = db.get_rolling_eta(item["model"], "image", db_path=db_path)
            self.assertEqual(eta["samples"], 2)
            self.assertEqual(eta["avg_sec"], 12.0)

            db.save_pending_job("j1", "image", "Test job", {"seed": 1}, db_path=db_path)
            self.assertEqual(len(db.list_pending_jobs(db_path=db_path)), 1)
            db.remove_pending_job("j1", db_path=db_path)
            self.assertEqual(db.list_pending_jobs(db_path=db_path), [])
            self.assertTrue(db.optimize_db(db_path=db_path))

    def test_sanitize_filename_and_apfs_clone(self) -> None:
        self.assertNotIn("/", config.sanitize_filename("a/b/../c:d.png"))
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.bin"
            dst = Path(td) / "dst.bin"
            src.write_bytes(b"hello-cow-world")
            config.apfs_clone_file(src, dst)
            self.assertTrue(dst.is_file())
            self.assertEqual(dst.read_bytes(), b"hello-cow-world")

    def test_trash_undo_restore_rating_and_clone(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out_dir = td_path / "outputs"
            out_dir.mkdir()
            hist_path = out_dir / "history.json"
            db_path = td_path / "studio_index.db"
            img = out_dir / "sample_v130.png"
            Image.new("RGB", (64, 64), (40, 120, 200)).save(img, format="PNG")
            item = {
                "id": "v130a",
                "media_type": "image",
                "model": "test/model",
                "prompt": "blue sky",
                "output_path": str(img),
                "output_url": "/outputs/sample_v130.png",
                "seed": 7,
                "width": 64,
                "height": 64,
            }
            with patch.object(runner, "OUTPUTS_DIR", out_dir), \
                 patch.object(runner, "HISTORY_PATH", hist_path), \
                 patch.object(runner, "THUMBS_DIR", out_dir / ".thumbs"), \
                 patch.object(runner, "TRASH_DIR", out_dir / ".trash"), \
                 patch.object(runner.studio_db, "get_db_path", return_value=db_path):
                runner.save_history_item(item)
                rated = runner.set_history_rating("v130a", 4)
                self.assertEqual(rated["rating"], 4)

                cloned = runner.clone_history_item("v130a")
                self.assertTrue(Path(cloned["output_path"]).is_file())

                del_res = runner.delete_history_item("v130a")
                self.assertTrue(del_res["restorable"])
                self.assertFalse(img.exists())
                self.assertEqual(len(runner.list_trash_items()), 1)

                runner.restore_history_item("v130a")
                self.assertTrue(img.exists())

    def test_safetensors_integrity_and_incomplete_cleaner(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            good = Path(td) / "good.safetensors"
            hdr = json.dumps({"w": {"dtype": "F16", "shape": [1], "data_offsets": [0, 2]}}).encode("utf-8")
            good.write_bytes(struct.pack("<Q", len(hdr)) + hdr + b"\x00\x00")
            self.assertIsNone(catalog._verify_safetensors_header(good))

            bad = Path(td) / "bad.safetensors"
            bad.write_bytes(struct.pack("<Q", 999999) + b"{}")
            self.assertIsNotNone(catalog._verify_safetensors_header(bad))

            cache_dir = Path(td) / "hf_hub"
            blobs = cache_dir / "models--x--y" / "blobs"
            blobs.mkdir(parents=True)
            inc = blobs / "abc.incomplete"
            inc.write_bytes(b"partial")
            import os, time
            stale_ts = time.time() - 1200
            os.utime(inc, (stale_ts, stale_ts))
            with patch.object(catalog, "HF_HUB_CACHE", cache_dir):
                self.assertEqual(len(catalog.list_incomplete_downloads()), 1)
                cleaned = catalog.clean_incomplete_downloads()
                self.assertEqual(cleaned["removed"], 1)
                self.assertEqual(catalog.list_incomplete_downloads(), [])

    def test_webp_thumbnail_self_audit_and_workspace_export(self) -> None:
        img = backend.OUTPUTS_DIR / "_test_v130_thumb.png"
        thumbs_created: list[Path] = []
        try:
            Image.new("RGB", (64, 64), (10, 90, 240)).save(img, format="PNG")
            r = self.client.get("/api/thumb/_test_v130_thumb.png?w=128")
            self.assertEqual(r.status_code, 200)
            self.assertIn("webp", r.headers.get("content-type", ""))
            thumbs_created = list(backend.THUMBS_DIR.glob("_test_v130_thumb_*.webp"))
            self.assertGreaterEqual(len(thumbs_created), 1)
        finally:
            img.unlink(missing_ok=True)
            for tf in thumbs_created:
                tf.unlink(missing_ok=True)

        audit = self.client.post("/api/security/self-audit")
        self.assertEqual(audit.status_code, 200)
        self.assertIn("all_ok", audit.json())

        ws = self.client.get("/api/workspace/export")
        self.assertEqual(ws.status_code, 200)
        data = ws.json()
        self.assertEqual(data["version"], "1.5.1")
        self.assertNotIn("omlx_admin_token", data.get("config", {}))

    def test_active_summary_includes_progress(self) -> None:
        resp = self.client.get("/api/jobs/active-summary")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("busy", resp.json())

    def test_v140_ui_polish_invariants(self) -> None:
        import re
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        css = (root / "web" / "styles.css").read_text(encoding="utf-8")
        html = (root / "web" / "index.html").read_text(encoding="utf-8")
        radii = [m.group(1) for m in re.finditer(r"border-radius\s*:\s*([^;]+)", css) if m.group(1).strip() != "0"]
        self.assertEqual(radii, [])
        for elem_id in ("smp-cmd-btn", "studio-cmd-btn", "smp-fix-curtain", "global-drop-overlay", "smp-prog-elapsed"):
            self.assertIn(f'id="{elem_id}"', html)
        self.assertNotRegex(html, r"\bonclick\s*=")
        inline_scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html, flags=re.I)
        self.assertEqual(inline_scripts, [])


if __name__ == "__main__":
    unittest.main()
