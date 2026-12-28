"""Hermetic regression tests for bounded MCP render waits (solo bank cycle item).

Audit finding (2026-12-28): the four render MCP tools called
``JOB_MANAGER.wait_for_job(job_id)`` with no explicit timeout and surfaced the
runner's bare ``TimeoutError`` with no job context. Fix: the additive
``_wait_for_render_job`` helper passes a per-tool-class bound and re-raises a
clear ``TimeoutError`` naming the job id, its current status, and the fact that
the job keeps running in the background.

All tests are hermetic: JOB_MANAGER and the job starters are mocked (or a fresh
side-effect-free JobManager instance is used); no real render, subprocess, or
network is ever started.
"""

from __future__ import annotations

import unittest
from unittest import mock

import mcp_server
from studio_core.runner import JobManager


def _patch_job_manager(case: unittest.TestCase) -> mock.MagicMock:
    patcher = mock.patch.object(mcp_server, "JOB_MANAGER")
    jm = patcher.start()
    case.addCleanup(patcher.stop)
    return jm


class BoundedWaitHelperTest(unittest.TestCase):
    """_wait_for_render_job contract."""

    def test_success_returns_result_and_passes_bound(self) -> None:
        jm = _patch_job_manager(self)
        jm.wait_for_job.return_value = {"job_id": "j1", "status": "done"}
        out = mcp_server._wait_for_render_job("j1", 42.0)
        self.assertEqual(out, {"job_id": "j1", "status": "done"})
        jm.wait_for_job.assert_called_once_with("j1", timeout=42.0)

    def test_timeout_error_names_job_status_and_bound(self) -> None:
        jm = _patch_job_manager(self)
        jm.wait_for_job.side_effect = TimeoutError("Job j9 timed out after 900s")
        jm.get_job.return_value = {"status": "running"}
        with self.assertRaises(TimeoutError) as ctx:
            mcp_server._wait_for_render_job("j9", 900.0)
        msg = str(ctx.exception)
        self.assertIn("j9", msg)
        self.assertIn("900s", msg)
        self.assertIn("running", msg)
        self.assertIn("background", msg)

    def test_timeout_error_handles_evicted_job(self) -> None:
        jm = _patch_job_manager(self)
        jm.wait_for_job.side_effect = TimeoutError("boom")
        jm.get_job.return_value = None
        with self.assertRaises(TimeoutError) as ctx:
            mcp_server._wait_for_render_job("gone", 60.0)
        msg = str(ctx.exception)
        self.assertIn("gone", msg)
        self.assertIn("unknown", msg)

    def test_job_error_propagates_unchanged(self) -> None:
        jm = _patch_job_manager(self)
        jm.wait_for_job.side_effect = RuntimeError("subprocess failed: OOM")
        with self.assertRaises(RuntimeError) as ctx:
            mcp_server._wait_for_render_job("j2", 60.0)
        self.assertIn("OOM", str(ctx.exception))

    def test_nonpositive_timeout_rejected_before_waiting(self) -> None:
        jm = _patch_job_manager(self)
        for bad in (0, -1, -0.5):
            with self.assertRaises(ValueError, msg=f"timeout={bad!r}"):
                mcp_server._wait_for_render_job("j3", bad)
        jm.wait_for_job.assert_not_called()


