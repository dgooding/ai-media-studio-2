"""Offline regression tests for commercial hardening of the 3DGS splat codec.

Covers strict import validation: truncated PLY bodies, truncated SPZ payloads,
and garbage files must raise ValueError (never silently short-read, never leak
IndexError). Valid round-trips must keep working exactly as before.
"""
from __future__ import annotations

import gzip
import tempfile
import unittest
from pathlib import Path

from studio_core.splat_post import (
    decode_spz,
    encode_spz,
    read_ply_gaussians,
    validate_splat_file,
    write_ply_gaussians,
)


def _make_valid_ply(path: Path, n: int = 12) -> Path:
    positions = [(0.1 * i, 1.5, 0.2 * i) for i in range(n)]
    return write_ply_gaussians(path, {
        "count": n,
        "sh_degree": 0,
        "positions": positions,
        "dc": [(0.4, 0.2, -0.1)] * n,
        "opacities": [2.5] * n,
        "scales": [(-3.5, -3.5, -3.5)] * n,
        "rotations": [(1.0, 0.0, 0.0, 0.0)] * n,
        "sh_rest": [],
    })


class TestCommercialHardeningSplat(unittest.TestCase):
    def test_valid_ply_roundtrip_still_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ply = _make_valid_ply(Path(td) / "room.ply", n=12)
            meta = validate_splat_file(ply)
            self.assertEqual(meta["format"], "ply")
            self.assertEqual(meta["gaussian_count"], 12)

            data = read_ply_gaussians(ply)
            self.assertEqual(data["count"], 12)

            spz = Path(td) / "room.spz"
            stats = encode_spz(ply, spz)
            self.assertEqual(stats["gaussian_count"], 12)
            val_spz = validate_splat_file(spz)
            self.assertEqual(val_spz["format"], "spz")
            self.assertEqual(val_spz["gaussian_count"], 12)

            ply_back = Path(td) / "room_back.ply"
            decode_spz(spz, ply_back)
            restored = read_ply_gaussians(ply_back)
            self.assertEqual(restored["count"], 12)

    def test_truncated_ply_body_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ply = _make_valid_ply(Path(td) / "room.ply", n=12)
            raw = ply.read_bytes()
            end_idx = raw.find(b"end_header")
            self.assertGreater(end_idx, 0)
            # Keep the full header but drop most of the vertex body
            truncated = raw[: end_idx + len(b"end_header") + 1 + 10]
            bad = Path(td) / "truncated.ply"
            bad.write_bytes(truncated)

            with self.assertRaises(ValueError):
                validate_splat_file(bad)
            with self.assertRaises(ValueError):
                read_ply_gaussians(bad)

    def test_truncated_spz_payload_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ply = _make_valid_ply(Path(td) / "room.ply", n=12)
            spz = Path(td) / "room.spz"
            encode_spz(ply, spz)

            raw = gzip.decompress(spz.read_bytes())
            # Cut the payload right after the header + a few Gaussian records
            cut = raw[: 16 + 20]
            bad = Path(td) / "truncated.spz"
            bad.write_bytes(gzip.compress(cut))

            with self.assertRaises(ValueError):
                validate_splat_file(bad)
            with self.assertRaises(ValueError):
                decode_spz(bad, Path(td) / "out.ply")

    def test_garbage_file_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            junk = Path(td) / "garbage.ply"
            junk.write_bytes(b"this is definitely not a gaussian splat file!!" * 4)
            with self.assertRaises(ValueError):
                validate_splat_file(junk)

            junk_spz = Path(td) / "garbage.spz"
            junk_spz.write_bytes(b"\x1f\x8b" + b"not really gzip data" * 4)
            with self.assertRaises(ValueError):
                validate_splat_file(junk_spz)


class GenerationDiskPreflightTests(unittest.TestCase):
    def test_image_job_disk_preflight_fails_fast(self):
        from unittest import mock

        import sys

        from studio_core import runner

        with mock.patch.object(runner, "enforce_commercial_only", lambda *a, **k: None), \
             mock.patch.object(runner, "MLXGEN_BIN", Path(sys.executable)), \
             mock.patch.object(runner, "get_disk_space_info", return_value={"free_gb": 0.0}):
            with self.assertRaises(runner.InsufficientDiskSpaceError) as ctx:
                runner.start_image_job(prompt="x")
        self.assertAlmostEqual(ctx.exception.required_gb, 1.5, places=1)


if __name__ == "__main__":
    unittest.main()