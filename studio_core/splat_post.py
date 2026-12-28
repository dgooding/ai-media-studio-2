"""Pure-Python 3D Gaussian Splat (.ply / .spz) codec & room conditioning utilities.

Zero external dependencies beyond Python stdlib so it works inside the slim core
.venv on every Apple Silicon Mac.
"""
from __future__ import annotations

import gzip
import json
import math
import random
import struct
from pathlib import Path
from typing import Any

SH_C0 = 0.28209479177387814
SPZ_MAGIC = 0x5053474E  # "NGSP" little-endian
SPZ_VERSION = 2
SPZ_FRAC_BITS = 12
SPZ_COLOR_SCALE = 0.15
MAX_SPZ_DECOMPRESSED_BYTES = 256 * 1024 * 1024

_PLY_TYPE_FMT = {
    "char": ("b", 1),
    "int8": ("b", 1),
    "uchar": ("B", 1),
    "uint8": ("B", 1),
    "short": ("h", 2),
    "int16": ("h", 2),
    "ushort": ("H", 2),
    "uint16": ("H", 2),
    "int": ("i", 4),
    "int32": ("i", 4),
    "uint": ("I", 4),
    "uint32": ("I", 4),
    "float": ("f", 4),
    "float32": ("f", 4),
    "double": ("d", 8),
    "float64": ("d", 8),
}


def _sigmoid(x: float) -> float:
    if x >= 0.0:
        e = math.exp(-min(x, 60.0))
        return 1.0 / (1.0 + e)
    e = math.exp(max(x, -60.0))
    return e / (1.0 + e)


def _logit(p: float) -> float:
    p = max(1e-5, min(1.0 - 1e-5, p))
    return math.log(p / (1.0 - p))


def _clamp_u8(v: float) -> int:
    if v <= 0.0:
        return 0
    if v >= 255.0:
        return 255
    return int(round(v))


def _sh_degree_for_rest_count(rest_count: int) -> int:
    if rest_count >= 45:
        return 3
    if rest_count >= 24:
        return 2
    if rest_count >= 9:
        return 1
    return 0


def _sh_rest_count_for_degree(deg: int) -> int:
    return {0: 0, 1: 9, 2: 24, 3: 45}.get(deg, 0)


def _read_gzip_bounded(path: Path, max_bytes: int | None = None) -> bytes:
    """Read a gzip file incrementally, refusing to exceed the decompressed size limit."""
    limit = MAX_SPZ_DECOMPRESSED_BYTES if max_bytes is None else max_bytes
    chunks: list[bytes] = []
    total = 0
    with gzip.open(Path(path), "rb") as gz:
        while True:
            chunk = gz.read(min(1024 * 1024, limit - total + 1))
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise ValueError(f"SPZ decompressed size exceeds limit of {limit} bytes.")
            chunks.append(chunk)
    return b"".join(chunks)


def _validate_spz_payload(raw: bytes) -> tuple[int, int, int, int]:
    """Validate SPZ v2 header + exact payload length. Returns (num_points, sh_deg, frac_bits, rest_n)."""
    if len(raw) < 16:
        raise ValueError("Truncated SPZ header.")
    magic, version, num_points, sh_deg, frac_bits, _flags, _res = struct.unpack("<IIIBBBB", raw[:16])
    if magic != SPZ_MAGIC:
        raise ValueError("Invalid SPZ magic header.")
    if version != 2:
        raise ValueError(f"Unsupported SPZ version: {version} (only v2 supported).")
    if num_points <= 0:
        raise ValueError("SPZ contains zero Gaussians.")
    if sh_deg not in (0, 1, 2, 3):
        raise ValueError(f"Invalid SPZ SH degree: {sh_deg}")
    if frac_bits > 24:
        raise ValueError(f"Invalid SPZ fractional bits: {frac_bits}")
    rest_n = _sh_rest_count_for_degree(sh_deg)
    expected = 16 + num_points * 19 + num_points * rest_n
    if len(raw) != expected:
        raise ValueError(
            f"SPZ payload is truncated or corrupt: expected {expected} bytes, got {len(raw)}."
        )
    return int(num_points), int(sh_deg), int(frac_bits), rest_n