class RenderToolsUseBoundedWaitsTest(unittest.TestCase):
    """Each render tool passes an explicit per-class bound to the wait."""

    def _patch_start(self, name: str, job_id: str = "job-x") -> mock.MagicMock:
        patcher = mock.patch.object(mcp_server, name)
        start = patcher.start()
        self.addCleanup(patcher.stop)
        start.return_value = job_id
        return start

    def test_generate_image_uses_image_bound(self) -> None:
        self._patch_start("start_image_job")
        jm = _patch_job_manager(self)
        jm.wait_for_job.return_value = {"ok": True}
        out = mcp_server.generate_image("a red bicycle")
        self.assertEqual(out, {"ok": True})
        jm.wait_for_job.assert_called_once_with("job-x", timeout=mcp_server.WAIT_TIMEOUT_IMAGE_SEC)
        self.assertEqual(mcp_server.WAIT_TIMEOUT_IMAGE_SEC, 900.0)

    def test_generate_video_uses_video_bound(self) -> None:
        self._patch_start("start_video_job")
        jm = _patch_job_manager(self)
        jm.wait_for_job.return_value = {"ok": True}
        mcp_server.generate_video("a drone shot")
        jm.wait_for_job.assert_called_once_with("job-x", timeout=mcp_server.WAIT_TIMEOUT_VIDEO_SEC)
        self.assertEqual(mcp_server.WAIT_TIMEOUT_VIDEO_SEC, 1800.0)

    def test_image_to_video_uses_video_bound(self) -> None:
        self._patch_start("start_video_job")
        resolver = mock.patch.object(mcp_server, "_resolve_media_path", side_effect=lambda p: p)
        resolver.start()
        self.addCleanup(resolver.stop)
        jm = _patch_job_manager(self)
        jm.wait_for_job.return_value = {"ok": True}
        mcp_server.image_to_video("/outputs/uploads/src.png", "make it move")
        jm.wait_for_job.assert_called_once_with("job-x", timeout=mcp_server.WAIT_TIMEOUT_VIDEO_SEC)

    def test_promote_to_hq_uses_promote_bound(self) -> None:
        self._patch_start("start_promote_hq_job")
        jm = _patch_job_manager(self)
        jm.wait_for_job.return_value = {"ok": True}
        mcp_server.promote_to_hq("hist-1")
        jm.wait_for_job.assert_called_once_with("job-x", timeout=mcp_server.WAIT_TIMEOUT_PROMOTE_SEC)
        self.assertEqual(mcp_server.WAIT_TIMEOUT_PROMOTE_SEC, 1200.0)

    def test_tool_timeout_surfaces_clear_error(self) -> None:
        self._patch_start("start_image_job")
        jm = _patch_job_manager(self)
        jm.wait_for_job.side_effect = TimeoutError("Job job-x timed out after 900s")
        jm.get_job.return_value = {"status": "queued"}
        with self.assertRaises(TimeoutError) as ctx:
            mcp_server.generate_image("prompt")
        msg = str(ctx.exception)
        self.assertIn("job-x", msg)
        self.assertIn("queued", msg)


class RunnerWaitContractTest(unittest.TestCase):
    """The runner-level bounded-wait contract the MCP layer relies on.

    Uses a fresh side-effect-free JobManager instance with an injected fake job
    (no subprocess, no global JOB_MANAGER mutation).
    """

    def _manager_with(self, status: str, **extra) -> JobManager:
        jm = JobManager()
        job = {"id": "fake", "status": status, "result": None, "error": None, "logs": []}
        job.update(extra)
        jm._jobs["fake"] = job
        return jm

    def test_running_job_times_out_bounded(self) -> None:
        jm = self._manager_with("running")
        with self.assertRaises(TimeoutError) as ctx:
            jm.wait_for_job("fake", timeout=0.05)
        self.assertIn("timed out", str(ctx.exception))

    def test_done_job_returns_result(self) -> None:
        jm = self._manager_with("done", result={"path": "/outputs/x.png"})
        self.assertEqual(jm.wait_for_job("fake", timeout=5.0), {"path": "/outputs/x.png"})

    def test_error_job_raises_job_error(self) -> None:
        jm = self._manager_with("error", error="mlxgen crashed")
        with self.assertRaises(RuntimeError) as ctx:
            jm.wait_for_job("fake", timeout=5.0)
        self.assertIn("mlxgen crashed", str(ctx.exception))

    def test_unknown_job_raises(self) -> None:
        jm = JobManager()
        with self.assertRaises(RuntimeError):
            jm.wait_for_job("nope", timeout=5.0)


if __name__ == "__main__":
    unittest.main()