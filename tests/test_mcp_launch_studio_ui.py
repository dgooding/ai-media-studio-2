"""Hermetic regression tests for MCP launch_studio_ui guards (solo cycle item).

Two failure modes are covered:
1. Duplicate uvicorn spawn: concurrent launch_studio_ui calls must serialize via
   flock and re-check liveness inside the lock, so only one server ever spawns.
2. Uncaught int(cfg["port"]): a non-integer or out-of-range port in config.json
   must fall back to 7860 instead of crashing the MCP tool.

All tests are hermetic: STUDIO_HOME points at a temp tree and httpx, subprocess,
load_config and time.sleep are mocked, so no real server, browser or process is
ever started and nothing outside the temp dir is touched.
"""

from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import mcp_server


class _FakeResponse:
    def __init__(self, status_code: int = 200) -> None:
        self.status_code = status_code


class LaunchStudioUiTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)

        patchers = [
            mock.patch.object(mcp_server, "STUDIO_HOME", self.home),
            mock.patch.object(mcp_server, "load_config", return_value={"host": "127.0.0.1", "port": 7860}),
            mock.patch.object(mcp_server.httpx, "get"),
            mock.patch.object(mcp_server.subprocess, "Popen"),
            mock.patch.object(mcp_server.subprocess, "run"),
            mock.patch.object(mcp_server.time, "sleep"),
        ]
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        self.load_config = mcp_server.load_config
        self.http_get = mcp_server.httpx.get
        self.popen = mcp_server.subprocess.Popen
        self.run = mcp_server.subprocess.run
        # Default: server down, child stays alive but never serves.
        self.http_get.side_effect = ConnectionError("down")
        self.proc = mock.Mock()
        self.proc.pid = 4242
        self.proc.poll.return_value = None
        self.popen.return_value = self.proc

    def _result(self) -> dict:
        return mcp_server.launch_studio_ui()

    # --- port guard ---------------------------------------------------------

    def test_non_integer_port_falls_back_to_default(self) -> None:
        self.load_config.return_value = {"host": "127.0.0.1", "port": "not-a-port"}
        res = self._result()
        self.assertEqual(res["url"], "http://127.0.0.1:7860")
        self.assertFalse(res["already_running"])

    def test_bad_port_values_fall_back_without_raising(self) -> None:
        for bad in (None, 0, -1, 99999, 70000.5, [7860], {"p": 1}):
            with self.subTest(port=bad):
                self.load_config.return_value = {"port": bad}
                res = self._result()
                self.assertEqual(res["url"], "http://127.0.0.1:7860")

    def test_valid_custom_port_is_used(self) -> None:
        self.load_config.return_value = {"host": "127.0.0.1", "port": "7901"}
        res = self._result()
        self.assertEqual(res["url"], "http://127.0.0.1:7901")
        argv = self.popen.call_args.args[0]
        self.assertEqual(argv[argv.index("--port") + 1], "7901")

    def test_missing_host_defaults_to_loopback(self) -> None:
        self.load_config.return_value = {}
        res = self._result()
        self.assertTrue(res["url"].startswith("http://127.0.0.1:"))

    # --- spawn behavior ------------------------------------------------------

    def test_already_running_skips_spawn(self) -> None:
        self.http_get.side_effect = None
        self.http_get.return_value = _FakeResponse(200)
        res = self._result()
        self.assertTrue(res["already_running"])
        self.assertIsNone(res["pid"])
        self.popen.assert_not_called()

    def test_down_server_spawns_isolated_uvicorn_once(self) -> None:
        self.http_get.side_effect = [ConnectionError("down"), _FakeResponse(200)]
        res = self._result()
        self.assertFalse(res["already_running"])
        self.assertEqual(res["pid"], 4242)
        self.popen.assert_called_once()
        kwargs = self.popen.call_args.kwargs
        self.assertTrue(kwargs["start_new_session"])  # idle-RAM invariant
        self.assertEqual(kwargs["cwd"], str(self.home))
        argv = self.popen.call_args.args[0]
        self.assertEqual(argv[1:4], ["-m", "uvicorn", "backend:app"])

    def test_spawned_child_exit_stops_readiness_wait(self) -> None:
        # uvicorn dies immediately (e.g. port conflict): no 25-iteration hang.
        self.proc.poll.return_value = 1
        res = self._result()
        self.assertFalse(res["already_running"])
        self.assertEqual(res["pid"], 4242)
        self.popen.assert_called_once()
        # One liveness probe (inside the lock) only; the poll loop breaks on exit.
        self.assertEqual(self.http_get.call_count, 1)

    def test_lock_file_and_browser_open(self) -> None:
        self.http_get.side_effect = None
        self.http_get.return_value = _FakeResponse(200)
        res = self._result()
        self.assertTrue((self.home / "outputs" / ".studio_ui.lock").is_file())
        self.run.assert_called_once_with(["open", res["url"]], check=False)

    # --- duplicate-spawn guard ------------------------------------------------

    def test_sequential_calls_spawn_only_once(self) -> None:
        # First call spawns; second call re-checks under the lock and sees 200.
        self.http_get.side_effect = [ConnectionError("down"), _FakeResponse(200)]
        first = self._result()
        self.http_get.side_effect = None
        self.http_get.return_value = _FakeResponse(200)
        second = self._result()
        self.assertFalse(first["already_running"])
        self.assertTrue(second["already_running"])
        self.popen.assert_called_once()

    def test_concurrent_calls_spawn_only_once(self) -> None:
        # Two threads race launch_studio_ui; flock + in-lock re-check must
        # collapse them into exactly one uvicorn spawn regardless of order.
        spawned = threading.Event()

        def http_side_effect(*_args, **_kwargs):
            if spawned.is_set():
                return _FakeResponse(200)
            raise ConnectionError("down")

        def popen_side_effect(*_args, **_kwargs):
            spawned.set()  # once a child exists, the port is (about to be) served
            return self.proc

        self.http_get.side_effect = http_side_effect
        self.popen.side_effect = popen_side_effect
        results: list[dict] = []
        barrier = threading.Barrier(2)

        def worker() -> None:
            barrier.wait(timeout=5)
            results.append(self._result())

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)
        self.assertEqual(len(results), 2)
        self.assertEqual(sum(1 for r in results if not r["already_running"]), 1)
        self.popen.assert_called_once()


if __name__ == "__main__":
    unittest.main()