"""Offline regression tests for Wave 3: atomic writes, JobManager retention, storage, upload, path validation."""

from __future__ import annotations

import json
import os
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

    def test_prune_old_uploads_preserves_referenced_and_companions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td).resolve()
            uploads = td_path / "uploads"
            uploads.mkdir()
            hist = td_path / "history.json"
            trash = td_path / ".trash"

            ref_upload = uploads / "upload_ref.png"
            video = uploads / "video_keep.mp4"
            video_first = uploads / "video_keep_first.png"
            video_last = uploads / "video_keep_last.png"
            stale_a = uploads / "upload_stale_a.png"
            stale_b = uploads / "upload_stale_b.png"
            vstale_a = uploads / "video_stale_a.mp4"
            vstale_b = uploads / "video_stale_b.mp4"
            for p, mt in (
                (ref_upload, 100),
                (video, 101),
                (video_first, 102),
                (video_last, 103),
                (stale_a, 104),
                (stale_b, 105),
                (vstale_a, 100),
                (vstale_b, 200),
            ):
                p.write_bytes(b"1234")
                os.utime(p, (mt, mt))

            hist.write_text(
                json.dumps([
                    {"id": "1", "input_image": str(ref_upload), "source_video": str(video)}
                ]),
                encoding="utf-8",
            )
            with patch.object(backend, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "OUTPUTS_DIR", td_path), \
                 patch.object(runner, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "HISTORY_PATH", hist), \
                 patch.object(runner, "TRASH_DIR", trash):
                backend._prune_old_uploads("upload_", 1)
                backend._prune_old_uploads("video_", 1)

            self.assertTrue(ref_upload.exists())
            self.assertTrue(video.exists())
            self.assertTrue(video_first.exists())
            self.assertTrue(video_last.exists())
            self.assertFalse(stale_a.exists())
            self.assertTrue(stale_b.exists())
            self.assertFalse(vstale_a.exists())
            self.assertTrue(vstale_b.exists())

    def test_reclaim_storage_protects_all_history_fields_and_reclaims_managed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td).resolve()
            uploads = td_path / "uploads"
            uploads.mkdir()
            thumbs = td_path / ".thumbs"
            thumbs.mkdir()
            trash = td_path / ".trash"
            trash.mkdir()
            hist = td_path / "history.json"

            protected_names = [
                "upload_input.png",
                "upload_end.png",
                "upload_source.png",
                "video_source.mp4",
                "video_source_first.png",
                "video_source_last.png",
                "upload_output_path.png",
                "upload_source_url.png",
                "upload_output_url.png",
                "upload_ref_a.png",
                "upload_ref_b.png",
                "upload_keyframe.png",
                "upload_trash.png",
            ]
            for name in protected_names:
                (uploads / name).write_bytes(b"protected")
            reclaimable = {
                "upload_gone.png": b"u" * 10,
                "room_gone.jpg": b"r" * 20,
                "video_gone.mp4": b"v" * 30,
                "video_gone_first.png": b"f" * 40,
                "video_gone_last.png": b"l" * 50,
                "splat_gone.ply": b"p" * 60,
                "splat_gone.spz": b"s" * 70,
            }
            for name, data in reclaimable.items():
                (uploads / name).write_bytes(data)
            non_managed = {
                "notes.txt": b"note",
                "custom.png": b"custom",
                "keep_me.mp4": b"keep",
            }
            for name, data in non_managed.items():
                (uploads / name).write_bytes(data)

            history = [
                {
                    "id": "h1",
                    "input_image": str(uploads / "upload_input.png"),
                    "end_image": str(uploads / "upload_end.png"),
                    "source_image": str(uploads / "upload_source.png"),
                    "source_video": str(uploads / "video_source.mp4"),
                    "output_path": str(uploads / "upload_output_path.png"),
                    "source_url": "/outputs/uploads/upload_source_url.png",
                    "output_url": "/outputs/uploads/upload_output_url.png",
                    "reference_images": [
                        str(uploads / "upload_ref_a.png"),
                        "/outputs/uploads/upload_ref_b.png",
                    ],
                    "keyframes": [
                        {"path": str(uploads / "upload_keyframe.png"), "ts": 1.0},
                    ],
                }
            ]
            hist.write_text(json.dumps(history), encoding="utf-8")
            (trash / "index.json").write_text(
                json.dumps([
                    {
                        "id": "t1",
                        "trash_path": str(trash / "t1_deleted.png"),
                        "deleted_ts": time.time(),
                        "item": {"id": "t1", "input_image": str(uploads / "upload_trash.png")},
                    }
                ]),
                encoding="utf-8",
            )

            with patch.object(runner, "OUTPUTS_DIR", td_path), \
                 patch.object(runner, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "THUMBS_DIR", thumbs), \
                 patch.object(runner, "TRASH_DIR", trash), \
                 patch.object(runner, "HISTORY_PATH", hist), \
                 patch.object(runner, "get_storage_summary", lambda: {}):
                refs, ok = runner.collect_referenced_upload_paths()
                self.assertTrue(ok)
                self.assertIn((uploads / "video_source_first.png").resolve(), refs)
                self.assertIn((uploads / "video_source_last.png").resolve(), refs)
                res = runner.reclaim_storage(["uploads"])

            for name in protected_names:
                self.assertTrue((uploads / name).exists(), name)
            for name in reclaimable:
                self.assertFalse((uploads / name).exists(), name)
            for name in non_managed:
                self.assertTrue((uploads / name).exists(), name)
            self.assertEqual(res["bytes_freed"], sum(len(d) for d in reclaimable.values()))

    def test_corrupt_history_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td).resolve()
            uploads = td_path / "uploads"
            uploads.mkdir()
            hist = td_path / "history.json"
            hist.write_text("{not valid json", encoding="utf-8")
            files: dict[str, Path] = {}
            for i, name in enumerate(
                ["upload_a.png", "upload_b.png", "room_c.jpg", "video_d.mp4", "splat_e.ply"]
            ):
                p = uploads / name
                p.write_bytes(b"x" * (i + 1))
                os.utime(p, (10 + i, 10 + i))
                files[name] = p

            with patch.object(backend, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "OUTPUTS_DIR", td_path), \
                 patch.object(runner, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "TRASH_DIR", td_path / ".trash"), \
                 patch.object(runner, "HISTORY_PATH", hist), \
                 patch.object(runner, "get_storage_summary", lambda: {}):
                refs, ok = runner.collect_referenced_upload_paths()
                self.assertFalse(ok)
                self.assertEqual(refs, set())
                res = runner.reclaim_storage(["uploads"])
                backend._prune_old_uploads("upload_", 1)

            self.assertEqual(res["bytes_freed"], 0)
            for name, p in files.items():
                self.assertTrue(p.exists(), name)

    def test_symlinks_not_followed_in_upload_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td).resolve()
            uploads = td_path / "uploads"
            uploads.mkdir()
            outside = td_path / "outside"
            outside.mkdir()
            hist = td_path / "history.json"
            secret = outside / "secret.png"
            secret.write_bytes(b"secret")
            link = uploads / "upload_link.png"
            link.symlink_to(secret)

            gone = uploads / "upload_gone.png"
            gone.write_bytes(b"g" * 9)
            with patch.object(backend, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "OUTPUTS_DIR", td_path), \
                 patch.object(runner, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "TRASH_DIR", td_path / ".trash"), \
                 patch.object(runner, "HISTORY_PATH", hist), \
                 patch.object(runner, "get_storage_summary", lambda: {}):
                res = runner.reclaim_storage(["uploads"])
            self.assertEqual(res["bytes_freed"], 9)
            self.assertFalse(gone.exists())
            self.assertTrue(link.is_symlink())
            self.assertTrue(secret.exists())

            stale = uploads / "upload_stale.png"
            stale.write_bytes(b"s" * 5)
            os.utime(stale, (10, 10))
            newest = uploads / "upload_new.png"
            newest.write_bytes(b"n" * 7)
            os.utime(newest, (20, 20))
            with patch.object(backend, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "OUTPUTS_DIR", td_path), \
                 patch.object(runner, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "TRASH_DIR", td_path / ".trash"), \
                 patch.object(runner, "HISTORY_PATH", hist):
                backend._prune_old_uploads("upload_", 1)
            self.assertFalse(stale.exists())
            self.assertTrue(newest.exists())
            self.assertTrue(link.is_symlink())
            self.assertTrue(secret.exists())

    def test_missing_history_still_reclaims_uploads(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td).resolve()
            uploads = td_path / "uploads"
            uploads.mkdir()
            hist = td_path / "history.json"

            prune_a = uploads / "upload_prune_a.png"
            prune_a.write_bytes(b"aaa")
            os.utime(prune_a, (10, 10))
            prune_b = uploads / "upload_prune_b.png"
            prune_b.write_bytes(b"bbbb")
            os.utime(prune_b, (20, 20))
            room = uploads / "room_old.jpg"
            room.write_bytes(b"r" * 13)
            vid = uploads / "video_old.mp4"
            vid.write_bytes(b"v" * 17)
            vid_first = uploads / "video_old_first.png"
            vid_first.write_bytes(b"1" * 19)
            vid_last = uploads / "video_old_last.png"
            vid_last.write_bytes(b"2" * 23)
            splat = uploads / "splat_old.ply"
            splat.write_bytes(b"p" * 29)
            notes = uploads / "notes.txt"
            notes.write_bytes(b"keep")

            with patch.object(backend, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "OUTPUTS_DIR", td_path), \
                 patch.object(runner, "UPLOADS_DIR", uploads), \
                 patch.object(runner, "TRASH_DIR", td_path / ".trash"), \
                 patch.object(runner, "HISTORY_PATH", hist), \
                 patch.object(runner, "get_storage_summary", lambda: {}):
                refs, ok = runner.collect_referenced_upload_paths()
                self.assertEqual((refs, ok), (set(), True))
                backend._prune_old_uploads("upload_", 1)
                self.assertFalse(prune_a.exists())
                self.assertTrue(prune_b.exists())
                res = runner.reclaim_storage(["uploads"])

            expected = len(b"bbbb") + 13 + 17 + 19 + 23 + 29
            self.assertEqual(res["bytes_freed"], expected)
            for p in (prune_b, room, vid, vid_first, vid_last, splat):
                self.assertFalse(p.exists(), p.name)
            self.assertTrue(notes.exists())


if __name__ == "__main__":
    unittest.main()
