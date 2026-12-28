"""Cycle 014 (solo): _parse_ply_vertex_count must scan the full PLY header.

Regression: the old fixed 4096-byte window returned 0 for headers larger than
4 KB, so history could record gaussian_count 0 for valid splats. The new
implementation scans line-by-line until end_header (or the vertex element)
with a 1 MiB cap and keeps the fail-soft 0 contract.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from studio_core.runner import _parse_ply_vertex_count


class PlyVertexCountTests(unittest.TestCase):
    def _write(self, tmp: Path, data: bytes) -> Path:
        p = tmp / "sample.ply"
        p.write_bytes(data)
        return p

    def test_small_header_regression(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            data = b"ply\nformat binary_little_endian 1.0\nelement vertex 12345\nproperty float x\nend_header\n" + b"\x00" * 64
            self.assertEqual(_parse_ply_vertex_count(self._write(tmp, data)), 12345)

    def test_header_over_4kb_finds_vertex(self):
        # Old code: 4096-byte window truncated before 'element vertex' -> 0.
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            pad = b"".join(b"property float extra_%04d\n" % i for i in range(300))  # ~9 KB
            data = (
                b"ply\nformat binary_little_endian 1.0\n"
                + pad
                + b"element vertex 777\nproperty float x\nend_header\n"
            )
            self.assertGreater(len(pad), 4096)
            self.assertEqual(_parse_ply_vertex_count(self._write(tmp, data)), 777)

    def test_ascii_ply_with_crlf(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            data = b"ply\r\nformat ascii 1.0\r\nelement vertex 42\r\nend_header\r\n0 0 0\n"
            self.assertEqual(_parse_ply_vertex_count(self._write(tmp, data)), 42)

    def test_no_vertex_element_returns_zero(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            data = b"ply\nformat binary_little_endian 1.0\nelement face 9\nend_header\n"
            self.assertEqual(_parse_ply_vertex_count(self._write(tmp, data)), 0)

    def test_missing_file_returns_zero(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(_parse_ply_vertex_count(Path(td) / "nope.ply"), 0)

    def test_non_ply_garbage_returns_zero(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            data = b"not a ply file\n" + b"element vertex 5\n" * 10
            self.assertEqual(_parse_ply_vertex_count(self._write(tmp, data)), 0)

    def test_text_after_end_header_ignored(self):
        # A 'element vertex' line inside binary payload must not be mistaken.
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            data = b"ply\nformat binary_little_endian 1.0\nelement vertex 3\nend_header\nelement vertex 999\n"
            self.assertEqual(_parse_ply_vertex_count(self._write(tmp, data)), 3)

    def test_unterminated_header_is_bounded(self):
        # No end_header, no vertex: must return 0 quickly, not read the whole file.
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            data = b"ply\nformat binary_little_endian 1.0\n" + b"property float x\n" * 200000  # ~4.4 MB
            p = self._write(tmp, data)
            self.assertGreater(p.stat().st_size, 1 << 20)
            self.assertEqual(_parse_ply_vertex_count(p), 0)

    def test_vertex_after_huge_property_block(self):
        # vertex element itself sits past the old window but under the 1 MiB cap.
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            pad = b"".join(b"property float p_%05d\n" % i for i in range(30000))  # ~700 KB
            data = b"ply\nformat binary_little_endian 1.0\n" + pad + b"element vertex 55\nend_header\n"
            self.assertEqual(_parse_ply_vertex_count(self._write(tmp, data)), 55)


if __name__ == "__main__":
    unittest.main()