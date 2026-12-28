"""Offline regression tests for SSE job stream replay/close and safety guards.

Cycle backlog #5: terminal jobs must always close the stream with a terminal event
(even when Last-Event-ID >= final seq), malformed Last-Event-ID headers must never
500, subscribers must not leak, and DELETE /api/models/cache maps busy RuntimeError
to 409. All tests patch an isolated JobManager; no files or services are touched.
"""

from __future__ import annotations

import asyncio
import json
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient
from starlette.requests import Request

import backend
from studio_core import runner


def _parse_sse(body: str) -> list[dict]:
    events: list[dict] = []
    for block in body.strip().split("\n\n"):
        data = [ln[5:].strip() for ln in block.splitlines() if ln.startswith("data:")]
        if data:
            events.append(json.loads("\n".join(data)))
    return events


def _seed_job(jm: runner.JobManager, jid: str, status: str, events: list[dict], result=None, error=None) -> dict:
    job = {
        "id": jid,
        "kind": "test",
        "status": status,
        "logs": [],
        "events": events,
        "_seq": events[-1]["seq"] if events else 0,
        "result": result,
        "error": error,
        "started_at": time.time(),
        "finished_at": time.time(),
    }
    with jm._lock:
        jm._jobs[jid] = job
    return job


class SseEventsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.jm = runner.JobManager()
        self._patch = mock.patch.object(backend, "JOB_MANAGER", self.jm)
        self._patch.start()
        self.client = TestClient(backend.app, base_url="http://127.0.0.1")

    def tearDown(self) -> None:
        self._patch.stop()

    def _terminal_events(self, status: str, jid: str) -> tuple[list[dict], object, object]:
        result = {"ok": True} if status == "done" else None
        error = "boom" if status == "error" else None
        events = [
            {"type": "log", "job_id": jid, "seq": 1, "line": "one"},
            {"type": "log", "job_id": jid, "seq": 2, "line": "two"},
            {"type": status, "job_id": jid, "seq": 3, "result": result, "error": error},
        ]
        return events, result, error

    def test_reconnect_at_or_past_final_seq_closes_with_terminal(self) -> None:
        for status in ("done", "error", "killed"):
            with self.subTest(status=status):
                jid = f"job-{status}"
                events, result, error = self._terminal_events(status, jid)
                _seed_job(self.jm, jid, status, events, result=result, error=error)

                for hdr in ("3", "9"):
                    resp = self.client.get(f"/api/jobs/{jid}/events", headers={"Last-Event-ID": hdr})
                    self.assertEqual(resp.status_code, 200)
                    parsed = _parse_sse(resp.text)
                    self.assertEqual(len(parsed), 1, parsed)
                    term = parsed[0]
                    self.assertEqual(term["type"], status)
                    self.assertEqual(term["job_id"], jid)
                    self.assertEqual(term.get("seq"), 3)
                    self.assertEqual(term.get("result"), result)
                    self.assertEqual(term.get("error"), error)

    def test_reconnect_before_final_seq_replays_once_without_duplicate_terminal(self) -> None:
        for status in ("done", "error", "killed"):
            with self.subTest(status=status):
                jid = f"replay-{status}"
                events, result, error = self._terminal_events(status, jid)
                _seed_job(self.jm, jid, status, events, result=result, error=error)

                resp = self.client.get(f"/api/jobs/{jid}/events", headers={"Last-Event-ID": "1"})
                self.assertEqual(resp.status_code, 200)
                parsed = _parse_sse(resp.text)
                self.assertEqual([ev.get("seq") for ev in parsed], [2, 3])
                terminals = [ev for ev in parsed if ev["type"] in ("done", "error", "killed")]
                self.assertEqual(len(terminals), 1)

    def test_query_last_event_id_bounds_and_replay(self) -> None:
        jid = "query-done"
        events, result, error = self._terminal_events("done", jid)
        _seed_job(self.jm, jid, "done", events, result=result, error=error)

        resp = self.client.get(f"/api/jobs/{jid}/events", params={"last_event_id": 3})
        self.assertEqual(resp.status_code, 200)
        parsed = _parse_sse(resp.text)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["type"], "done")

        too_big = self.client.get(f"/api/jobs/{jid}/events", params={"last_event_id": 10**12 + 1})
        self.assertEqual(too_big.status_code, 422)
        negative = self.client.get(f"/api/jobs/{jid}/events", params={"last_event_id": -1})
        self.assertEqual(negative.status_code, 422)

    def test_malformed_last_event_id_headers_never_500(self) -> None:
        jid = "malformed"
        events, result, error = self._terminal_events("done", jid)
        _seed_job(self.jm, jid, "done", events, result=result, error=error)

        for hdr in ("9" * 5000, "-1", "abc", "", "1.5"):
            with self.subTest(hdr=hdr[:12]):
                resp = self.client.get(f"/api/jobs/{jid}/events", headers={"Last-Event-ID": hdr})
                self.assertEqual(resp.status_code, 200)
                parsed = _parse_sse(resp.text)
                self.assertEqual(len(parsed), 1, parsed)
                self.assertEqual(parsed[0]["type"], "done")

        # Unicode digit '²' cannot be sent through httpx (ascii headers); exercise
        # the endpoint with a raw Starlette Request so int() is never called on it.
        async def call_raw() -> tuple[int, str]:
            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": f"/api/jobs/{jid}/events",
                "raw_path": f"/api/jobs/{jid}/events".encode(),
                "query_string": b"",
                "headers": [(b"last-event-id", "\u00b2".encode("latin-1"))],
                "client": ("127.0.0.1", 12345),
                "server": ("127.0.0.1", 7860),
            }
            req = Request(scope, receive=None)
            response = await backend.api_job_events(jid, req, last_event_id=0)
            chunks: list[str] = []
            async for chunk in response.body_iterator:
                chunks.append(chunk if isinstance(chunk, str) else chunk.decode())
            return response.status_code, "".join(chunks)

        status_code, body = asyncio.run(call_raw())
        self.assertEqual(status_code, 200)
        parsed = _parse_sse(body)
        self.assertEqual(len(parsed), 1, parsed)
        self.assertEqual(parsed[0]["type"], "done")

    def test_stream_headers_disable_caching_and_buffering(self) -> None:
        jid = "headers"
        events, result, error = self._terminal_events("done", jid)
        _seed_job(self.jm, jid, "done", events, result=result, error=error)

        resp = self.client.get(f"/api/jobs/{jid}/events")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("no-cache", resp.headers.get("cache-control", ""))
        self.assertIn("no-transform", resp.headers.get("cache-control", ""))
        self.assertEqual(resp.headers.get("x-accel-buffering"), "no")

    def test_no_subscriber_leak_on_terminal_missing_or_unsubscribe(self) -> None:
        async def scenario() -> None:
            jm = runner.JobManager()
            events, result, error = self._terminal_events("done", "term")
            _seed_job(jm, "term", "done", events, result=result, error=error)

            q = jm.subscribe("term", last_event_id=0)
            self.assertNotIn("term", jm._subscribers)
            drained = []
            while not q.empty():
                drained.append(q.get_nowait())
            self.assertEqual(drained[-1]["type"], "done")

            q_missing = jm.subscribe("pruned-away", last_event_id=0)
            self.assertNotIn("pruned-away", jm._subscribers)
            self.assertEqual(q_missing.get_nowait()["type"], "error")

            _seed_job(jm, "running", "running", [])
            q1 = jm.subscribe("running", last_event_id=0)
            q2 = jm.subscribe("running", last_event_id=0)
            self.assertEqual(len(jm._subscribers.get("running", [])), 2)
            jm.unsubscribe("running", q1)
            self.assertEqual(len(jm._subscribers.get("running", [])), 1)
            jm.unsubscribe("running", q2)
            self.assertNotIn("running", jm._subscribers)

        asyncio.run(scenario())

    def test_delete_model_cache_runtime_error_returns_409(self) -> None:
        with mock.patch.object(backend, "delete_model_cache", side_effect=RuntimeError("cache is busy")):
            resp = self.client.delete("/api/models/cache", params={"repo_id": "owner/repo"})
        self.assertEqual(resp.status_code, 409)
        self.assertIn("cache is busy", resp.json().get("detail", ""))


if __name__ == "__main__":
    unittest.main()
