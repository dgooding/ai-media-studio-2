"""Offline regression tests for JobManager concurrency and kill semantics."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

from studio_core import runner


class TestJobManager(unittest.TestCase):
    def test_emit_preserves_killed_and_get_job_copies_logs(self) -> None:
        jm = runner.JobManager()
        evt_started = threading.Event()
        evt_release = threading.Event()
        job1_drained = threading.Event()
        job2_done = threading.Event()
        job2_started_during_drain: list[bool] = []

        def job1(jid: str) -> None:
            evt_started.set()
            jm._emit(jid, "log", {"line": "running"})
            evt_release.wait(timeout=5)
            time.sleep(0.12)
            job1_drained.set()

        def job2(jid: str) -> None:
            job2_started_during_drain.append(not job1_drained.is_set())
            jm._emit(jid, "done", {"result": {"ok": True}})
            job2_done.set()

        j1 = jm.start_job("test", "first", job1)
        self.assertTrue(evt_started.wait(timeout=2))
        j2 = jm.start_job("test", "second", job2)
        self.assertEqual(jm.get_job(j2)["status"], "queued")

        snap = jm.get_job(j1)
        assert snap is not None
        snap["logs"].append("mutated-copy")
        self.assertNotIn("mutated-copy", jm.get_job(j1)["logs"])

        kill_res = jm.kill_active_job(clear_queue=False)
        self.assertTrue(kill_res["killed"])
        self.assertEqual(kill_res["job_id"], j1)
        self.assertEqual(jm.get_job(j1)["status"], "killed")

        jm._emit(j1, "done", {"result": {"late": True}})
        jm._emit(j1, "error", {"error": "late error"})
        self.assertEqual(jm.get_job(j1)["status"], "killed")

        # Queued job must not launch while dying worker is still draining
        time.sleep(0.08)
        self.assertEqual(jm.get_job(j2)["status"], "queued")

        evt_release.set()
        self.assertTrue(job2_done.wait(timeout=5))
        self.assertEqual(job2_started_during_drain, [False])
        self.assertEqual(jm.get_job(j2)["status"], "done")

    def test_run_subprocess_kill_popen_race_leaves_no_orphan(self) -> None:
        jm = runner.JobManager()
        real_popen = subprocess.Popen
        spawned_pids: list[int] = []
        errors: list[str] = []
        done = threading.Event()

        def racing_popen(*args, **kwargs):
            proc = real_popen(*args, **kwargs)
            spawned_pids.append(proc.pid)
            jm.kill_active_job()
            return proc

        def sub_job(jid: str) -> None:
            try:
                with patch.object(runner.subprocess, "Popen", side_effect=racing_popen):
                    jm._run_subprocess(jid, [sys.executable, "-c", "import time; time.sleep(30)"])
            except Exception as exc:
                errors.append(str(exc))
                raise
            finally:
                done.set()

        job_id = jm.start_job("test", "subproc-race", sub_job)
        self.assertTrue(done.wait(timeout=5))
        time.sleep(0.2)
        self.assertEqual(len(spawned_pids), 1)
        self.assertEqual(jm.get_job(job_id)["status"], "killed")
        self.assertTrue(errors and "killed" in errors[0].lower())

        with self.assertRaises(ProcessLookupError):
            os.kill(spawned_pids[0], 0)


if __name__ == "__main__":
    unittest.main()
