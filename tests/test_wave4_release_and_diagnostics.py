"""Offline regression tests for Wave 4: diagnostics scrubbing, release downloader, thumbs, world validation, fresh-Mac home."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import backend
from studio_core import runner


REPO_ROOT = Path(__file__).resolve().parent.parent


class TestWave4ReleaseAndDiagnostics(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(backend.app, base_url="http://127.0.0.1")

    def test_diagnostics_scrubs_secrets_and_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            (out_dir / "studio_app.log").write_text(
                "loaded /Users/alice/secret/file token=hf_ABC123456789 Authorization: Bearer sk-xyz\n",
                encoding="utf-8",
            )
            with patch.object(backend, "OUTPUTS_DIR", out_dir):
                resp = self.client.get("/api/diagnostics")
            self.assertEqual(resp.status_code, 200)
            body = resp.text
            self.assertNotIn("/Users/", body)
            self.assertNotIn("hf_ABC123456789", body)
            self.assertNotIn("sk-xyz", body)
            self.assertIn("versions", resp.json())
            self.assertIn("runtimes", resp.json())

    def test_download_release_gates_and_sha256_verification(self) -> None:
        with patch.object(backend, "load_config", return_value={"offline_lock": True}):
            blocked = self.client.post(
                "/api/app/download-release",
                json={"dmg_url": "https://github.com/dgooding/ai-media-studio-2/releases/download/v1.2.0/app.dmg"},
            )
        self.assertEqual(blocked.status_code, 403)

        bad_host = self.client.post(
            "/api/app/download-release",
            json={"allow_online_once": True, "dmg_url": "https://evil.example/app.dmg"},
        )
        self.assertEqual(bad_host.status_code, 400)

        payload = b"fake-dmg-bytes-12345"
        good_sha = hashlib.sha256(payload).hexdigest()

        class _FakeStreamResp:
            def __init__(self, data: bytes) -> None:
                self._data = data

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def raise_for_status(self) -> None:
                pass

            def iter_bytes(self, chunk_size: int = 1024):
                yield self._data

        class _FakeGetResp:
            def __init__(self, text: str) -> None:
                self.text = text

            def raise_for_status(self) -> None:
                pass

        def _make_client_cls(sha_text: str):
            class _FakeClient:
                def __init__(self, *args, **kwargs) -> None:
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return None

                def get(self, url: str):
                    return _FakeGetResp(sha_text)

                def stream(self, method: str, url: str):
                    return _FakeStreamResp(payload)

            return _FakeClient

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            dmg_url = "https://github.com/dgooding/ai-media-studio-2/releases/download/v1.2.0/AI-Media-Studio-1.2.0-arm64.dmg"
            sha_url = dmg_url + ".sha256"

            # Mismatch -> 422 and file deleted
            with patch.object(backend, "OUTPUTS_DIR", out_dir), \
                 patch.object(backend.httpx, "Client", _make_client_cls("0" * 64 + "  app.dmg\n")):
                bad = self.client.post(
                    "/api/app/download-release",
                    json={"allow_online_once": True, "dmg_url": dmg_url, "sha256_url": sha_url, "reveal": False},
                )
            self.assertEqual(bad.status_code, 422)
            self.assertFalse((out_dir / "updates" / "AI-Media-Studio-1.2.0-arm64.dmg").exists())

            # Match -> 200 and verified=True
            with patch.object(backend, "OUTPUTS_DIR", out_dir), \
                 patch.object(backend.httpx, "Client", _make_client_cls(f"{good_sha}  app.dmg\n")):
                ok = self.client.post(
                    "/api/app/download-release",
                    json={"allow_online_once": True, "dmg_url": dmg_url, "sha256_url": sha_url, "reveal": False},
                )
            self.assertEqual(ok.status_code, 200, ok.text)
            self.assertTrue(ok.json()["verified"])
            self.assertEqual(ok.json()["sha256"], good_sha)

    def test_diagnostics_scrubs_token_and_key_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            (out_dir / "studio_app.log").write_text(
                "GET https://api.example/v1?token=abc123SECRET&key=xyz789SECRET&password=p@ssSECRET\n"
                "standalone sk-ant-api03-AAAAAAAABBBBBBBB loaded\n"
                "ghp_AAAA1111BBBB2222CCCC3333 used for git\n"
                "github_pat_11AAABBCCDD_eeFF22GGHH_iiJJ33KKLL used for api\n",
                encoding="utf-8",
            )
            with patch.object(backend, "OUTPUTS_DIR", out_dir):
                resp = self.client.get("/api/diagnostics")
            self.assertEqual(resp.status_code, 200)
            body = resp.text
            self.assertNotIn("abc123SECRET", body)
            self.assertNotIn("xyz789SECRET", body)
            self.assertNotIn("p@ssSECRET", body)
            self.assertNotIn("sk-ant-api03-AAAAAAAABBBBBBBB", body)
            self.assertNotIn("ghp_AAAA1111BBBB2222CCCC3333", body)
            self.assertNotIn("github_pat_11AAABBCCDD_eeFF22GGHH_iiJJ33KKLL", body)
            self.assertIn("versions", resp.json())

    def test_download_release_fail_closed_asset_checks(self) -> None:
        dmg_url = "https://github.com/dgooding/ai-media-studio-2/releases/download/v1.2.0/AI-Media-Studio-1.2.0-arm64.dmg"

        # Missing .sha256 asset -> 400, nothing downloaded
        no_sha = self.client.post(
            "/api/app/download-release",
            json={"allow_online_once": True, "dmg_url": dmg_url, "reveal": False},
        )
        self.assertEqual(no_sha.status_code, 400)

        # Checksum asset that does not correspond to the DMG -> 400
        mismatched_sha = self.client.post(
            "/api/app/download-release",
            json={
                "allow_online_once": True,
                "dmg_url": dmg_url,
                "sha256_url": "https://github.com/dgooding/ai-media-studio-2/releases/download/v1.2.0/other-thing.dmg.sha256",
                "reveal": False,
            },
        )
        self.assertEqual(mismatched_sha.status_code, 400)

        # Non-canonical DMG asset name -> 404 (host is allowed, name is not)
        odd_name = self.client.post(
            "/api/app/download-release",
            json={
                "allow_online_once": True,
                "dmg_url": "https://github.com/dgooding/ai-media-studio-2/releases/download/v1.2.0/studio-mac.dmg",
                "sha256_url": "https://github.com/dgooding/ai-media-studio-2/releases/download/v1.2.0/studio-mac.dmg.sha256",
                "reveal": False,
            },
        )
        self.assertEqual(odd_name.status_code, 404)

    def test_thumb_endpoint_caches_and_rejects_traversal(self) -> None:
        bad = self.client.get("/api/thumb/..%2F..%2Fetc%2Fpasswd")
        self.assertIn(bad.status_code, (400, 403, 404))

        img_path = backend.OUTPUTS_DIR / "_test_wave4_thumb.png"
        created_thumbs: list[Path] = []
        try:
            Image.new("RGB", (64, 64), (10, 120, 200)).save(img_path, format="PNG")
            r1 = self.client.get("/api/thumb/_test_wave4_thumb.png?w=128")
            self.assertEqual(r1.status_code, 200)
            r2 = self.client.get("/api/thumb/_test_wave4_thumb.png?w=128")
            self.assertEqual(r2.status_code, 200)
            created_thumbs = list(backend.THUMBS_DIR.glob("_test_wave4_thumb_*.webp")) + list(backend.THUMBS_DIR.glob("_test_wave4_thumb_*.jpg"))
            self.assertGreaterEqual(len(created_thumbs), 1)
        finally:
            img_path.unlink(missing_ok=True)
            for tf in created_thumbs:
                tf.unlink(missing_ok=True)

    def test_world_export_video_rejects_empty_frames(self) -> None:
        resp = self.client.post("/api/world/export-video", json={"frames": []})
        self.assertEqual(resp.status_code, 400)

    def test_fresh_mac_empty_studio_home(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = os.environ.copy()
            env["AI_MEDIA_STUDIO_HOME"] = td
            env["HF_HOME"] = str(Path(td) / "hf")
            code = (
                "from studio_core import config, catalog; "
                "c = config.load_config(); "
                "rt = config.get_runtimes_status(); "
                "ms = catalog.scan_hf_cache(omlx_online=False); "
                "assert c['offline_lock'] is True; "
                "assert rt['all_ready'] is False; "
                "assert len(ms) > 0; "
                "print('FRESH_OK')"
            )
            res = subprocess.run(
                [sys.executable, "-c", code],
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("FRESH_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
