"""Offline regression tests for security-hardened boundaries (Cycle 009 security lane).

Verifies currently hardened behavior only (no intentionally failing tests):
- path traversal / containment in media resolvers and thumbnail serving
- symlink rejection (world splat resolver, upload pruning)
- secret redaction in diagnostics logs and HF-token responses
- upload validation (extension allowlist, size limits, empty uploads)
- release-URL SSRF allowlist (https + host + repo prefix)
- /outputs static deny-list middleware (raw ASGI, no client normalization)

Hermetic: every test uses TemporaryDirectory + mock.patch with addCleanup.
Nothing touches the real outputs/, models.json, config.json, or studio_index.db,
and no network access is required.
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

import backend
from studio_core import config as studio_config


class _StubUpload:
    """Minimal UploadFile stand-in: filename + async read() over canned chunks."""

    def __init__(self, filename: str, chunks: list[bytes]) -> None:
        self.filename = filename
        self._chunks = list(chunks)

    async def read(self, size: int = -1) -> bytes:
        if not self._chunks:
            return b""
        return self._chunks.pop(0)


class _FakeRedirectResp:
    """Minimal httpx.Response stand-in for the redirect event hook."""

    def __init__(self, url: str, location: str | None, is_redirect: bool = True) -> None:
        self.url = url
        self.is_redirect = is_redirect
        self.headers = {} if location is None else {"location": location}


def _run(coro):
    return asyncio.run(coro)


class _TmpDirsMixin:
    """Patches backend directory globals into a fresh TemporaryDirectory."""

    def _make_tmp_dirs(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="sec_test_")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.tmp_root = root
        self.outputs = root / "outputs"
        self.uploads = root / "uploads"
        self.thumbs = root / "thumbs"
        self.trash = self.outputs / "trash"
        self.models = root / "models"
        self.outside = root / "outside"
        for d in (self.outputs, self.uploads, self.thumbs, self.trash, self.models, self.outside):
            d.mkdir(parents=True)
        for name, value in (
            ("OUTPUTS_DIR", self.outputs),
            ("UPLOADS_DIR", self.uploads),
            ("THUMBS_DIR", self.thumbs),
            ("TRASH_DIR", self.trash),
            ("MODELS_DIR", self.models),
        ):
            p = patch.object(backend, name, value)
            p.start()
            self.addCleanup(p.stop)


class StudioMediaPathContainmentTests(_TmpDirsMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._make_tmp_dirs()

    def test_traversal_through_outputs_url_rejected(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            backend._resolve_studio_media_path("/outputs/../../etc/passwd")
        self.assertEqual(ctx.exception.status_code, 400)

    def test_absolute_path_outside_roots_rejected(self) -> None:
        secret = self.outside / "secret.png"
        secret.write_bytes(b"x")
        with self.assertRaises(HTTPException) as ctx:
            backend._resolve_studio_media_path(str(secret))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_outputs_relative_path_accepted(self) -> None:
        f = self.outputs / "clip.png"
        f.write_bytes(b"x")
        p = backend._resolve_studio_media_path("/outputs/clip.png")
        self.assertEqual(p, f.resolve())
        self.assertIn(self.outputs.resolve(), p.parents)

    def test_models_path_accepted(self) -> None:
        f = self.models / "weights.safetensors"
        f.write_bytes(b"x")
        p = backend._resolve_studio_media_path(str(f))
        self.assertEqual(p, f.resolve())


class WorldSplatPathTests(_TmpDirsMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._make_tmp_dirs()

    def test_relative_symlink_rejected(self) -> None:
        target = self.outside / "real.ply"
        target.write_bytes(b"ply")
        link = self.outputs / "link.ply"
        link.symlink_to(target)
        with self.assertRaises(ValueError) as ctx:
            backend._resolve_world_splat_media_path("/outputs/link.ply")
        self.assertIn("Symlink", str(ctx.exception))

    def test_absolute_symlink_rejected(self) -> None:
        target = self.outside / "real.ply"
        target.write_bytes(b"ply")
        link = self.outputs / "abs_link.ply"
        link.symlink_to(target)
        with self.assertRaises(ValueError):
            backend._resolve_world_splat_media_path(str(link))

    def test_models_path_rejected(self) -> None:
        f = self.models / "m.ply"
        f.write_bytes(b"ply")
        with self.assertRaises(ValueError) as ctx:
            backend._resolve_world_splat_media_path(str(f))
        self.assertIn("outputs", str(ctx.exception))

    def test_trash_path_rejected(self) -> None:
        f = self.trash / "old.ply"
        f.write_bytes(b"ply")
        with self.assertRaises(ValueError) as ctx:
            backend._resolve_world_splat_media_path("/outputs/trash/old.ply")
        self.assertIn("trash", str(ctx.exception))

    def test_valid_splat_accepted(self) -> None:
        f = self.outputs / "scene.ply"
        f.write_bytes(b"ply")
        p = backend._resolve_world_splat_media_path("/outputs/scene.ply")
        self.assertEqual(p, f.resolve())

    def test_empty_path_rejected(self) -> None:
        with self.assertRaises(ValueError):
            backend._resolve_world_splat_media_path("   ")


class ThumbnailContainmentTests(_TmpDirsMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._make_tmp_dirs()

    def test_traversal_rejected(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            backend.serve_thumbnail("../../etc/passwd")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_missing_file_rejected(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            backend.serve_thumbnail("nope.png")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_symlink_outside_outputs_rejected(self) -> None:
        target = self.outside / "secret.png"
        target.write_bytes(b"x")
        link = self.outputs / "sneaky.png"
        link.symlink_to(target)
        with self.assertRaises(HTTPException) as ctx:
            backend.serve_thumbnail("sneaky.png")
        self.assertEqual(ctx.exception.status_code, 404)


class ReleaseUrlSsrfTests(unittest.TestCase):
    def test_http_scheme_rejected(self) -> None:
        with self.assertRaises(ValueError):
            backend._validate_release_url("http://github.com/dgooding/ai-media-studio-2/releases/x.dmg")

    def test_untrusted_host_rejected(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            backend._validate_release_url("https://evil.example.com/app.dmg")
        self.assertIn("Untrusted", str(ctx.exception))

    def test_github_other_repo_rejected(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            backend._validate_release_url("https://github.com/other/repo/releases/download/v1/app.dmg")
        self.assertIn("dgooding", str(ctx.exception))

    def test_github_lookalike_host_rejected(self) -> None:
        with self.assertRaises(ValueError):
            backend._validate_release_url("https://github.com.evil.example/x.dmg")

    def test_allowed_github_url_accepted(self) -> None:
        url = "https://github.com/dgooding/ai-media-studio-2/releases/download/v2.0/app.dmg"
        self.assertEqual(backend._validate_release_url(url), url)

    def test_cdn_host_rejected_without_cdn_flag(self) -> None:
        for host in ("objects.githubusercontent.com", "release-assets.githubusercontent.com"):
            with self.assertRaises(ValueError):
                backend._validate_release_url(f"https://{host}/abc/app.dmg")

    def test_cdn_host_accepted_with_cdn_flag(self) -> None:
        for host in ("objects.githubusercontent.com", "release-assets.githubusercontent.com"):
            url = f"https://{host}/abc/app.dmg"
            self.assertEqual(backend._validate_release_url(url, allow_cdn=True), url)

    def test_path_traversal_rejected(self) -> None:
        for path in (
            "https://github.com/dgooding/ai-media-studio-2/releases/../../etc/passwd",
            "https://github.com/dgooding/ai-media-studio-2/releases/%2e%2e/%2e%2e/etc/passwd",
        ):
            with self.assertRaises(ValueError):
                backend._validate_release_url(path)

    def test_userinfo_rejected(self) -> None:
        for url in (
            "https://user@github.com/dgooding/ai-media-studio-2/releases/x.dmg",
            "https://user:pass@github.com/dgooding/ai-media-studio-2/releases/x.dmg",
        ):
            with self.assertRaises(ValueError):
                backend._validate_release_url(url)

    def test_redirect_hook_allows_cdn_target(self) -> None:
        resp = _FakeRedirectResp(
            "https://github.com/dgooding/ai-media-studio-2/releases/download/v1/app.dmg",
            "https://objects.githubusercontent.com/abc/app.dmg",
        )
        backend._check_release_redirect(resp)

    def test_redirect_hook_rejects_evil_target(self) -> None:
        resp = _FakeRedirectResp(
            "https://github.com/dgooding/ai-media-studio-2/releases/download/v1/app.dmg",
            "https://evil.example/app.dmg",
        )
        with self.assertRaises(ValueError):
            backend._check_release_redirect(resp)

    def test_redirect_hook_rejects_http_target(self) -> None:
        resp = _FakeRedirectResp(
            "https://github.com/dgooding/ai-media-studio-2/releases/download/v1/app.dmg",
            "http://objects.githubusercontent.com/abc/app.dmg",
        )
        with self.assertRaises(ValueError):
            backend._check_release_redirect(resp)

    def test_redirect_hook_rejects_missing_location(self) -> None:
        resp = _FakeRedirectResp(
            "https://github.com/dgooding/ai-media-studio-2/releases/download/v1/app.dmg",
            None,
        )
        with self.assertRaises(ValueError):
            backend._check_release_redirect(resp)

    def test_redirect_hook_ignores_non_redirect(self) -> None:
        resp = _FakeRedirectResp(
            "https://github.com/dgooding/ai-media-studio-2/releases/download/v1/app.dmg",
            None,
            is_redirect=False,
        )
        backend._check_release_redirect(resp)


class DiagnosticsScrubTests(_TmpDirsMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._make_tmp_dirs()

    def test_hf_token_and_home_path_redacted(self) -> None:
        out = backend._scrub_diagnostics_text(
            "auth failed for hf_abcDEF1234567890xy at /Users/daniel/x"
        )
        self.assertNotIn("hf_abcDEF1234567890xy", out)
        self.assertIn("hf_***", out)
        self.assertNotIn("/Users/daniel", out)

    def test_bearer_redacted(self) -> None:
        out = backend._scrub_diagnostics_text("header: Bearer sk-supersecret123")
        self.assertNotIn("sk-supersecret123", out)
        self.assertIn("Bearer ***", out)

    def test_tail_log_scrubbed(self) -> None:
        log = self.outputs / "studio_app.log"
        log.write_text("line1 hf_leakTOKEN123\nline2 ok\n", encoding="utf-8")
        lines = backend._tail_log_scrubbed(log, 40)
        self.assertEqual(len(lines), 2)
        self.assertNotIn("hf_leakTOKEN123", "\n".join(lines))

    def test_tail_log_missing_returns_empty(self) -> None:
        self.assertEqual(backend._tail_log_scrubbed(self.outputs / "missing.log"), [])


class HfTokenSecretTests(unittest.TestCase):
    def test_save_response_has_no_secret(self) -> None:
        with patch.object(backend, "save_hf_token", return_value=True) as m:
            result = backend.api_save_hf_token(backend.HfTokenReq(token="hf_fake1234567890"))
        self.assertEqual(result, {"hf_token_present": True})
        self.assertNotIn("hf_fake1234567890", json.dumps(result))
        m.assert_called_once_with("hf_fake1234567890")

    def test_delete_response_only_bool(self) -> None:
        with patch.object(backend, "delete_hf_token", return_value=True), patch.object(
            backend, "check_hf_token", return_value=False
        ):
            result = backend.api_delete_hf_token()
        self.assertEqual(result, {"hf_token_present": False})

    def test_invalid_token_rejected_without_touching_token_file(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="sec_token_")
        self.addCleanup(tmp.cleanup)
        fake_token_file = Path(tmp.name) / "token"
        with patch.object(studio_config, "HF_TOKEN_FILE", fake_token_file):
            with self.assertRaises(ValueError):
                studio_config.save_hf_token("definitely-not-a-token")
            self.assertFalse(fake_token_file.exists())


class UploadValidationTests(_TmpDirsMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._make_tmp_dirs()

    def test_batch_rejects_empty_list(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload_batch([]))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_batch_rejects_too_many_files(self) -> None:
        files = [_StubUpload("a.png", [b"x"])] * 121
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload_batch(files))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_batch_rejects_disallowed_extension(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload_batch([_StubUpload("payload.exe", [b"MZ"])]))
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("Unsupported file type", ctx.exception.detail)
        # Docs-UX#2: copy lists accepted formats so users can self-correct.
        self.assertIn("videos: MP4, MOV, WebM, MKV, AVI", ctx.exception.detail)
        self.assertIn("photos: JPG, PNG, HEIC", ctx.exception.detail)
        self.assertEqual(list(self.uploads.iterdir()), [])

    def test_batch_rejects_empty_file(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload_batch([_StubUpload("photo.png", [])]))
        self.assertEqual(ctx.exception.status_code, 400)
        # Docs-UX#2: actionable copy names the file and states the limits.
        self.assertIn("Empty upload", ctx.exception.detail)
        self.assertIn("photo.png", ctx.exception.detail)
        self.assertIn("contains no data", ctx.exception.detail)
        self.assertIn("photos up to 25 MB", ctx.exception.detail)
        self.assertIn("videos up to 500 MB", ctx.exception.detail)
        self.assertEqual(list(self.uploads.iterdir()), [])

    def test_batch_oversized_photo_copy_states_limits(self) -> None:
        # Hermetic: shrink the photo cap instead of writing 25 MB.
        photo_cap = patch.object(backend, "MAX_UPLOAD_BYTES", 1)
        photo_cap.start()
        self.addCleanup(photo_cap.stop)
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload_batch([_StubUpload("photo.png", [b"xx"])]))
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertIn("25 MB limit for photos", ctx.exception.detail)
        self.assertIn("Videos and 3D splats are limited to 500 MB each", ctx.exception.detail)
        self.assertEqual(list(self.uploads.iterdir()), [])

    def test_batch_oversized_video_copy_states_limits(self) -> None:
        # Hermetic: shrink the video cap instead of writing 500 MB.
        video_cap = patch.object(backend, "MAX_VIDEO_UPLOAD_BYTES", 1)
        video_cap.start()
        self.addCleanup(video_cap.stop)
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload_batch([_StubUpload("clip.mp4", [b"xx"])]))
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertIn("500 MB limit for videos and 3D splats", ctx.exception.detail)
        self.assertIn("Photos are limited to 25 MB each", ctx.exception.detail)
        self.assertEqual(list(self.uploads.iterdir()), [])

    def test_video_rejects_disallowed_extension(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload_video(_StubUpload("payload.exe", [b"MZ"])))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_video_upload_probe_failure_detail_is_static(self) -> None:
        def _boom(_path):
            raise RuntimeError("boom at /Users/secret/x hf_secretTOKEN123")

        with patch.object(backend, "_probe_and_extract_video_frames", _boom):
            with self.assertRaises(HTTPException) as ctx:
                _run(backend.api_upload_video(_StubUpload("clip.mp4", [b"fake"])))
        detail = ctx.exception.detail
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(detail, "Video upload failed.")
        for leak in ("/Users/secret", "hf_secretTOKEN123", "boom"):
            self.assertNotIn(leak, detail)
        self.assertEqual(list(self.uploads.iterdir()), [])

    def test_single_upload_rejects_empty(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload(_StubUpload("keyframe.png", [])))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_single_upload_enforces_size_limit(self) -> None:
        with patch.object(backend, "MAX_UPLOAD_BYTES", 8):
            with self.assertRaises(HTTPException) as ctx:
                _run(backend.api_upload(_StubUpload("keyframe.png", [b"0123456789"])))
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertEqual(list(self.uploads.iterdir()), [])


class RevealOutputTests(_TmpDirsMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._make_tmp_dirs()

    def test_traversal_rejected(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            backend.api_reveal_output(backend.RevealOutputReq(path="/outputs/../../etc/passwd"))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_missing_file_rejected(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            backend.api_reveal_output(backend.RevealOutputReq(path="/outputs/nope.png"))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_valid_file_uses_argv_list_no_shell(self) -> None:
        f = self.outputs / "clip.png"
        f.write_bytes(b"x")
        with patch.object(backend.subprocess, "Popen") as popen:
            result = backend.api_reveal_output(backend.RevealOutputReq(path="/outputs/clip.png"))
        self.assertTrue(result["revealed"])
        popen.assert_called_once()
        args = popen.call_args[0][0]
        self.assertIsInstance(args, list)
        self.assertEqual(args[0], "open")
        self.assertEqual(args[2], str(f.resolve()))


class PruneUploadsTests(_TmpDirsMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._make_tmp_dirs()

    def test_symlinks_skipped_and_containment_honored(self) -> None:
        outside_target = self.outside / "target.png"
        outside_target.write_bytes(b"t")
        old = self.uploads / "upload_old.png"
        old.write_bytes(b"old")
        os.utime(old, (1000, 1000))
        new = self.uploads / "upload_new.png"
        new.write_bytes(b"new")
        link = self.uploads / "upload_link.png"
        link.symlink_to(outside_target)

        with patch.object(backend, "collect_referenced_upload_paths", return_value=(set(), True)):
            backend._prune_old_uploads("upload_", keep=1)

        self.assertFalse(old.exists())
        self.assertTrue(new.exists())
        self.assertTrue(link.is_symlink())
        self.assertTrue(outside_target.exists())

    def test_referenced_files_kept(self) -> None:
        a = self.uploads / "upload_a.png"
        a.write_bytes(b"a")
        os.utime(a, (1000, 1000))
        b = self.uploads / "upload_b.png"
        b.write_bytes(b"b")
        with patch.object(
            backend, "collect_referenced_upload_paths", return_value=({a.resolve()}, True)
        ):
            backend._prune_old_uploads("upload_", keep=1)
        self.assertTrue(a.exists())
        self.assertTrue(b.exists())

    def test_db_failure_skips_pruning(self) -> None:
        a = self.uploads / "upload_a.png"
        a.write_bytes(b"a")
        os.utime(a, (1000, 1000))
        with patch.object(backend, "collect_referenced_upload_paths", return_value=(set(), False)):
            backend._prune_old_uploads("upload_", keep=1)
        self.assertTrue(a.exists())


class OutputsDenyListMiddlewareTests(unittest.TestCase):
    """Raw-ASGI checks of the /outputs static deny-list (no client URL normalization)."""

    async def _raw_get(self, path: str) -> int:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"127.0.0.1:7899")],
            "client": ("127.0.0.1", 54321),
            "server": ("127.0.0.1", 7899),
        }
        messages: list[dict] = []
        sent_body = False

        async def receive() -> dict:
            nonlocal sent_body
            if sent_body:
                return {"type": "http.disconnect"}
            sent_body = True
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict) -> None:
            messages.append(message)

        await backend.app(scope, receive, send)
        return next(m["status"] for m in messages if m["type"] == "http.response.start")

    def _get(self, path: str) -> int:
        return asyncio.run(self._raw_get(path))

    def test_history_json_denied(self) -> None:
        self.assertEqual(self._get("/outputs/history.json"), 404)

    def test_double_slash_bypass_denied(self) -> None:
        self.assertEqual(self._get("/outputs//history.json"), 404)

    def test_log_files_denied(self) -> None:
        self.assertEqual(self._get("/outputs/app.log"), 404)

    def test_case_variant_denied(self) -> None:
        self.assertEqual(self._get("/outputs/HISTORY.JSON"), 404)

    def test_dot_segments_denied(self) -> None:
        self.assertEqual(self._get("/outputs/.thumbs/x.png"), 404)


if __name__ == "__main__":
    unittest.main()
