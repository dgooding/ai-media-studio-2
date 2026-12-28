"""Offline regression tests for v1.5.0 Next-Gen 3DGS Viewer, .SPZ codec & 360° Room Builder."""
from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import backend
from studio_core.splat_post import (
    condition_room_splat,
    decode_spz,
    encode_spz,
    read_ply_gaussians,
    validate_splat_file,
    write_ply_gaussians,
)


def _make_sample_room_ply(path: Path, n_floor: int = 120, n_floaters: int = 10) -> Path:
    positions = []
    dc = []
    opacities = []
    scales = []
    rotations = []
    sh_rest = []

    # Slightly tilted floor grid (10 degrees) in OpenCV space (Y down)
    ang = math.radians(10.0)
    ca, sa = math.cos(ang), math.sin(ang)
    for i in range(n_floor):
        gx = ((i % 12) - 6) * 0.25
        gz = ((i // 12) - 5) * 0.25
        gy = 1.5
        # Rotate around X by 10 deg
        ry = gy * ca - gz * sa
        rz = gy * sa + gz * ca
        positions.append((gx, ry, rz))
        dc.append((0.4, 0.2, -0.1))
        opacities.append(2.5)
        scales.append((-3.5, -3.5, -3.5))
        rotations.append((1.0, 0.0, 0.0, 0.0))
        sh_rest.append(tuple(0.05 * ((k % 3) - 1) for k in range(9)))

    # Add invisible/needle floaters that should be pruned
    for j in range(n_floaters):
        positions.append((0.1 * j, -2.0, 0.1 * j))
        dc.append((0.0, 0.0, 0.0))
        opacities.append(-6.0)  # sigmoid < 0.003 => pruned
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


class TestV1503DGSRoom(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(backend.app, base_url="http://127.0.0.1:7860")

    def test_spz_roundtrip_and_compression(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ply_in = _make_sample_room_ply(Path(td) / "room.ply", n_floor=200, n_floaters=0)
            spz_out = Path(td) / "room.spz"
            ply_back = Path(td) / "room_back.ply"

            stats = encode_spz(ply_in, spz_out)
            self.assertEqual(stats["gaussian_count"], 200)
            self.assertEqual(stats["sh_degree"], 1)
            self.assertGreater(stats["compression_ratio"], 2.0)

            val_spz = validate_splat_file(spz_out)
            self.assertEqual(val_spz["format"], "spz")
            self.assertEqual(val_spz["gaussian_count"], 200)

            decode_spz(spz_out, ply_back)
            orig = read_ply_gaussians(ply_in)
            restored = read_ply_gaussians(ply_back)
            self.assertEqual(restored["count"], orig["count"])
            self.assertEqual(restored["sh_degree"], 1)
            for a, b in zip(orig["positions"][:10], restored["positions"][:10]):
                for ca, cb in zip(a, b):
                    self.assertAlmostEqual(ca, cb, places=2)

    def test_condition_room_splat_levels_and_prunes_floaters(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ply_in = _make_sample_room_ply(Path(td) / "tilted.ply", n_floor=120, n_floaters=15)
            ply_out = Path(td) / "clean.ply"
            meta = condition_room_splat(ply_in, ply_out, level_floor=True, prune_floaters=True)
            self.assertEqual(meta["removed_floaters"], 15)
            self.assertEqual(meta["point_count"], 120)
            self.assertTrue(meta["leveled"])
            self.assertTrue(ply_out.with_suffix(".meta.json").is_file())
            self.assertEqual(len(meta["spawn"]), 3)

    def test_worker_route_csp_and_import_splat_endpoints(self) -> None:
        r = self.client.get("/splat_sort_worker.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("postMessage", r.text)
        self.assertIn("worker-src 'self'", r.headers.get("content-security-policy", ""))

        # Reject non-splat extension
        bad = self.client.post("/api/world/import-splat", files={"file": ("bad.txt", b"hello", "text/plain")})
        self.assertEqual(bad.status_code, 400)

        # Accept valid .ply import, clean, and convert to .spz
        created_paths: list[Path] = []
        created_id = None
        try:
            with tempfile.TemporaryDirectory() as td:
                ply_in = _make_sample_room_ply(Path(td) / "demo.ply", n_floor=60, n_floaters=5)
                resp = self.client.post(
                    "/api/world/import-splat",
                    files={"file": ("demo.ply", ply_in.read_bytes(), "application/octet-stream")},
                )
                self.assertEqual(resp.status_code, 200, resp.text)
                item = resp.json()
                created_id = item["id"]
                out_path = Path(item["output_path"])
                created_paths.append(out_path)
                if item.get("source_image"):
                    created_paths.append(Path(item["source_image"]))
                self.assertEqual(item["gaussian_count"], 65)

                clean_r = self.client.post("/api/world/clean", json={"splat_path": item["output_url"]})
                self.assertEqual(clean_r.status_code, 200, clean_r.text)
                clean_data = clean_r.json()
                self.assertEqual(clean_data["removed_floaters"], 5)
                created_paths.append(out_path.with_suffix(".meta.json"))
                for key in ("output_url", "meta_url", "ply_url", "spz_url"):
                    url = clean_data.get(key) or ""
                    if url.startswith("/outputs/"):
                        created_paths.append(backend.OUTPUTS_DIR / url.removeprefix("/outputs/"))

                spz_r = self.client.post("/api/world/convert-spz", json={"splat_path": item["output_url"]})
                self.assertEqual(spz_r.status_code, 200, spz_r.text)
                spz_data = spz_r.json()
                self.assertTrue(spz_data["spz_url"].endswith(".spz"))
                if spz_data.get("spz_path"):
                    created_paths.append(Path(spz_data["spz_path"]))
                elif spz_data.get("spz_url", "").startswith("/outputs/"):
                    created_paths.append(backend.OUTPUTS_DIR / spz_data["spz_url"].removeprefix("/outputs/"))
        finally:
            # Clean up test artifacts from OUTPUTS_DIR & history
            if created_id:
                self.client.delete(f"/api/history/{created_id}")
            for p in created_paths:
                p.unlink(missing_ok=True)

    def test_room360_engine_install_respects_offline_gate(self) -> None:
        resp = self.client.post("/api/engines/install", json={"engine": "room360", "allow_online_once": False})
        self.assertEqual(resp.status_code, 403)


if __name__ == "__main__":
    unittest.main()
