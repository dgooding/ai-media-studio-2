"""Regression tests for the /outputs static deny-list (history.json / *.log / dot-dirs).

Cycle 003: ``GET /outputs//history.json`` and ``GET /outputs/%2fhistory.json`` bypassed
the exact-match deny-list in the outputs cache-header middleware and leaked the full
history.json (prompts, seeds, paths) with ``Cache-Control: public``. These tests drive
the ASGI app with raw scopes because httpx's TestClient normalizes/rejects ``//`` paths.
"""

from __future__ import annotations

import asyncio
import unittest

import backend
from studio_core.config import OUTPUTS_DIR


async def _raw_get(path: str) -> tuple[int, bytes]:
    """Call the ASGI app directly with a raw scope (no client-side URL normalization)."""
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
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return status, body


def _get(path: str) -> tuple[int, bytes]:
    return asyncio.run(_raw_get(path))


class TestOutputsDenyList(unittest.TestCase):
    def test_history_json_blocked(self) -> None:
        status, body = _get("/outputs/history.json")
        self.assertEqual(status, 404)
        self.assertEqual(body, b"")

    def test_double_slash_bypass_blocked(self) -> None:
        # uvicorn decodes %2f to / in scope["path"], so both wire forms arrive here
        # as the doubled slash that previously slipped past the exact-match check.
        status, body = _get("/outputs//history.json")
        self.assertEqual(status, 404)
        self.assertEqual(body, b"")

    def test_encoded_slash_form_blocked(self) -> None:
        status, _ = _get("/outputs/%2fhistory.json")
        self.assertNotEqual(status, 200)

    def test_dotdot_bypass_blocked(self) -> None:
        status, _ = _get("/outputs/x/../history.json")
        self.assertEqual(status, 404)

    def test_trailing_slash_history_blocked(self) -> None:
        status, _ = _get("/outputs/history.json/")
        self.assertEqual(status, 404)

    def test_log_files_blocked(self) -> None:
        for path in ("/outputs/app.log", "/outputs/app.log/", "/outputs//app.log"):
            status, _ = _get(path)
            self.assertEqual(status, 404, msg=path)

    def test_dot_directories_blocked(self) -> None:
        for path in ("/outputs/.thumbs/x.png", "/outputs/.trash/index.json"):
            status, _ = _get(path)
            self.assertEqual(status, 404, msg=path)

    def test_case_variants_blocked(self) -> None:
        # macOS APFS resolves files case-insensitively, so /outputs/HISTORY.JSON
        # would otherwise serve history.json; *.log has the same exposure.
        for path in (
            "/outputs/HISTORY.JSON",
            "/outputs/History.Json",
            "/outputs//HISTORY.JSON",
            "/outputs/HISTORY.JSON/",
            "/outputs/APP.LOG",
            "/outputs/Blind.H2.LOG",
        ):
            status, body = _get(path)
            self.assertEqual(status, 404, msg=path)
            self.assertEqual(body, b"", msg=path)

    def test_encoded_variants_blocked(self) -> None:
        for path in (
            "/outputs/%2fhistory.json",
            "/outputs/%2fHISTORY.JSON",
            "/outputs/%2e%2e/history.json",
            "/outputs/%2e/history.json",
            "/outputs/%2e%2e/.trash/x.png",
        ):
            status, body = _get(path)
            self.assertNotEqual(status, 200, msg=path)
            self.assertEqual(status, 404, msg=path)
            self.assertEqual(body, b"", msg=path)

    def test_legitimate_file_still_served(self) -> None:
        # Uses TestClient (normal serving involves streamed bodies that the raw
        # ASGI harness above does not fully forward); legitimate paths contain no
        # "//" so client-side normalization is irrelevant here.
        from fastapi.testclient import TestClient

        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        probe = OUTPUTS_DIR / "crew_denylist_probe.txt"
        probe.write_text("probe-ok", encoding="utf-8")
        try:
            client = TestClient(backend.app, base_url="http://127.0.0.1")
            resp = client.get("/outputs/crew_denylist_probe.txt")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.content, b"probe-ok")
        finally:
            probe.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()