def _parse_ply_header(raw_head: bytes) -> tuple[str, int, list[tuple[str, str]], int, int]:
    """Parse PLY header. Returns (fmt, vertex_count, [(type, name), ...], stride, data_start)."""
    end_idx = raw_head.find(b"end_header")
    if end_idx < 0:
        raise ValueError("Invalid PLY file: missing end_header.")
    data_start = end_idx + len(b"end_header")
    if raw_head[data_start : data_start + 2] == b"\r\n":
        data_start += 2
    elif raw_head[data_start : data_start + 1] in (b"\n", b"\r"):
        data_start += 1
    header_txt = raw_head[:end_idx].decode("ascii", errors="ignore")
    fmt = ""
    count = 0
    in_vertex = False
    props: list[tuple[str, str]] = []
    stride = 0
    for line in header_txt.splitlines():
        parts = line.strip().split()
        if not parts or parts[0] == "comment":
            continue
        if parts[0] == "format" and len(parts) >= 2:
            fmt = parts[1]
        elif parts[0] == "element" and len(parts) >= 3:
            in_vertex = parts[1] == "vertex"
            if in_vertex:
                try:
                    count = int(parts[2])
                except ValueError as exc:
                    raise ValueError(f"Invalid PLY vertex count: {parts[2]}") from exc
        elif parts[0] == "property" and in_vertex and len(parts) >= 3 and parts[1] != "list":
            ptype, pname = parts[1], parts[2]
            if ptype not in _PLY_TYPE_FMT:
                raise ValueError(f"Unsupported PLY property type '{ptype}'")
            props.append((ptype, pname))
            stride += _PLY_TYPE_FMT[ptype][1]
    return fmt, count, props, stride, data_start


def validate_splat_file(path: Path) -> dict[str, Any]:
    """Quickly validate a .ply (binary LE/BE or ASCII) or .spz Gaussian Splat file and return metadata."""
    p = Path(path)
    if not p.is_file():
        raise ValueError("Splat file does not exist.")
    size = p.stat().st_size
    if size < 16:
        raise ValueError("Splat file is too small or empty.")

    with p.open("rb") as fh:
        head = fh.read(2)

    if head == b"\x1f\x8b":
        # Gzipped SPZ
        try:
            raw_spz = _read_gzip_bounded(p)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Invalid gzip/SPZ file: {exc}") from exc
        try:
            num_points, sh_deg, _frac_bits, _rest_n = _validate_spz_payload(raw_spz)
        except ValueError as exc:
            raise ValueError(f"Invalid gzip/SPZ file: {exc}") from exc
        return {
            "format": "spz",
            "version": 2,
            "gaussian_count": num_points,
            "sh_degree": sh_deg,
            "file_size_bytes": size,
        }

    # PLY (binary_little_endian, binary_big_endian, or ascii)
    with p.open("rb") as fh:
        raw_head = fh.read(65536)
    fmt, count, prop_pairs, stride, data_start = _parse_ply_header(raw_head)
    props = [name for _, name in prop_pairs]
    if fmt not in ("binary_little_endian", "binary_big_endian", "ascii"):
        raise ValueError(f"Unsupported PLY format '{fmt}' (expected binary_little_endian, binary_big_endian, or ascii).")
    if count <= 0 or not {"x", "y", "z"}.issubset(set(props)):
        raise ValueError("PLY missing required x, y, z vertex properties.")

    if fmt in ("binary_little_endian", "binary_big_endian"):
        needed = data_start + count * stride
        if size < needed:
            raise ValueError(
                f"PLY file is truncated: header declares {count} vertices "
                f"({stride} bytes each) but file has {size} bytes (need >= {needed})."
            )
    else:
        # Strict ASCII row check: ensure count valid numeric vertex rows exist
        ix, iy, iz = props.index("x"), props.index("y"), props.index("z")
        min_cols = max(ix, iy, iz) + 1
        valid_rows = 0
        with p.open("rb") as fh:
            fh.seek(data_start)
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) < min_cols:
                    raise ValueError(f"ASCII PLY row {valid_rows} has too few columns ({len(parts)} < {min_cols}).")
                try:
                    float(parts[ix]); float(parts[iy]); float(parts[iz])
                except ValueError as exc:
                    raise ValueError(f"ASCII PLY row {valid_rows} contains non-numeric coordinates.") from exc
                valid_rows += 1
                if valid_rows >= count:
                    break
        if valid_rows < count:
            raise ValueError(
                f"ASCII PLY file is truncated: header declares {count} vertices but found only {valid_rows}."
            )

    rest_n = sum(1 for k in props if k.startswith("f_rest_"))
    return {
        "format": "ply",
        "ply_encoding": fmt,
        "gaussian_count": count,
        "sh_degree": _sh_degree_for_rest_count(rest_n),
        "file_size_bytes": size,
    }


