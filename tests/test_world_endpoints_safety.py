"""Offline regression tests for world endpoint concurrency, caps, containment, and non-destructive splat ops."""

from __future__ import annotations

import base64
import math
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import backend
from studio_core import runner
from studio_core import splat_post
from studio_core.splat_post import encode_spz, write_ply_gaussians


def _write_room_ply(path: Path, n_floor: int = 60, n_floaters: int = 6) -> Path:
    positions = []
    dc = []
    opacities = []
    scales = []
    rotations = []
    sh_rest = []

    ang = math.radians(10.0)
    ca, sa = math.cos(ang), math.sin(ang)
    for i in range(n_floor):
        gx = ((i % 12) - 6) * 0.25
        gz = ((i // 12) - 5) * 0.25
        gy = 1.5
        ry = gy * ca - gz * sa
        rz = gy * sa + gz * ca
        positions.append((gx, ry, rz))
        dc.append((0.4, 0.2, -0.1))
        opacities.append(2.5)
        scales.append((-3.5, -3.5, -3.5))
        rotations.append((1.0, 0.0, 0.0, 0.0))
        sh_rest.append(tuple(0.05 * ((k % 3) - 1) for k in range(9)))

    for j in range(n_floaters):
        positions.append((0.1 * j, -2.0, 0.1 * j))
        dc.append((0.0, 0.0, 0.0))
        opacities.append(-6.0)
        scales.append((2.0, -5.0, -5.0))
        rotations.append((1.0, 0.0, 0.0, 0.0))
        sh_rest.append(tuple(0.0 for _ in range(9)))

    return write_ply_gaussians(path, {
        "count": len(positions),
        "sh_degree": 1,
        "positions": positions,
        "dc": dc,
        "opacities": opacities,
        "scales": scales,
        "rotations": rotations,
        "sh_rest": sh_rest,
    })


class WorldEndpointsSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(backend.app, base_url="http://127.0.0.1")

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        self.outputs = self.root / "outputs"
        self.outputs.mkdir(parents=True)
        self.trash = self.outputs / ".trash"
        self.trash.mkdir(parents=True)
        self.thumbs = self.outputs / ".thumbs"
        self.thumbs.mkdir(parents=True)
        self.uploads = self.outputs / "uploads"
        self.uploads.mkdir(parents=True)
        self.models = self.root / "models"
        self.models.mkdir(parents=True)

        self._patches = [
            patch.object(backend, "OUTPUTS_DIR", self.outputs),
            patch.object(backend, "THUMBS_DIR", self.thumbs),
            patch.object(backend, "TRASH_DIR", self.trash),
            patch.object(backend, "MODELS_DIR", self.models),
            patch.object(backend, "UPLOADS_DIR", self.uploads),
            patch.object(backend, "_WORLD_OP_LOCK", threading.Lock()),
            patch.object(backend.JOB_MANAGER, "get_active_job", return_value=None),
            patch.object(runner, "OUTPUTS_DIR", self.outputs),
            patch.object(runner, "THUMBS_DIR", self.thumbs),
            patch.object(runner, "TRASH_DIR", self.trash),
            patch.object(runner, "MODELS_DIR", self.models),
            patch.object(runner, "UPLOADS_DIR", self.uploads),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self) -> None:
        for p in reversed(self._patches):
            p.stop()
        self._td.cleanup()

    def _frame(self, raw: bytes = b"\xff\xd8\xff\xd9") -> str:
        return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")

    def _outputs_snapshot(self) -> set[str]:
        return {p.relative_to(self.outputs).as_posix() for p in self.outputs.rglob("*")}

    def test_concurrency_returns_409_for_active_job_and_held_lock(self) -> None:
        frames = [self._frame() for _ in range(6)]
        requests = [
            ("/api/world/export-video", {"frames": frames}),
            ("/api/world/convert-spz", {"splat_path": "/outputs/missing.ply"}),
            ("/api/world/clean", {"splat_path": "/outputs/missing.spz"}),
        ]
        with patch.object(backend.JOB_MANAGER, "get_active_job", return_value={"id": "active-job"}):
            for path, payload in requests:
                resp = self.client.post(path, json=payload)
                self.assertEqual(resp.status_code, 409, f"{path}: {resp.text}")

        self.assertTrue(backend._WORLD_OP_LOCK.acquire(blocking=False))
        try:
            for path, payload in requests:
                resp = self.client.post(path, json=payload)
                self.assertEqual(resp.status_code, 409, f"{path}: {resp.text}")
        finally:
            backend._WORLD_OP_LOCK.release()

        self.assertFalse(backend._WORLD_OP_LOCK.locked())

    def test_world_op_lock_released_after_endpoint_exception(self) -> None:
        resp = self.client.post("/api/world/export-video", json={"frames": []})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(backend._WORLD_OP_LOCK.locked())

        outside = self.root / "outside.ply"
        outside.write_bytes(b"outside")
        resp2 = self.client.post("/api/world/convert-spz", json={"splat_path": str(outside)})
        self.assertEqual(resp2.status_code, 400)
        self.assertFalse(backend._WORLD_OP_LOCK.locked())

        resp3 = self.client.post("/api/world/clean", json={"splat_path": "/outputs/nope.spz"})
        self.assertEqual(resp3.status_code, 400)
        self.assertFalse(backend._WORLD_OP_LOCK.locked())

    def test_flythrough_frame_count_and_invalid_frames_return_400(self) -> None:
        good = self._frame()
        cases = [
            [good] * 5,
            [good] * 181,
            [good] * 5 + ["not-a-data-url"],
            [good] * 5 + ["data:text/plain;base64," + base64.b64encode(b"x").decode("ascii")],
            [good] * 5 + ["data:image/png;base64,***not-base64***"],
            [good] * 5 + ["data:image/png;base64,"],
        ]
        for frames in cases:
            resp = self.client.post("/api/world/export-video", json={"frames": frames})
            self.assertEqual(resp.status_code, 400, resp.text)
        self.assertFalse(backend._WORLD_OP_LOCK.locked())

    def test_flythrough_payload_caps_return_413_before_decode(self) -> None:
        good = self._frame()
        max_encoded = ((4 * 1024 * 1024 + 2) // 3) * 4
        oversized = "data:image/jpeg;base64," + ("A" * (max_encoded + 4))
        frames = [oversized] + [good] * 5
        with patch.object(runner.base64, "b64decode", side_effect=AssertionError("decode must not run")):
            resp = self.client.post("/api/world/export-video", json={"frames": frames})
        self.assertEqual(resp.status_code, 413, resp.text)

        with patch.object(runner, "MAX_FLYTHROUGH_FRAME_BYTES", 1024), patch.object(
            runner, "MAX_FLYTHROUGH_TOTAL_BYTES", 1500
        ):
            total_frames = [self._frame(b"x" * 600) for _ in range(6)]
            resp2 = self.client.post("/api/world/export-video", json={"frames": total_frames})
        self.assertEqual(resp2.status_code, 413, resp2.text)
        self.assertFalse(backend._WORLD_OP_LOCK.locked())

    def test_path_containment_rejects_models_outside_trash_and_symlinks(self) -> None:
        model_file = self.models / "model.ply"
        model_file.write_bytes(b"model-bytes")
        outside_file = self.root / "outside.ply"
        outside_file.write_bytes(b"outside-bytes")
        target_file = self.outputs / "target.ply"
        target_file.write_bytes(b"target-bytes")
        link_file = self.outputs / "link.ply"
        link_file.symlink_to(target_file)
        trash_file = self.trash / "trash.ply"
        trash_file.write_bytes(b"trash-bytes")

        bad_paths = [
            str(model_file),
            str(outside_file),
            "/outputs/link.ply",
            "/outputs/.trash/trash.ply",
        ]
        for endpoint in ("/api/world/convert-spz", "/api/world/clean"):
            for bad_path in bad_paths:
                before = self._outputs_snapshot()
                resp = self.client.post(endpoint, json={"splat_path": bad_path})
                self.assertEqual(resp.status_code, 400, f"{endpoint} {bad_path}: {resp.text}")
                self.assertEqual(self._outputs_snapshot(), before)
        self.assertEqual(model_file.read_bytes(), b"model-bytes")
        self.assertEqual(outside_file.read_bytes(), b"outside-bytes")
        self.assertEqual(target_file.read_bytes(), b"target-bytes")
        self.assertEqual(trash_file.read_bytes(), b"trash-bytes")
        self.assertTrue(link_file.is_symlink())
        self.assertFalse(backend._WORLD_OP_LOCK.locked())

    def test_clean_preserves_originals_and_writes_versioned_outputs(self) -> None:
        ply_src = self.outputs / "world_clean.ply"
        _write_room_ply(ply_src, n_floor=60, n_floaters=6)
        ply_original = ply_src.read_bytes()

        resp = self.client.post("/api/world/clean", json={"splat_path": "/outputs/world_clean.ply"})
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertGreaterEqual(body["removed_floaters"], 6)
        self.assertIn("_clean_", body["output_url"])
        self.assertTrue(body["output_url"].endswith(".ply"))
        self.assertNotEqual(body["output_url"], "/outputs/world_clean.ply")
        out_ply = self.outputs / Path(body["output_url"]).name
        out_meta = self.outputs / Path(body["meta_url"]).name
        self.assertTrue(out_ply.is_file())
        self.assertTrue(out_meta.is_file())
        self.assertEqual(ply_src.read_bytes(), ply_original)
        self.assertEqual(list(self.outputs.glob(".tmp_*")), [])

        spz_src = self.outputs / "world_clean_spz.spz"
        encode_spz(ply_src, spz_src)
        spz_original = spz_src.read_bytes()
        companion = self.outputs / "world_clean_spz.ply"
        companion.write_bytes(b"COMPANION-PLY-SENTINEL")

        resp2 = self.client.post("/api/world/clean", json={"splat_path": "/outputs/world_clean_spz.spz"})
        self.assertEqual(resp2.status_code, 200, resp2.text)
        body2 = resp2.json()
        self.assertIn("_clean_", body2["output_url"])
        self.assertTrue(body2["output_url"].endswith(".spz"))
        self.assertNotEqual(body2["output_url"], "/outputs/world_clean_spz.spz")
        out_spz = self.outputs / Path(body2["output_url"]).name
        out_ply2 = self.outputs / Path(body2["ply_url"]).name
        out_meta2 = self.outputs / Path(body2["meta_url"]).name
        self.assertTrue(out_spz.is_file())
        self.assertTrue(out_ply2.is_file())
        self.assertTrue(out_meta2.is_file())
        self.assertEqual(spz_src.read_bytes(), spz_original)
        self.assertEqual(companion.read_bytes(), b"COMPANION-PLY-SENTINEL")
        self.assertEqual(list(self.outputs.glob(".tmp_*")), [])

    def test_convert_colliding_spz_preserves_existing_and_versions_target(self) -> None:
        ply_src = self.outputs / "world_conv.ply"
        _write_room_ply(ply_src, n_floor=60, n_floaters=0)
        ply_original = ply_src.read_bytes()
        existing_spz = self.outputs / "world_conv.spz"
        existing_spz.write_bytes(b"EXISTING-SPZ-SENTINEL")

        resp = self.client.post("/api/world/convert-spz", json={"splat_path": "/outputs/world_conv.ply"})
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertNotEqual(body["spz_url"], "/outputs/world_conv.spz")
        self.assertTrue(body["spz_url"].endswith(".spz"))
        self.assertIn("compression_ratio", body)
        new_spz = self.outputs / Path(body["spz_url"]).name
        self.assertTrue(new_spz.is_file())
        self.assertNotEqual(new_spz.read_bytes(), b"EXISTING-SPZ-SENTINEL")
        self.assertEqual(existing_spz.read_bytes(), b"EXISTING-SPZ-SENTINEL")
        self.assertEqual(ply_src.read_bytes(), ply_original)
        self.assertEqual(list(self.outputs.glob(".tmp_*")), [])

    def test_temp_files_cleaned_when_clean_and_convert_fail(self) -> None:
        ply_src = self.outputs / "world_fail.ply"
        _write_room_ply(ply_src, n_floor=60, n_floaters=4)
        ply_original = ply_src.read_bytes()
        companion = self.outputs / "world_fail.spz"
        companion.write_bytes(b"EXISTING-SPZ-SENTINEL")

        def _failing_encode(_ply: Path, spz_path: Path) -> dict:
            Path(spz_path).write_bytes(b"partial-temp-spz")
            raise RuntimeError("simulated encode failure")

        with patch.object(splat_post, "encode_spz", side_effect=_failing_encode):
            convert_resp = self.client.post(
                "/api/world/convert-spz", json={"splat_path": "/outputs/world_fail.ply"}
            )
            clean_resp = self.client.post(
                "/api/world/clean", json={"splat_path": "/outputs/world_fail.ply"}
            )

        self.assertEqual(convert_resp.status_code, 500)
        self.assertEqual(clean_resp.status_code, 500)
        self.assertEqual(ply_src.read_bytes(), ply_original)
        self.assertEqual(companion.read_bytes(), b"EXISTING-SPZ-SENTINEL")
        self.assertEqual(list(self.outputs.glob(".tmp_*")), [])
        self.assertEqual(list(self.outputs.glob("*_clean_*")), [])
        self.assertEqual(list(self.outputs.glob("world_fail_*.spz")), [])
        self.assertFalse(backend._WORLD_OP_LOCK.locked())


if __name__ == "__main__":
    unittest.main()
