"""Docs-UX backlog #2: clearer upload error messages.

Upload errors must (a) list accepted formats on unsupported-type, (b) state the
actual MB limit for that endpoint on exceeds-size, and (c) be actionable on
empty files. Pins exact detail strings AND status codes — closes the coverage
gap where no test asserted the exceeds-size-limit / Empty-upload strings.

Hermetic: TemporaryDirectory + mock.patch with addCleanup (same pattern as
tests/test_security_endpoints.py). Nothing touches real outputs/ or the network.
"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

import backend

_TWO_MB = 2 * 1024 * 1024


class _StubUpload:
    """Minimal UploadFile stand-in: filename + async read() over canned chunks."""

    def __init__(self, filename: str, chunks: list[bytes]) -> None:
        self.filename = filename
        self._chunks = list(chunks)

    async def read(self, size: int = -1) -> bytes:
        if not self._chunks:
            return b""
        return self._chunks.pop(0)


def _run(coro):
    return asyncio.run(coro)


class _TmpUploadsMixin:
    """Patches backend.UPLOADS_DIR into a fresh TemporaryDirectory."""

    def _make_tmp_uploads(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="upload_msg_test_")
        self.addCleanup(tmp.cleanup)
        self.uploads = Path(tmp.name) / "uploads"
        self.uploads.mkdir()
        patcher = patch.object(backend, "UPLOADS_DIR", self.uploads)
        patcher.start()
        self.addCleanup(patcher.stop)


class LimitLabelTests(unittest.TestCase):
    def test_label_matches_real_constants(self) -> None:
        self.assertEqual(backend._limit_mb_label(backend.MAX_UPLOAD_BYTES), "25 MB")
        self.assertEqual(backend._limit_mb_label(backend.MAX_VIDEO_UPLOAD_BYTES), "500 MB")

    def test_label_handles_sub_megabyte_limits(self) -> None:
        self.assertEqual(backend._limit_mb_label(8), "0 MB")


class BatchUploadErrorTests(_TmpUploadsMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._make_tmp_uploads()

    def test_unsupported_type_lists_accepted_formats(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload_batch([_StubUpload("payload.exe", [b"MZ"])]))
        self.assertEqual(ctx.exception.status_code, 400)
        detail = ctx.exception.detail
        self.assertTrue(detail.startswith("Unsupported file type: .exe"))
        for fmt in ("MP4", "MOV", "M4V", "WEBM", "MKV", "AVI",
                    "JPG", "PNG", "WEBP", "HEIC", "HEIF", "AVIF", "BMP", "TIFF", "GIF"):
            self.assertIn(fmt, detail)
        self.assertEqual(list(self.uploads.iterdir()), [])

    def test_photo_oversize_states_actual_limit(self) -> None:
        with patch.object(backend, "MAX_UPLOAD_BYTES", _TWO_MB):
            with self.assertRaises(HTTPException) as ctx:
                _run(backend.api_upload_batch([_StubUpload("photo.png", [b"x" * (_TWO_MB + 1)])]))
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertEqual(
            ctx.exception.detail,
            "Uploaded file exceeds the 2 MB limit for photo uploads.",
        )
        self.assertEqual(list(self.uploads.iterdir()), [])

    def test_video_oversize_states_actual_limit(self) -> None:
        with patch.object(backend, "MAX_VIDEO_UPLOAD_BYTES", _TWO_MB):
            with self.assertRaises(HTTPException) as ctx:
                _run(backend.api_upload_batch([_StubUpload("clip.mp4", [b"x" * (_TWO_MB + 1)])]))
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertEqual(
            ctx.exception.detail,
            "Uploaded file exceeds the 2 MB limit for video uploads.",
        )
        self.assertEqual(list(self.uploads.iterdir()), [])

    def test_empty_upload_is_actionable(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload_batch([_StubUpload("photo.png", [])]))
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(
            ctx.exception.detail,
            "Empty upload: the file contains no data. Choose a non-empty file and try again.",
        )
        self.assertEqual(list(self.uploads.iterdir()), [])


class VideoUploadErrorTests(_TmpUploadsMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._make_tmp_uploads()

    def test_oversize_states_actual_limit(self) -> None:
        with patch.object(backend, "MAX_VIDEO_UPLOAD_BYTES", _TWO_MB):
            with self.assertRaises(HTTPException) as ctx:
                _run(backend.api_upload_video(_StubUpload("clip.mp4", [b"x" * (_TWO_MB + 1)])))
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertEqual(ctx.exception.detail, "Video exceeds the 2 MB limit.")
        self.assertEqual(list(self.uploads.iterdir()), [])

    def test_empty_upload_is_actionable(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload_video(_StubUpload("clip.mp4", [])))
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(
            ctx.exception.detail,
            "Empty video upload: the file contains no data. Choose a non-empty video file and try again.",
        )
        self.assertEqual(list(self.uploads.iterdir()), [])


class SingleUploadErrorTests(_TmpUploadsMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._make_tmp_uploads()

    def test_oversize_states_actual_limit(self) -> None:
        with patch.object(backend, "MAX_UPLOAD_BYTES", _TWO_MB):
            with self.assertRaises(HTTPException) as ctx:
                _run(backend.api_upload(_StubUpload("keyframe.png", [b"x" * (_TWO_MB + 1)])))
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertEqual(ctx.exception.detail, "Upload exceeds the 2 MB limit.")
        self.assertEqual(list(self.uploads.iterdir()), [])

    def test_empty_upload_is_actionable(self) -> None:
        with self.assertRaises(HTTPException) as ctx:
            _run(backend.api_upload(_StubUpload("keyframe.png", [])))
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(
            ctx.exception.detail,
            "Empty upload: the file contains no data. Choose a non-empty image file and try again.",
        )
        self.assertEqual(list(self.uploads.iterdir()), [])


if __name__ == "__main__":
    unittest.main()