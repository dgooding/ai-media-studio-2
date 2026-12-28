"""Offline regression tests for oMLX restore timer generation race + offload nits."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from studio_core import omlx


class _FakeTimer:
    def __init__(self, delay, fn, args=(), kwargs=None) -> None:
        self.delay = delay
        self.fn = fn
        self.args = args
        self.kwargs = kwargs or {}
        self.daemon = False
        self.started = False
        self.cancelled = False

    def start(self) -> None:
        self.started = True

    def cancel(self) -> None:
        self.cancelled = True

    def fire(self) -> None:
        """Simulate the timer thread racing to invoke its callback after cancellation."""
        self.fn(*self.args, **self.kwargs)


class _FakeResponse:
    def __init__(self, status_code: int = 200, payload: dict | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeClient:
    def __init__(self, models: list[dict], post_hook=None) -> None:
        self.models = models
        self.post_hook = post_hook
        self.posted: list[str] = []

    def __enter__(self) -> "_FakeClient":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def get(self, url: str, **kwargs: object) -> _FakeResponse:
        return _FakeResponse(200, {"models": self.models})

    def post(self, url: str, **kwargs: object) -> _FakeResponse:
        self.posted.append(url)
        if self.post_hook is not None:
            res = self.post_hook(url)
            if res is not None:
                return res
        return _FakeResponse(200, {})


class TestOmlxRestoreTimer(unittest.TestCase):
    def setUp(self) -> None:
        with omlx._restore_lock:
            omlx._restore_timer = None
            omlx._restore_gen = 0
        self.timers: list[_FakeTimer] = []
        self._timer_patch = patch.object(omlx.threading, "Timer", self._make_timer)
        self._timer_patch.start()

    def tearDown(self) -> None:
        self._timer_patch.stop()
        with omlx._restore_lock:
            omlx._restore_timer = None
            omlx._restore_gen = 0

    def _make_timer(self, delay, fn, args=(), kwargs=None) -> _FakeTimer:
        timer = _FakeTimer(delay, fn, args=args, kwargs=kwargs)
        self.timers.append(timer)
        return timer

    def test_stale_timer_after_reschedule_noops_and_keeps_newer_handle(self) -> None:
        with patch.object(omlx, "restore_omlx_after_offload") as restore:
            omlx.schedule_omlx_restore("launchd_bootout", delay=4.0)
            omlx.schedule_omlx_restore("launchd_bootout", delay=4.0)
            self.assertEqual(len(self.timers), 2)
            t1, t2 = self.timers
            self.assertTrue(t1.cancelled)
            self.assertTrue(t1.started)
            self.assertTrue(t2.started)
            self.assertIs(omlx._restore_timer, t2)

            # T1 already raced past cancel() and fires after T2 was scheduled.
            t1.fire()

            restore.assert_not_called()
            self.assertIs(omlx._restore_timer, t2)
            self.assertFalse(t2.cancelled)

            # Cancel still sees (and cancels) the latest active handle.
            self.assertTrue(omlx.cancel_scheduled_omlx_restore())
            self.assertTrue(t2.cancelled)
            self.assertIsNone(omlx._restore_timer)
            self.assertFalse(omlx.cancel_scheduled_omlx_restore())

    def test_latest_timer_runs_restore_and_clears_handle(self) -> None:
        with patch.object(omlx, "restore_omlx_after_offload") as restore:
            omlx.schedule_omlx_restore("launchd_bootout", delay=4.0)
            t1 = self.timers[-1]
            t1.fire()
            restore.assert_called_once_with("launchd_bootout")
            self.assertIsNone(omlx._restore_timer)
            self.assertFalse(omlx.cancel_scheduled_omlx_restore())

    def test_cancel_invalidates_fired_race(self) -> None:
        with patch.object(omlx, "restore_omlx_after_offload") as restore:
            omlx.schedule_omlx_restore("omlx_stop", delay=4.0)
            t1 = self.timers[-1]
            self.assertTrue(omlx.cancel_scheduled_omlx_restore())
            # Timer thread fires after cancel returned and cleared the handle.
            t1.fire()
            restore.assert_not_called()
            self.assertIsNone(omlx._restore_timer)

    def test_admin_api_method_does_not_schedule(self) -> None:
        omlx.schedule_omlx_restore("admin_api", delay=4.0)
        self.assertEqual(self.timers, [])
        self.assertIsNone(omlx._restore_timer)
        self.assertFalse(omlx.cancel_scheduled_omlx_restore())


class TestOmlxOffloadNits(unittest.TestCase):
    def _run(
        self,
        loaded: list[str],
        models: list[dict],
        post_hook=None,
        keep_small_llm: bool = False,
        model_memory_gb: float = 35.0,
    ):
        client = _FakeClient(models=models, post_hook=post_hook)
        fake_status = {
            "online": True,
            "model_id": loaded[0] if loaded else None,
            "model_memory_gb": model_memory_gb,
            "active_requests": 0,
            "loaded_models": loaded,
        }
        fake_mem = {"available_gb": 10.0, "used_gb": 54.0, "total_gb": 64.0, "percent": 84.0}
        fake_cfg = {"omlx_admin_token": "test-token", "small_llm_max_gb": 12.0}
        fake_plist = MagicMock()
        fake_plist.exists.return_value = True
        fake_res = MagicMock()
        fake_res.returncode = 0
        fake_res.stdout = ""
        fake_res.stderr = ""
        subprocess_run = MagicMock(return_value=fake_res)
        with (
            patch.object(omlx, "cancel_scheduled_omlx_restore", return_value=False),
            patch.object(omlx, "load_config", return_value=fake_cfg),
            patch.object(omlx, "get_omlx_status", return_value=fake_status),
            patch.object(omlx, "get_memory_telemetry", return_value=fake_mem),
            patch.object(omlx, "OMLX_PLIST", fake_plist),
            patch.object(omlx, "OMLX_BIN", MagicMock(exists=MagicMock(return_value=True))),
            patch.object(omlx, "_wait_omlx", return_value=True),
            patch.object(omlx.httpx, "Client", lambda *a, **k: client),
            patch.object(omlx.subprocess, "run", subprocess_run),
            patch.object(omlx.time, "sleep", return_value=None),
        ):
            result = omlx.offload_omlx_if_needed(40.0, keep_small_llm=keep_small_llm)
        return result, client, subprocess_run

    def test_hot_cache_clear_skipped_when_all_unloads_failed(self) -> None:
        def hook(url: str):
            if "/unload" in url:
                raise RuntimeError("unload boom")
            return None

        result, client, subprocess_run = self._run(
            loaded=["big-model"],
            models=[{"id": "big-model", "actual_size": 20 * 1024**3}],
            post_hook=hook,
        )
        self.assertFalse(any(u.endswith("/admin/api/hot-cache/clear") for u in client.posted), client.posted)
        self.assertEqual(result.get("method"), "launchd_bootout")
        subprocess_run.assert_called()

    def test_freed_gb_sums_only_unloaded_models(self) -> None:
        def hook(url: str):
            if "/models/model-a/unload" in url:
                raise RuntimeError("unload boom")
            return None

        result, client, subprocess_run = self._run(
            loaded=["model-a", "model-b"],
            models=[
                {"id": "model-a", "actual_size": 20 * 1024**3},
                {"id": "model-b", "actual_size": 15 * 1024**3},
            ],
            post_hook=hook,
            keep_small_llm=False,
            model_memory_gb=35.0,
        )
        self.assertTrue(result["offloaded"])
        self.assertEqual(result.get("method"), "admin_api")
        self.assertEqual(result.get("freed_gb"), 15.0)
        self.assertIn("~15.0 GB", result.get("reason", ""))
        subprocess_run.assert_not_called()

    def test_freed_gb_falls_back_to_mem_gb_when_sizes_missing(self) -> None:
        result, client, subprocess_run = self._run(
            loaded=["model-a"],
            models=[],
            keep_small_llm=False,
            model_memory_gb=35.0,
        )
        self.assertTrue(result["offloaded"])
        self.assertEqual(result.get("freed_gb"), 35.0)
        subprocess_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