def _adaptive_log_scale(positions: list[tuple[float, float, float]]) -> float:
    """Estimate a visually clean isotropic Gaussian log-scale for raw point clouds."""
    n = len(positions)
    if n < 2:
        return -4.2
    step = max(1, n // 2000)
    sample = positions[::step]
    xs = sorted(p[0] for p in sample)
    ys = sorted(p[1] for p in sample)
    zs = sorted(p[2] for p in sample)
    lo = int(len(sample) * 0.05)
    hi = min(len(sample) - 1, int(len(sample) * 0.95))
    span = max(
        1e-3,
        xs[hi] - xs[lo],
        ys[hi] - ys[lo],
        zs[hi] - zs[lo],
    )
    est_spacing = max(1e-3, span / max(10.0, (n ** 0.5) * 0.85))
    return max(-7.5, min(-1.5, math.log(est_spacing)))


def read_ply_gaussians(ply_path: Path) -> dict[str, Any]:
    """Read binary (LE/BE) or ASCII 3DGS/point-cloud PLY into Python lists."""
    raw = Path(ply_path).read_bytes()
    fmt, count, prop_pairs, stride, data_start = _parse_ply_header(raw[:65536])
    prop_names = [name for _, name in prop_pairs]
    prop_types = [ptype for ptype, _ in prop_pairs]
    if fmt not in ("binary_little_endian", "binary_big_endian", "ascii"):
        raise ValueError(f"Unsupported PLY format: {fmt}")
    if count <= 0 or stride <= 0:
        raise ValueError("PLY contains zero vertices.")

    idx = {name: i for i, name in enumerate(prop_names)}
    for req in ("x", "y", "z"):
        if req not in idx:
            raise ValueError(f"PLY missing required property '{req}'")

    ix, iy, iz = idx["x"], idx["y"], idx["z"]
    idc = (idx.get("f_dc_0"), idx.get("f_dc_1"), idx.get("f_dc_2"))
    irgb = (idx.get("red"), idx.get("green"), idx.get("blue"))
    iop = idx.get("opacity")
    isc = (idx.get("scale_0"), idx.get("scale_1"), idx.get("scale_2"))
    irot = (idx.get("rot_0"), idx.get("rot_1"), idx.get("rot_2"), idx.get("rot_3"))
    rest_indices = [idx[f"f_rest_{k}"] for k in range(45) if f"f_rest_{k}" in idx]
    sh_degree = _sh_degree_for_rest_count(len(rest_indices))
    rest_keep = _sh_rest_count_for_degree(sh_degree)
    rest_indices = rest_indices[:rest_keep]

    has_dc = all(v is not None for v in idc)
    has_rgb = all(v is not None for v in irgb)
    has_sc = all(v is not None for v in isc)
    has_rot = all(v is not None for v in irot)
    rgb_is_float = bool(has_rgb and prop_types[irgb[0]] in ("float", "float32", "double", "float64"))

    if fmt in ("binary_little_endian", "binary_big_endian"):
        needed = data_start + count * stride
        if len(raw) < needed:
            raise ValueError(
                f"PLY file is truncated: header declares {count} vertices "
                f"({stride} bytes each) but file has {len(raw)} bytes (need >= {needed})."
            )
        endian = "<" if fmt == "binary_little_endian" else ">"
        struct_chars = [endian] + [_PLY_TYPE_FMT[ptype][0] for ptype in prop_types]
        unpacker = struct.Struct("".join(struct_chars))
        rows_iter = list(unpacker.iter_unpack(memoryview(raw)[data_start : data_start + count * stride]))
    else:
        rows_iter = []
        ncols = len(prop_names)
        int_cols = {i for i, pt in enumerate(prop_types) if pt not in ("float", "float32", "double", "float64")}
        for raw_line in raw[data_start:].splitlines():
            line = raw_line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) < ncols:
                raise ValueError(f"ASCII PLY row {len(rows_iter)} has too few columns ({len(parts)} < {ncols}).")
            try:
                parsed_row = tuple(
                    int(float(parts[j])) if j in int_cols else float(parts[j])
                    for j in range(ncols)
                )
            except ValueError as exc:
                raise ValueError(f"ASCII PLY row {len(rows_iter)} contains non-numeric data.") from exc
            rows_iter.append(parsed_row)
            if len(rows_iter) >= count:
                break
        if len(rows_iter) < count:
            raise ValueError(
                f"ASCII PLY file is truncated: header declares {count} vertices but found only {len(rows_iter)}."
            )

    rgb_norm = 255.0
    if has_rgb and rgb_is_float and rows_iter:
        sample_step = max(1, len(rows_iter) // 256)
        max_c = 0.0
        for r_idx in range(0, len(rows_iter), sample_step):
            row = rows_iter[r_idx]
            max_c = max(max_c, float(row[irgb[0]]), float(row[irgb[1]]), float(row[irgb[2]]))
        if max_c <= 1.001:
            rgb_norm = 1.0

    positions: list[tuple[float, float, float]] = []
    dc: list[tuple[float, float, float]] = []
    opacities: list[float] = []
    scales: list[tuple[float, float, float]] = []
    rotations: list[tuple[float, float, float, float]] = []
    sh_rest: list[tuple[float, ...]] = []

    for row in rows_iter:
        positions.append((float(row[ix]), float(row[iy]), float(row[iz])))
        if has_dc:
            dc.append((float(row[idc[0]]), float(row[idc[1]]), float(row[idc[2]])))
        elif has_rgb:
            dc.append((
                (float(row[irgb[0]]) / rgb_norm - 0.5) / SH_C0,
                (float(row[irgb[1]]) / rgb_norm - 0.5) / SH_C0,
                (float(row[irgb[2]]) / rgb_norm - 0.5) / SH_C0,
            ))
        else:
            dc.append((0.0, 0.0, 0.0))
        opacities.append(float(row[iop]) if iop is not None else 2.2)
        if has_sc:
            scales.append((float(row[isc[0]]), float(row[isc[1]]), float(row[isc[2]])))
        if has_rot:
            rotations.append((float(row[irot[0]]), float(row[irot[1]]), float(row[irot[2]]), float(row[irot[3]])))
        else:
            rotations.append((1.0, 0.0, 0.0, 0.0))
        if rest_indices:
            sh_rest.append(tuple(float(row[j]) for j in rest_indices))

    if not has_sc:
        def_s = _adaptive_log_scale(positions)
        scales = [(def_s, def_s, def_s)] * len(positions)

    return {
        "count": len(positions),
        "sh_degree": sh_degree,
        "positions": positions,
        "dc": dc,
        "opacities": opacities,
        "scales": scales,
        "rotations": rotations,
        "sh_rest": sh_rest,
    }


def render_splat_preview_png(
    data_or_path: dict[str, Any] | Path,
    out_png: Path,
    width: int = 480,
    height: int = 320,
    max_points: int = 6000,
) -> Path:
    """Fast pure-Python + PIL preview thumbnail renderer for any .ply/.spz Gaussian Splat."""
    import tempfile
    from PIL import Image, ImageDraw

    if isinstance(data_or_path, dict):
        data = data_or_path
    else:
        src = Path(data_or_path)
        if src.suffix.lower() == ".spz":
            with tempfile.TemporaryDirectory() as td:
                tmp_ply = Path(td) / "tmp.ply"
                decode_spz(src, tmp_ply)
                data = read_ply_gaussians(tmp_ply)
        else:
            data = read_ply_gaussians(src)

    positions = data.get("positions") or []
    dc = data.get("dc") or []
    opacities = data.get("opacities") or []
    n = len(positions)

    img = Image.new("RGB", (width, height), (18, 18, 21))
    draw = ImageDraw.Draw(img)
    if n == 0:
        out_p = Path(out_png)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_p, format="PNG")
        return out_p

    step = max(1, n // max_points)
    pts: list[tuple[float, float, float, int, int, int]] = []
    for i in range(0, n, step):
        x, y, z = positions[i]
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            continue
        if i < len(opacities) and _sigmoid(opacities[i]) < 0.05:
            continue
        if i < len(dc):
            d0, d1, d2 = dc[i]
            r = _clamp_u8((0.5 + SH_C0 * d0) * 255.0)
            g = _clamp_u8((0.5 + SH_C0 * d1) * 255.0)
            b = _clamp_u8((0.5 + SH_C0 * d2) * 255.0)
        else:
            r, g, b = 185, 195, 210
        # OpenCV -> preview camera (Y up, Z forward-away)
        pts.append((x, -y, -z, r, g, b))

    if pts:
        xs = sorted(p[0] for p in pts)
        ys = sorted(p[1] for p in pts)
        zs = sorted(p[2] for p in pts)
        lo = int(len(pts) * 0.05)
        hi = min(len(pts) - 1, int(len(pts) * 0.95))
        cx = xs[len(xs) // 2]
        cy = ys[len(ys) // 2]
        cz = zs[len(zs) // 2]
        span = max(0.5, xs[hi] - xs[lo], ys[hi] - ys[lo], zs[hi] - zs[lo])
        cam_dist = span * 1.45
        yaw, pitch = 0.28, 0.16
        cyaw, syaw = math.cos(yaw), math.sin(yaw)
        cpitch, spitch = math.cos(pitch), math.sin(pitch)
        focal = min(width, height) * 0.92
        projected: list[tuple[float, float, float, int, int, int]] = []
        for x, y, z, r, g, b in pts:
            dx, dy, dz = x - cx, y - cy, z - cz
            rx = dx * cyaw + dz * syaw
            rz0 = -dx * syaw + dz * cyaw
            ry = dy * cpitch - rz0 * spitch
            rz = dy * spitch + rz0 * cpitch + cam_dist
            if rz <= 0.1:
                continue
            sx = width * 0.5 + (rx / rz) * focal
            sy = height * 0.5 - (ry / rz) * focal
            if -4 <= sx <= width + 4 and -4 <= sy <= height + 4:
                projected.append((rz, sx, sy, r, g, b))
        projected.sort(key=lambda item: item[0], reverse=True)
        for rz, sx, sy, r, g, b in projected:
            rad = max(1, min(4, int(round(2.6 * (cam_dist / max(0.25, rz))))))
            draw.ellipse((sx - rad, sy - rad, sx + rad, sy + rad), fill=(r, g, b))

    out_p = Path(out_png)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_p, format="PNG")
    return out_p


def write_ply_gaussians(ply_path: Path, data: dict[str, Any]) -> Path:
    """Write standard binary little-endian 3DGS PLY preserving SH1-3 when present."""
    n = len(data["positions"])
    sh_deg = int(data.get("sh_degree", 0))
    rest_n = _sh_rest_count_for_degree(sh_deg)
    sh_rest = data.get("sh_rest") or []
    if rest_n > 0 and len(sh_rest) != n:
        rest_n = 0
        sh_deg = 0

    header_lines = [
        "ply",
        "format binary_little_endian 1.0",
        f"element vertex {n}",
        "property float x",
        "property float y",
        "property float z",
        "property float f_dc_0",
        "property float f_dc_1",
        "property float f_dc_2",
    ]
    for k in range(rest_n):
        header_lines.append(f"property float f_rest_{k}")
    header_lines.extend([
        "property float opacity",
        "property float scale_0",
        "property float scale_1",
        "property float scale_2",
        "property float rot_0",
        "property float rot_1",
        "property float rot_2",
        "property float rot_3",
        "end_header\n",
    ])
    header_bytes = "\n".join(header_lines).encode("ascii")

    packer = struct.Struct("<" + "f" * (14 + rest_n))
    out = bytearray(len(header_bytes) + n * packer.size)
    out[: len(header_bytes)] = header_bytes
    off = len(header_bytes)

    positions = data["positions"]
    dc = data["dc"]
    opacities = data["opacities"]
    scales = data["scales"]
    rotations = data["rotations"]

    for i in range(n):
        x, y, z = positions[i]
        d0, d1, d2 = dc[i]
        op = opacities[i]
        s0, s1, s2 = scales[i]
        r0, r1, r2, r3 = rotations[i]
        if rest_n:
            packer.pack_into(out, off, x, y, z, d0, d1, d2, *sh_rest[i], op, s0, s1, s2, r0, r1, r2, r3)
        else:
            packer.pack_into(out, off, x, y, z, d0, d1, d2, op, s0, s1, s2, r0, r1, r2, r3)
        off += packer.size

    p = Path(ply_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(out)
    return p


def encode_spz(ply_path: Path, spz_path: Path) -> dict[str, Any]:
    """Encode a 3DGS .ply into Niantic SPZ v2 gzip format (~8-10x smaller)."""
    data = read_ply_gaussians(ply_path)
    n = data["count"]
    sh_deg = int(data["sh_degree"])
    rest_n = _sh_rest_count_for_degree(sh_deg)

    frac_scale = float(1 << SPZ_FRAC_BITS)
    pos_buf = bytearray(n * 9)
    alpha_buf = bytearray(n)
    color_buf = bytearray(n * 3)
    scale_buf = bytearray(n * 3)
    rot_buf = bytearray(n * 3)
    sh_buf = bytearray(n * rest_n) if rest_n else bytearray()

    positions = data["positions"]
    dc = data["dc"]
    opacities = data["opacities"]
    scales = data["scales"]
    rotations = data["rotations"]
    sh_rest = data["sh_rest"]

    for i in range(n):
        # 24-bit signed fixed point positions
        p9 = i * 9
        for axis, val in enumerate(positions[i]):
            q = int(round(val * frac_scale))
            q = max(-8388608, min(8388607, q))
            u = q & 0xFFFFFF
            pos_buf[p9 + axis * 3 + 0] = u & 0xFF
            pos_buf[p9 + axis * 3 + 1] = (u >> 8) & 0xFF
            pos_buf[p9 + axis * 3 + 2] = (u >> 16) & 0xFF

        alpha_buf[i] = _clamp_u8(_sigmoid(opacities[i]) * 255.0)

        c3 = i * 3
        d0, d1, d2 = dc[i]
        color_buf[c3 + 0] = _clamp_u8((d0 * SPZ_COLOR_SCALE + 0.5) * 255.0)
        color_buf[c3 + 1] = _clamp_u8((d1 * SPZ_COLOR_SCALE + 0.5) * 255.0)
        color_buf[c3 + 2] = _clamp_u8((d2 * SPZ_COLOR_SCALE + 0.5) * 255.0)

        s0, s1, s2 = scales[i]
        scale_buf[c3 + 0] = _clamp_u8((s0 + 10.0) * 16.0)
        scale_buf[c3 + 1] = _clamp_u8((s1 + 10.0) * 16.0)
        scale_buf[c3 + 2] = _clamp_u8((s2 + 10.0) * 16.0)

        qw, qx, qy, qz = rotations[i]
        qn = math.hypot(qw, qx, qy, qz) or 1.0
        if qw < 0.0:
            qn = -qn
        qx /= qn
        qy /= qn
        qz /= qn
        rot_buf[c3 + 0] = _clamp_u8(qx * 127.5 + 127.5)
        rot_buf[c3 + 1] = _clamp_u8(qy * 127.5 + 127.5)
        rot_buf[c3 + 2] = _clamp_u8(qz * 127.5 + 127.5)

        if rest_n:
            base = i * rest_n
            row = sh_rest[i]
            for k in range(rest_n):
                sh_buf[base + k] = _clamp_u8(row[k] * 128.0 + 128.0)

    header = struct.pack("<IIIBBBB", SPZ_MAGIC, SPZ_VERSION, n, sh_deg, SPZ_FRAC_BITS, 0, 0)
    payload = bytes(header) + bytes(pos_buf) + bytes(alpha_buf) + bytes(color_buf) + bytes(scale_buf) + bytes(rot_buf) + bytes(sh_buf)

    out_path = Path(spz_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out_path, "wb", compresslevel=6) as gz:
        gz.write(payload)

    ply_size = Path(ply_path).stat().st_size
    spz_size = out_path.stat().st_size
    return {
        "spz_path": str(out_path),
        "gaussian_count": n,
        "sh_degree": sh_deg,
        "ply_size_bytes": ply_size,
        "spz_size_bytes": spz_size,
        "compression_ratio": round(ply_size / max(1, spz_size), 2),
    }


def decode_spz(spz_path: Path, out_ply_path: Path) -> Path:
    """Decode Niantic SPZ v2 gzip back into a standard 3DGS .ply file."""
    try:
        raw = _read_gzip_bounded(spz_path)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Invalid SPZ file: {exc}") from exc
    try:
        n, sh_deg, frac_bits, rest_n = _validate_spz_payload(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid SPZ file: {exc}") from exc

    off = 16
    pos_b = raw[off : off + n * 9]; off += n * 9
    alp_b = raw[off : off + n]; off += n
    col_b = raw[off : off + n * 3]; off += n * 3
    scl_b = raw[off : off + n * 3]; off += n * 3
    rot_b = raw[off : off + n * 3]; off += n * 3
    sh_b = raw[off : off + n * rest_n] if rest_n else b""

    inv_scale = 1.0 / float(1 << frac_bits)
    positions = []
    dc = []
    opacities = []
    scales = []
    rotations = []
    sh_rest = []

    for i in range(n):
        p9 = i * 9
        xyz = []
        for axis in range(3):
            b0 = pos_b[p9 + axis * 3 + 0]
            b1 = pos_b[p9 + axis * 3 + 1]
            b2 = pos_b[p9 + axis * 3 + 2]
            u = b0 | (b1 << 8) | (b2 << 16)
            if u & 0x800000:
                u -= 0x1000000
            xyz.append(u * inv_scale)
        positions.append((xyz[0], xyz[1], xyz[2]))

        opacities.append(_logit(alp_b[i] / 255.0))
        c3 = i * 3
        dc.append((
            (col_b[c3 + 0] / 255.0 - 0.5) / SPZ_COLOR_SCALE,
            (col_b[c3 + 1] / 255.0 - 0.5) / SPZ_COLOR_SCALE,
            (col_b[c3 + 2] / 255.0 - 0.5) / SPZ_COLOR_SCALE,
        ))
        scales.append((
            scl_b[c3 + 0] / 16.0 - 10.0,
            scl_b[c3 + 1] / 16.0 - 10.0,
            scl_b[c3 + 2] / 16.0 - 10.0,
        ))
        qx = (rot_b[c3 + 0] - 127.5) / 127.5
        qy = (rot_b[c3 + 1] - 127.5) / 127.5
        qz = (rot_b[c3 + 2] - 127.5) / 127.5
        qw = math.sqrt(max(0.0, 1.0 - (qx * qx + qy * qy + qz * qz)))
        rotations.append((qw, qx, qy, qz))
        if rest_n:
            base = i * rest_n
            sh_rest.append(tuple((sh_b[base + k] - 128.0) / 128.0 for k in range(rest_n)))

    return write_ply_gaussians(out_ply_path, {
        "count": n,
        "sh_degree": sh_deg,
        "positions": positions,
        "dc": dc,
        "opacities": opacities,
        "scales": scales,
        "rotations": rotations,
        "sh_rest": sh_rest,
    })


def _quat_mul(q1: tuple[float, float, float, float], q2: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    w1, x1, y1, z1 = q1
    w2, x2, y2, z2 = q2
    return (
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    )


def _quat_from_two_vectors(v_from: tuple[float, float, float], v_to: tuple[float, float, float]) -> tuple[float, float, float, float]:
    fx, fy, fz = v_from
    tx, ty, tz = v_to
    dot = fx * tx + fy * ty + fz * tz
    if dot > 0.99999:
        return (1.0, 0.0, 0.0, 0.0)
    if dot < -0.99999:
        return (0.0, 1.0, 0.0, 0.0)
    cx = fy * tz - fz * ty
    cy = fz * tx - fx * tz
    cz = fx * ty - fy * tx
    w = 1.0 + dot
    n = math.hypot(w, cx, cy, cz) or 1.0
    return (w / n, cx / n, cy / n, cz / n)


def _rotate_vec_by_quat(v: tuple[float, float, float], q: tuple[float, float, float, float]) -> tuple[float, float, float]:
    w, qx, qy, qz = q
    vx, vy, vz = v
    tx = 2.0 * (qy * vz - qz * vy)
    ty = 2.0 * (qz * vx - qx * vz)
    tz = 2.0 * (qx * vy - qy * vx)
    return (
        vx + w * tx + (qy * tz - qz * ty),
        vy + w * ty + (qz * tx - qx * tz),
        vz + w * tz + (qx * ty - qy * tx),
    )


def _estimate_floor_plane_ransac(positions: list[tuple[float, float, float]]) -> tuple[tuple[float, float, float], float] | None:
    """Estimate dominant floor plane normal in OpenCV space (Y down => floor has high Y)."""
    n = len(positions)
    if n < 30:
        return None
    step = max(1, n // 4000)
    ys = sorted(positions[i][1] for i in range(0, n, step))
    # Floor candidates live in the bottom 25% of the room (largest Y in OpenCV Y-down)
    y_cut = ys[int(len(ys) * 0.72)]
    cand = [positions[i] for i in range(0, n, step) if positions[i][1] >= y_cut]
    if len(cand) < 12:
        return None

    rng = random.Random(42)
    best_inliers = -1
    best_normal = (0.0, -1.0, 0.0)
    best_d = 0.0
    tol = 0.06
    for _ in range(90):
        a, b, c = rng.sample(cand, 3)
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nl = math.hypot(nx, ny, nz)
        if nl < 1e-6:
            continue
        nx, ny, nz = nx / nl, ny / nl, nz / nl
        # Ensure normal points UP in OpenCV (-Y)
        if ny > 0:
            nx, ny, nz = -nx, -ny, -nz
        # Only accept near-horizontal planes (within ~35 deg of vertical)
        if -ny < 0.80:
            continue
        d = -(nx * a[0] + ny * a[1] + nz * a[2])
        inliers = 0
        for px, py, pz in cand:
            if abs(nx * px + ny * py + nz * pz + d) <= tol:
                inliers += 1
        if inliers > best_inliers:
            best_inliers = inliers
            best_normal = (nx, ny, nz)
            best_d = d

    if best_inliers < max(6, len(cand) // 10):
        return None
    return best_normal, best_d


def condition_room_splat(
    ply_path: Path,
    out_ply_path: Path | None = None,
    *,
    level_floor: bool = True,
    prune_floaters: bool = True,
    room_mode: str = "walk",
) -> dict[str, Any]:
    """Prune floating artifacts, level the floor plane via RANSAC, and write .meta.json."""
    src = Path(ply_path)
    dst = Path(out_ply_path) if out_ply_path else src
    data = read_ply_gaussians(src)

    positions = data["positions"]
    dc = data["dc"]
    opacities = data["opacities"]
    scales = data["scales"]
    rotations = data["rotations"]
    sh_rest = data["sh_rest"]
    orig_n = len(positions)

    # 1. Validity, opacity, and needle filter
    keep_idx: list[int] = []
    for i in range(orig_n):
        x, y, z = positions[i]
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            continue
        if prune_floaters:
            if _sigmoid(opacities[i]) < 0.025:
                continue
            s0, s1, s2 = scales[i]
            if not (math.isfinite(s0) and math.isfinite(s1) and math.isfinite(s2)):
                continue
            e0 = math.exp(max(-12.0, min(6.0, s0)))
            e1 = math.exp(max(-12.0, min(6.0, s1)))
            e2 = math.exp(max(-12.0, min(6.0, s2)))
            smax = max(e0, e1, e2)
            smin = max(1e-6, min(e0, e1, e2))
            if smax > 3.5 or (smax / smin > 90.0 and smax > 0.25):
                continue
        keep_idx.append(i)

    # 2. Coarse voxel-occupancy floater removal (only if scene is large enough)
    if prune_floaters and len(keep_idx) >= 500:
        xs = sorted(positions[i][0] for i in keep_idx[:: max(1, len(keep_idx) // 2000)])
        ys = sorted(positions[i][1] for i in keep_idx[:: max(1, len(keep_idx) // 2000)])
        zs = sorted(positions[i][2] for i in keep_idx[:: max(1, len(keep_idx) // 2000)])
        span = max(
            1.0,
            xs[int(len(xs) * 0.95)] - xs[int(len(xs) * 0.05)],
            ys[int(len(ys) * 0.95)] - ys[int(len(ys) * 0.05)],
            zs[int(len(zs) * 0.95)] - zs[int(len(zs) * 0.05)],
        )
        cell = max(0.08, span / 48.0)
        inv_c = 1.0 / cell
        counts: dict[tuple[int, int, int], int] = {}
        for i in keep_idx:
            x, y, z = positions[i]
            k = (int(math.floor(x * inv_c)), int(math.floor(y * inv_c)), int(math.floor(z * inv_c)))
            counts[k] = counts.get(k, 0) + 1
        filtered = []
        for i in keep_idx:
            x, y, z = positions[i]
            k = (int(math.floor(x * inv_c)), int(math.floor(y * inv_c)), int(math.floor(z * inv_c)))
            if counts.get(k, 0) >= 2:
                filtered.append(i)
        if len(filtered) >= max(50, int(len(keep_idx) * 0.4)):
            keep_idx = filtered

    new_pos = [positions[i] for i in keep_idx]
    new_dc = [dc[i] for i in keep_idx]
    new_op = [opacities[i] for i in keep_idx]
    new_sc = [scales[i] for i in keep_idx]
    new_rot = [rotations[i] for i in keep_idx]
    new_rest = [sh_rest[i] for i in keep_idx] if sh_rest else []

    leveled = False
    if level_floor and len(new_pos) >= 30:
        plane = _estimate_floor_plane_ransac(new_pos)
        if plane is not None:
            normal, _d = plane
            q_align = _quat_from_two_vectors(normal, (0.0, -1.0, 0.0))
            if q_align[0] < 0.99998:
                new_pos = [_rotate_vec_by_quat(p, q_align) for p in new_pos]
                new_rot = [_quat_mul(q_align, r) for r in new_rot]
                leveled = True

    out_data = {
        "count": len(new_pos),
        "sh_degree": data["sh_degree"],
        "positions": new_pos,
        "dc": new_dc,
        "opacities": new_op,
        "scales": new_sc,
        "rotations": new_rot,
        "sh_rest": new_rest,
    }
    write_ply_gaussians(dst, out_data)

    # Compute WebGL-space bounds & spawn metadata (OpenCV -> WebGL: y=-y, z=-z)
    if new_pos:
        step = max(1, len(new_pos) // 4000)
        wxs = sorted(new_pos[i][0] for i in range(0, len(new_pos), step))
        wys = sorted(-new_pos[i][1] for i in range(0, len(new_pos), step))
        wzs = sorted(-new_pos[i][2] for i in range(0, len(new_pos), step))
        lo = lambda a: a[int(len(a) * 0.05)]
        hi = lambda a: a[int(len(a) * 0.95)]
        mid = lambda a: a[len(a) // 2]
        floor_y = lo(wys)
        ceil_y = hi(wys)
        eye_y = min(ceil_y - 0.25, floor_y + max(0.8, min(1.65, (ceil_y - floor_y) * 0.55)))
        meta = {
            "point_count": len(new_pos),
            "removed_floaters": orig_n - len(new_pos),
            "leveled": leveled,
            "sh_degree": data["sh_degree"],
            "room_mode": room_mode,
            "floor_y": round(floor_y, 3),
            "spawn": [round(mid(wxs), 3), round(eye_y, 3), round(mid(wzs), 3)],
            "bounds": {
                "min": [round(lo(wxs), 3), round(floor_y, 3), round(lo(wzs), 3)],
                "max": [round(hi(wxs), 3), round(ceil_y, 3), round(hi(wzs), 3)],
            },
        }
    else:
        meta = {"point_count": 0, "removed_floaters": orig_n, "leveled": False, "sh_degree": 0, "room_mode": "orbit"}

    meta_path = dst.with_suffix(".meta.json")
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta
