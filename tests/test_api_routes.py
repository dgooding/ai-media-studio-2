"""Offline regression tests for FastAPI security gates and input validation."""

from __future__ import annotations

import io
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import backend


class TestApiRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(backend.app, base_url="http://127.0.0.1")

    def test_status_returns_expected_keys(self) -> None:
        resp = self.client.get("/api/status")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        for key in ("active_job", "config", "hf_token_present", "machine", "memory", "omlx", "queue", "security"):
            self.assertIn(key, data)

    def test_tooltips_script_served(self) -> None:
        resp = self.client.get("/tooltips.js")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("javascript", resp.headers.get("content-type", ""))
        self.assertIn("app-hover-tip", resp.text)

    def test_offline_gate_blocks_download_without_opt_in(self) -> None:
        with patch.object(backend, "load_config", return_value={"offline_lock": True}):
            resp = self.client.post("/api/download", json={"repo_id": "owner/repo"})
        self.assertEqual(resp.status_code, 403)

    def test_csrf_rejects_cross_origin_post(self) -> None:
        resp = self.client.post(
            "/api/models/import",
            headers={"Origin": "https://evil.example"},
            json={"repo_id": "owner/repo"},
        )
        self.assertEqual(resp.status_code, 403)

    def test_import_model_validation_rejects_bad_inputs(self) -> None:
        cases = [
            {"repo_id": "a/../b"},
            {"repo_id": "owner/repo", "id": "../bad"},
            {"repo_id": 123},
            {"repo_id": "owner/repo", "engine": "evil"},
            {"repo_id": "owner/repo", "role": "evil"},
        ]
        for payload in cases:
            resp = self.client.post("/api/models/import", json=payload)
            self.assertEqual(resp.status_code, 400, f"{payload} -> {resp.status_code} {resp.text}")
            self.assertIn("detail", resp.json())

    def test_upload_rejects_non_image_and_leaves_no_junk(self) -> None:
        uploads_dir = backend.UPLOADS_DIR
        before = set(uploads_dir.glob("upload_*")) if uploads_dir.exists() else set()
        resp = self.client.post("/api/upload", files={"file": ("junk.png", b"not an image", "image/png")})
        self.assertEqual(resp.status_code, 400)
        after = set(uploads_dir.glob("upload_*")) if uploads_dir.exists() else set()
        self.assertEqual(before, after)

    def test_upload_accepts_valid_png_and_cleans_up(self) -> None:
        buf = io.BytesIO()
        Image.new("RGB", (1, 1), (255, 0, 0)).save(buf, format="PNG")
        created: Path | None = None
        try:
            resp = self.client.post("/api/upload", files={"file": ("ok.png", buf.getvalue(), "image/png")})
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["width"], 1)
            self.assertEqual(data["height"], 1)
            self.assertGreater(data["file_size_bytes"], 0)
            created = Path(data["path"])
            self.assertTrue(created.exists())
        finally:
            if created is not None:
                created.unlink(missing_ok=True)

    def test_jobs_kill_contract(self) -> None:
        resp = self.client.post("/api/jobs/kill")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            set(resp.json().keys()),
            {"killed", "job_id", "cleared_queue", "ram_before_gb", "ram_after_gb", "available_gb"},
        )

    def test_check_release_offline_gate_and_update_available(self) -> None:
        with patch.object(backend, "load_config", return_value={"offline_lock": True}):
            blocked = self.client.post("/api/app/check-release", json={})
        self.assertEqual(blocked.status_code, 403)

        class _FakeResp:
            def raise_for_status(self) -> None:
                pass

            def json(self) -> dict:
                return {
                    "tag_name": "v1.2.0",
                    "html_url": "https://github.com/dgooding/ai-media-studio-2/releases/tag/v1.2.0",
                    "body": "Bug fixes and performance improvements.",
                    "assets": [
                        {
                            "name": "AI-Media-Studio-1.2.0-arm64.dmg",
                            "browser_download_url": "https://example.com/AI-Media-Studio-1.2.0-arm64.dmg",
                        }
                    ],
                }

        class _FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            def __enter__(self) -> "_FakeClient":
                return self

            def __exit__(self, *args) -> None:
                pass

            def get(self, url: str) -> _FakeResp:
                return _FakeResp()

        with patch.object(backend, "get_app_versions", return_value={"studio_version": "1.0.0"}), \
             patch.object(backend.httpx, "Client", _FakeClient):
            ok = self.client.post("/api/app/check-release", json={"allow_online_once": True})
        self.assertEqual(ok.status_code, 200)
        data = ok.json()
        self.assertTrue(data["update_available"])
        self.assertEqual(data["latest_version"], "1.2.0")
        self.assertTrue(data["dmg_url"].endswith(".dmg"))


if __name__ == "__main__":
    unittest.main()
