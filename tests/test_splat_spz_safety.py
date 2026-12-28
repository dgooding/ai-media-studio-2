"""Offline safety tests for SPZ validation and bounded gzip decompression.

Covers gzip-bomb protection, unified v2-only validation, header field bounds,
exact payload length checks (truncation + trailing bytes), and valid round-trips.
"""
from __future__ import annotations

import gzip
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import studio_core.splat_post as splat_post
from studio_core.splat_post import (
    SPZ_FRAC_BITS,
    SPZ_MAGIC,
    decode_spz,
    read_ply_gaussians,
    validate_splat_file,
)

_HEADER_FMT = "<IIIBBBB"


def _pack_header(
    version: int = 2,
    num_points: int = 2,
    sh_deg: int = 0,
    frac_bits: int = SPZ_FRAC_BITS,
    magic: int = SPZ_MAGIC,
) -> bytes:
    return struct.pack(_HEADER_FMT, magic, version, num_points, sh_deg, frac_bits, 0, 0)


def _payload_for(num_points: int, sh_deg: int = 0) -> bytes:
    rest_n = {0: 0, 1: 9, 2: 24, 3: 45}.get(sh_deg, 0)
    return b"\x80" * (num_points * 19 + num_points * rest_n)


def _valid_spz_raw(num_points: int = 2, sh_deg: int = 0) -> bytes:
    return _pack_header(num_points=num_points, sh_deg=sh_deg) + _payload_for(num_points, sh_deg)


def _write_spz(path: Path, raw: bytes) -> Path:
    path.write_bytes(gzip.compress(raw))
    return path


class TestSplatSpzSafety(unittest.TestCase):
    def _assert_both_reject(self, bad: Path, label: str) -> None:
        with self.assertRaises(ValueError, msg=f"validate_splat_file accepted {label}"):
            validate_splat_file(bad)
        with self.assertRaises(ValueError, msg=f"decode_spz accepted {label}"):
            decode_spz(bad, bad.with_suffix(".out.ply"))

    def test_gzip_bomb_rejected_by_both(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # Valid SPZ payload of 2 points (54 bytes) compressed; limit set below it.
            spz = _write_spz(Path(td) / "bomb.spz", _valid_spz_raw(num_points=2, sh_deg=0))
            with mock.patch.object(splat_post, "MAX_SPZ_DECOMPRESSED_BYTES", 32):
                self._assert_both_reject(spz, "gzip bomb")

    def test_v3_and_v1_rejected_consistently_by_both(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            for version in (1, 3):
                raw = _pack_header(version=version, num_points=2, sh_deg=0) + _payload_for(2, 0)
                spz = _write_spz(Path(td) / f"v{version}.spz", raw)
                self._assert_both_reject(spz, f"SPZ v{version}")

    def test_invalid_header_fields_rejected_by_both(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cases = [
                ("bad sh_deg", _pack_header(sh_deg=4) + _payload_for(2, 0)),
                ("zero points", _pack_header(num_points=0, sh_deg=0)),
                ("frac_bits > 24", _pack_header(frac_bits=25) + _payload_for(2, 0)),
            ]
            for label, raw in cases:
                spz = _write_spz(Path(td) / (label.replace(" ", "_") + ".spz"), raw)
                self._assert_both_reject(spz, label)

    def test_truncated_and_trailing_bytes_rejected_by_both(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            valid = _valid_spz_raw(num_points=2, sh_deg=0)
            cases = [
                ("truncated payload", valid[:-1]),
                ("trailing extra bytes", valid + b"\x00"),
            ]
            for label, raw in cases:
                spz = _write_spz(Path(td) / (label.replace(" ", "_") + ".spz"), raw)
                self._assert_both_reject(spz, label)

    def test_valid_v2_roundtrips_through_validate_and_decode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            raw = _valid_spz_raw(num_points=3, sh_deg=0)
            spz = _write_spz(Path(td) / "valid.spz", raw)

            meta = validate_splat_file(spz)
            self.assertEqual(meta["format"], "spz")
            self.assertEqual(meta["version"], 2)
            self.assertEqual(meta["gaussian_count"], 3)
            self.assertEqual(meta["sh_degree"], 0)

            out_ply = Path(td) / "decoded.ply"
            decode_spz(spz, out_ply)
            restored = read_ply_gaussians(out_ply)
            self.assertEqual(restored["count"], 3)


if __name__ == "__main__":
    unittest.main()
