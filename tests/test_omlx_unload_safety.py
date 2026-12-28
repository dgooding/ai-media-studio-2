"""Offline regression tests for admin_api offload safety in studio_core/omlx.py."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from studio_core import omlx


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


def _fake_bin() -> MagicMock:
    m = MagicMock()
    m.exists.return_value = True
    return m


class TestOmlxUnloadSafety(unittest.TestCase):
    def _run(
        self,
        loaded: list[str],
        models: list[dict],
        post_hook=None,
        subprocess_run: MagicMock | None = None,
    ) -> tuple[dict, _FakeClient, MagicMock, MagicMock]:
        client = _FakeClient(models=models, post_hook=post_hook)
        fake_status = {
            "online": True,
            "model_id": loaded[0] if loaded else None,
            "model_memory_gb": 20.0,
            "active_requests": 0,
            "loaded_models": loaded,
        }
        fake_mem = {"available_gb": 10.0, "used_gb": 54.0, "total_gb": 64.0, "percent": 84.0}
        fake_cfg = {"omlx_admin_token": "test-token", "small_llm_max_gb": 12.0}
        subprocess_run = subprocess_run or MagicMock()
        with (
            patch.object(omlx, "cancel_scheduled_omlx_restore", return_value=False),
            patch.object(omlx, "load_config", return_value=fake_cfg),
            patch.object(omlx, "get_omlx_status", return_value=fake_status),
            patch.object(omlx, "get_memory_telemetry", return_value=fake_mem),
            patch.object(omlx, "OMLX_PLIST", _fake_bin()),
            patch.object(omlx, "OMLX_BIN", _fake_bin()),
            patch.object(omlx, "_wait_omlx", return_value=True) as wait_mock,
            patch.object(omlx.httpx, "Client", lambda *a, **k: client),
            patch.object(omlx.subprocess, "run", subprocess_run),
        ):
            result = omlx.offload_omlx_if_needed(40.0)
        return result, client, subprocess_run, wait_mock

    def test_model_id_with_slash_and_spaces_is_percent_encoded(self) -> None:
        mid = "org/model with space"
        result, client, subprocess_run, wait_mock = self._run(
            loaded=[mid],
            models=[{"id": mid, "actual_size": 20 * 1024**3}],
        )
        self.assertTrue(
            any(u.endswith("/admin/api/models/org%2Fmodel%20with%20space/unload") for u in client.posted),
            client.posted,
        )
        self.assertTrue(result["offloaded"])
        self.assertEqual(result.get("method"), "admin_api")
        subprocess_run.assert_not_called()
        wait_mock.assert_not_called()

    def test_later_unload_failure_does_not_trigger_bootout(self) -> None:
        def hook(url: str):
            if "/model-two/unload" in url:
                raise RuntimeError("boom")
            return None

        result, client, subprocess_run, wait_mock = self._run(
            loaded=["model-one", "model-two"],
            models=[
                {"id": "model-one", "actual_size": 20 * 1024**3},
                {"id": "model-two", "actual_size": 20 * 1024**3},
            ],
            post_hook=hook,
        )
        self.assertTrue(result["offloaded"])
        self.assertEqual(result.get("method"), "admin_api")
        self.assertIn("model-two", result.get("reason", ""))
        subprocess_run.assert_not_called()
        wait_mock.assert_not_called()
        self.assertTrue(any(u.endswith("/admin/api/models/model-one/unload") for u in client.posted), client.posted)

    def test_hot_cache_clear_failure_does_not_trigger_bootout(self) -> None:
        def hook(url: str):
            if url.endswith("/admin/api/hot-cache/clear"):
                raise RuntimeError("cache boom")
            return None

        result, client, subprocess_run, wait_mock = self._run(
            loaded=["model-one"],
            models=[{"id": "model-one", "actual_size": 20 * 1024**3}],
            post_hook=hook,
        )
        self.assertTrue(result["offloaded"])
        self.assertEqual(result.get("method"), "admin_api")
        self.assertIn("hot-cache clear", result.get("reason", ""))
        subprocess_run.assert_not_called()
        wait_mock.assert_not_called()

    def test_all_unloads_failed_and_no_kept_falls_through_to_bootout(self) -> None:
        def hook(url: str):
            if "/unload" in url:
                raise RuntimeError("unload boom")
            return None

        fake_res = MagicMock()
        fake_res.returncode = 0
        fake_res.stdout = ""
        fake_res.stderr = ""
        subprocess_run = MagicMock(return_value=fake_res)
        result, client, subprocess_run, wait_mock = self._run(
            loaded=["big-model"],
            models=[{"id": "big-model", "actual_size": 20 * 1024**3}],
            post_hook=hook,
            subprocess_run=subprocess_run,
        )
        self.assertNotIn("Kept small local LLM", result.get("reason", ""))
        self.assertTrue(result["offloaded"])
        self.assertEqual(result.get("method"), "launchd_bootout")
        subprocess_run.assert_called()
        first_cmd = subprocess_run.call_args_list[0].args[0]
        self.assertEqual(first_cmd[:2], ["launchctl", "bootout"])
        wait_mock.assert_called()


if __name__ == "__main__":
    unittest.main()
