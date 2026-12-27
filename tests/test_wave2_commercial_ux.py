"""Offline regression tests for Wave 2: Finder reveal, favorites, ZIP, commercial-only, presets, HF token."""

from __future__ import annotations

import io
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import backend
from studio_core import config, runner


class TestWave2CommercialUX(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(backend.app, base_url="http://127.0.0.1")

    def test_reveal_rejects_outside_outputs_and_allows_inside(self) -> None:
        bad = self.client.post("/api/outputs/reveal", json={"path": "/etc/passwd"})
        self.assertIn(bad.status_code, (400, 403, 404))

        sample = backend.OUTPUTS_DIR / "_test_wave2_reveal.txt"
        sample.write_text("ok", encoding="utf-8")
        try:
            with patch.object(backend.subprocess, "Popen") as mock_popen:
                ok = self.client.post("/api/outputs/reveal", json={"path": str(sample)})
            self.assertEqual(ok.status_code, 200, ok.text)
            mock_popen.assert_called_once()
            args = mock_popen.call_args[0][0]
            self.assertEqual(args[:2], ["open", "-R"])
        finally:
            sample.unlink(missing_ok=True)

    def test_commercial_only_blocks_non_commercial_model(self) -> None:
        fake_entry = {"id": "apple/Sharp", "repo_id": "apple/Sharp", "commercial_ok": False, "license": "Apple Research"}
        with patch.object(runner, "load_config", return_value={"commercial_only": True}), \
             patch.object(runner, "get_model_entry", return_value=fake_entry):
            with self.assertRaises(ValueError) as ctx:
                runner.enforce_commercial_only("apple/Sharp")
            self.assertIn("Commercial-Only", str(ctx.exception))

        # Allowed when commercial_ok is True
        ok_entry = {"id": "AbstractFramework/z-image-turbo-8bit", "commercial_ok": True, "license": "Apache-2.0"}
        with patch.object(runner, "load_config", return_value={"commercial_only": True}), \
             patch.object(runner, "get_model_entry", return_value=ok_entry):
            runner.enforce_commercial_only("AbstractFramework/z-image-turbo-8bit")

    def test_history_favorite_license_sidecar_and_zip_export(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out_dir = td_path / "outputs"
            out_dir.mkdir()
            hist_path = out_dir / "history.json"
            img_file = out_dir / "img_test_w2.png"
            img_file.write_bytes(b"\x89PNG\r\n\x1a\nfake")

            item = {
                "id": "w2item1",
                "media_type": "image",
                "model": "AbstractFramework/z-image-turbo-8bit",
                "prompt": "test mountain",
                "output_path": str(img_file),
                "output_url": "/outputs/img_test_w2.png",
                "seed": 42,
                "width": 512,
                "height": 512,
            }
            fake_entry = {"id": item["model"], "repo_id": item["model"], "license": "Apache-2.0", "commercial_ok": True}
            with patch.object(runner, "OUTPUTS_DIR", out_dir), \
                 patch.object(runner, "HISTORY_PATH", hist_path), \
                 patch.object(runner, "THUMBS_DIR", out_dir / ".thumbs"), \
                 patch.object(runner, "get_model_entry", return_value=fake_entry):
                runner.save_history_item(item)
                sidecar = out_dir / "img_test_w2.png.license.json"
                self.assertTrue(sidecar.is_file())
                sc_data = json.loads(sidecar.read_text(encoding="utf-8"))
                self.assertTrue(sc_data["commercial_ok"])
                self.assertEqual(sc_data["license"], "Apache-2.0")

                fav = runner.toggle_history_favorite("w2item1")
                self.assertTrue(fav["favorite"])

                zip_bytes, fname = runner.build_history_export_zip(["w2item1"], include_license_sidecar=True)
                self.assertTrue(fname.endswith(".zip"))
                with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                    names = set(zf.namelist())
                    self.assertIn("img_test_w2.png", names)
                    self.assertIn("img_test_w2.png.license.json", names)

                runner.delete_history_item("w2item1")
                self.assertFalse(sidecar.exists())

    def test_custom_presets_crud(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            presets_path = Path(td) / "custom_presets.json"
            with patch.object(config, "CUSTOM_PRESETS_PATH", presets_path):
                created = self.client.post(
                    "/api/presets/custom",
                    json={"name": "Moody Film", "style_prompt": "35mm Kodak Portra, soft grain"},
                )
                self.assertEqual(created.status_code, 200, created.text)
                pid = created.json()["item"]["id"]

                listed = self.client.get("/api/presets/custom")
                self.assertEqual(listed.status_code, 200)
                self.assertEqual(len(listed.json()["presets"]), 1)

                deleted = self.client.delete(f"/api/presets/custom/{pid}")
                self.assertEqual(deleted.status_code, 200)
                self.assertEqual(len(deleted.json()["presets"]), 0)

    def test_hf_token_validation_and_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tok_file = Path(td) / "token"
            with patch.object(config, "HF_TOKEN_FILE", tok_file), \
                 patch.dict("os.environ", {"HF_TOKEN": "", "HUGGING_FACE_HUB_TOKEN": ""}, clear=False):
                bad = self.client.post("/api/hf-token", json={"token": "not_valid"})
                self.assertEqual(bad.status_code, 400)

                ok = self.client.post("/api/hf-token", json={"token": "hf_TESTTOKEN12345"})
                self.assertEqual(ok.status_code, 200, ok.text)
                self.assertTrue(ok.json()["hf_token_present"])
                mode = stat.S_IMODE(tok_file.stat().st_mode)
                self.assertEqual(mode, 0o600)

                rm = self.client.delete("/api/hf-token")
                self.assertEqual(rm.status_code, 200)
                self.assertFalse(tok_file.exists())


if __name__ == "__main__":
    unittest.main()
