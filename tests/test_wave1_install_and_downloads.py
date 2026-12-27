"""Offline regression tests for Wave 1: setup, port fallback, disk gate, and progress."""

from __future__ import annotations

import os
import socket
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import backend
from studio_core import catalog, config, runner


REPO_ROOT = Path(__file__).resolve().parent.parent


class TestWave1InstallAndDownloads(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(backend.app, base_url="http://127.0.0.1")

    def test_shell_scripts_syntax_and_pins(self) -> None:
        for rel in ("setup.sh", "macos_app/update_app.sh"):
            script = REPO_ROOT / rel
            res = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"bash -n {rel} failed: {res.stderr}")

        setup_text = (REPO_ROOT / "setup.sh").read_text(encoding="utf-8")
        self.assertIn("09df30a36c42d67145067b93da53b24e5faf270c", setup_text)
        self.assertIn("aed6527499ef91cba3b54c18d49a870f25947190", setup_text)
        self.assertIn(".setup.lock", setup_text)
        self.assertIn(".setup-state", setup_text)

    def test_setup_rejects_unknown_component(self) -> None:
        res = subprocess.run(
            ["/bin/bash", str(REPO_ROOT / "setup.sh"), "--only", "invalid_engine"],
            capture_output=True,
            text=True,
            cwd=str(REPO_ROOT),
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("Unknown component", res.stderr)

    def test_find_available_port_skips_bound_port(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as holder:
            holder.bind(("127.0.0.1", 0))
            holder.listen(1)
            busy_port = holder.getsockname()[1]
            chosen = config.find_available_port("127.0.0.1", preferred=busy_port, max_tries=10)
            self.assertNotEqual(chosen, busy_port)
            self.assertGreaterEqual(chosen, 1024)

    def test_get_active_port_env_override(self) -> None:
        with patch.dict(os.environ, {"AI_MEDIA_STUDIO_PORT": "7999"}, clear=False):
            self.assertEqual(config.get_active_port({"port": 7860}), 7999)

    def test_catalog_entries_include_positive_est_disk_gb(self) -> None:
        models = catalog.scan_hf_cache(omlx_online=False)
        self.assertGreater(len(models), 0)
        for m in models:
            self.assertIn("est_disk_gb", m)
            self.assertGreater(float(m["est_disk_gb"]), 0.0, m.get("id"))

    def test_disk_gate_returns_507_for_download_and_engine_install(self) -> None:
        low_disk = {
            "path": "/tmp",
            "free_bytes": 500_000_000,
            "total_bytes": 100_000_000_000,
            "free_gb": 0.5,
            "total_gb": 93.1,
            "used_percent": 99.5,
        }
        fake_runtimes = {
            "core": {"installed": True, "label": "Studio Core", "est_disk_gb": 0.6},
            "mlxgen": {"installed": False, "label": "Image & Upscale (mlx-gen)", "est_disk_gb": 1.2},
            "ltx": {"installed": False, "label": "Video + Audio (ltx-2-mlx)", "est_disk_gb": 1.5},
            "sharp": {"installed": False, "label": "3D Photos (ml-sharp)", "est_disk_gb": 1.8},
            "all_ready": False,
        }
        with patch.object(runner, "get_disk_space_info", return_value=low_disk), \
             patch.object(runner, "get_runtimes_status", return_value=fake_runtimes), \
             patch.object(backend, "load_config", return_value={"offline_lock": True}):
            dl_resp = self.client.post(
                "/api/download",
                json={"repo_id": "apple/Sharp", "allow_online_once": True},
            )
            self.assertEqual(dl_resp.status_code, 507, dl_resp.text)
            self.assertIn("free", dl_resp.json()["detail"].lower())

            eng_resp = self.client.post(
                "/api/engines/install",
                json={"engine": "mlxgen", "allow_online_once": True},
            )
            self.assertEqual(eng_resp.status_code, 507, eng_resp.text)
            self.assertIn("free", eng_resp.json()["detail"].lower())

    def test_engine_install_gates_and_validation(self) -> None:
        with patch.object(backend, "load_config", return_value={"offline_lock": True}):
            blocked = self.client.post("/api/engines/install", json={"engine": "mlxgen"})
        self.assertEqual(blocked.status_code, 403)

        bad = self.client.post(
            "/api/engines/install",
            json={"engine": "evil", "allow_online_once": True},
        )
        self.assertEqual(bad.status_code, 400)

    def test_status_and_active_summary_fields(self) -> None:
        st = self.client.get("/api/status")
        self.assertEqual(st.status_code, 200)
        data = st.json()
        for key in ("runtimes", "disk", "active_port"):
            self.assertIn(key, data)
        self.assertIn("all_ready", data["runtimes"])
        self.assertIn("free_gb", data["disk"])

        summary = self.client.get("/api/jobs/active-summary")
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(summary.json(), {"busy": False, "active_job": None, "queue_count": 0})

    def test_progress_tracker_parses_hf_bytes_and_setup_steps(self) -> None:
        dl_tracker = runner._ProgressTracker(kind="download", started_at=100.0)
        ev = dl_tracker.parse_line(
            "model.safetensors:  42%|████| 2.10G/5.00G [00:45<01:02, 47.2MB/s]",
            now=145.0,
        )
        self.assertIsNotNone(ev)
        assert ev is not None
        self.assertEqual(ev["progress"], 42)
        self.assertEqual(ev["speed"], "47.2MB/s")
        self.assertEqual(ev["transferred"], "2.10G / 5.00G")
        self.assertEqual(ev["eta_sec"], 62.0)

        setup_tracker = runner._ProgressTracker(kind="setup", started_at=100.0)
        sev = setup_tracker.parse_line("[1/1] Creating studio venv (.venv, Python 3.12)...", now=101.0)
        self.assertIsNotNone(sev)
        assert sev is not None
        self.assertGreater(sev["progress"], 0)
        self.assertIn("Creating studio venv", sev["phase"])


if __name__ == "__main__":
    unittest.main()
