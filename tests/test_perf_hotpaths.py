"""Offline CPU hot-path benchmarks + presets coverage (Cycle 009 perf/tests lane).

Benchmarks repeatable offline hot paths and reports measured timings (ms) plus a
ranked hotspot summary (printed by TestZzPerfReport, which runs last):

1. studio_core/db.py        - sync_history_to_db (500 items, O(1) connections) +
                              find_duplicate_asset lookup over 500 rows.
2. studio_core/splat_post.py - synthetic 5,000-splat SPZ v2 encode/validate/decode +
                              oversized/corrupt gzip fast-reject (bounded reader).
3. studio_core/catalog.py   - load_catalog on a 100-entry synthetic models.json +
                              _inspect_repo_cache on a synthetic snapshot tree.
4. backend.py helpers       - 1,000 calls each to _scrub_diagnostics_text and
                              _validate_release_url (read-only; backend.py untouched).
5. studio_core/presets.py   - direct unit/coverage tests for preset definitions,
                              lookups, and edge cases (no dedicated test file existed).

Hermetic: every test uses TemporaryDirectory + mock.patch with addCleanup. Zero
writes to real outputs/, models.json, config.json, or studio_index.db; zero
sys.modules mutation; no network. Wall-clock assertions are generous upper bounds
only (<= 5.0s); timings are reported, never asserted tightly.
"""

from __future__ import annotations

import gzip
import json
import sqlite3
import struct
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import backend
from studio_core import catalog as catalog_mod
from studio_core import db as db_mod
from studio_core import presets as presets_mod
from studio_core import splat_post as splat_mod

# Collected across benchmark tests; printed ranked by TestZzPerfReport (last).
PERF: dict[str, float] = {}

GENEROUS_BOUND_S = 5.0


def _record(name: str, elapsed_s: float) -> float:
    PERF[name] = elapsed_s * 1000.0
    return elapsed_s


class _TempDirCase(unittest.TestCase):
    """Base: strict TemporaryDirectory isolation with addCleanup."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="perf-hotpaths-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)


# ---------------------------------------------------------------------------
# 1. studio_core/db.py hot paths
# ---------------------------------------------------------------------------


def _synthetic_history_items(n: int) -> list[dict]:
    items = []
    for i in range(n):
        items.append(
            {
                "id": f"perf-item-{i:04d}",
                "media_type": "image",
                "model": "z-image-turbo",
                "prompt": f"a pierogi-shaped robot #{i} in a Polish kitchen, cinematic",
                "seed": 1000 + i,
                "width": 1024,
                "height": 1024,
                "file_size_bytes": 2_000_000 + i,
                "favorite": bool(i % 7 == 0),
                "rating": i % 6,
                "output_path": f"outputs/perf-item-{i:04d}.png",
                "created_at": f"2026-12-27T00:{i % 60:02d}:00+00:00",
            }
        )
    return items


class TestDbHotPaths(_TempDirCase):
    def test_sync_history_500_items_uses_single_connection(self) -> None:
        db_path = self.tmp / "studio_index.db"
        items = _synthetic_history_items(500)

        real_connect = sqlite3.connect
        connect_calls: list[tuple] = []

        def counting_connect(*args, **kwargs):
            connect_calls.append((args, kwargs))
            return real_connect(*args, **kwargs)

        patcher = patch.object(sqlite3, "connect", new=counting_connect)
        patcher.start()
        self.addCleanup(patcher.stop)

        start = time.perf_counter()
        count = db_mod.sync_history_to_db(items, db_path=db_path)
        elapsed = _record("db.sync_history_to_db(500 items)", time.perf_counter() - start)

        self.assertEqual(count, 500)
        self.assertTrue(db_path.is_file())
        # Structural O(1) assertion: one batch = exactly one sqlite connection,
        # regardless of item count (bulk upsert + single commit).
        self.assertEqual(len(connect_calls), 1, "sync_history_to_db must open exactly 1 connection")
        self.assertLess(elapsed, GENEROUS_BOUND_S)

        # Rows really landed (verified outside the counted window).
        conn = real_connect(str(db_path))
        try:
            rows = conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
            fts = conn.execute("SELECT COUNT(*) FROM assets_fts").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(rows, 500)
        self.assertEqual(fts, 500)

    def test_find_duplicate_asset_over_500_rows(self) -> None:
        db_path = self.tmp / "studio_index.db"
        items = _synthetic_history_items(500)
        db_mod.sync_history_to_db(items, db_path=db_path)

        target = items[250]
        start = time.perf_counter()
        hit = db_mod.find_duplicate_asset(
            target["model"], target["prompt"], target["seed"],
            target["width"], target["height"], db_path=db_path,
        )
        hit_ms = _record("db.find_duplicate_asset(hit, 500 rows)", time.perf_counter() - start)

        self.assertIsNotNone(hit)
        self.assertEqual(hit["id"], target["id"])
        self.assertLess(hit_ms / 1000.0, GENEROUS_BOUND_S)

        start = time.perf_counter()
        miss = db_mod.find_duplicate_asset(
            "no-such-model", "no-such-prompt", 999999, 512, 512, db_path=db_path,
        )
        miss_ms = _record("db.find_duplicate_asset(miss, 500 rows)", time.perf_counter() - start)
        self.assertIsNone(miss)
        self.assertLess(miss_ms / 1000.0, GENEROUS_BOUND_S)

        # Structural: each lookup opens exactly one connection (no leak per call).
        real_connect = sqlite3.connect
        calls: list[tuple] = []

        def counting_connect(*args, **kwargs):
            calls.append((args, kwargs))
            return real_connect(*args, **kwargs)

        patcher = patch.object(sqlite3, "connect", new=counting_connect)
        patcher.start()
        self.addCleanup(patcher.stop)
        db_mod.find_duplicate_asset(
            target["model"], target["prompt"], target["seed"],
            target["width"], target["height"], db_path=db_path,
        )
        self.assertEqual(len(calls), 1)

    def test_sync_history_empty_and_invalid_items(self) -> None:
        db_path = self.tmp / "studio_index.db"
        self.assertEqual(db_mod.sync_history_to_db([], db_path=db_path), 0)
        self.assertEqual(db_mod.sync_history_to_db([{"no_id": 1}, "junk", None], db_path=db_path), 0)


# ---------------------------------------------------------------------------
# 2. studio_core/splat_post.py hot paths
# ---------------------------------------------------------------------------


def _synthetic_splat_data(n: int, seed: int = 42) -> dict:
    import math
    import random

    rng = random.Random(seed)
    positions, dc, opacities, scales, rotations = [], [], [], [], []
    for _ in range(n):
        positions.append((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0, 2)))
        dc.append((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1)))
        opacities.append(rng.uniform(-2, 2))
        scales.append((math.log(rng.uniform(0.001, 0.05)),) * 3)
        qw = math.sqrt(rng.random())
        qxyz = [math.sqrt(1 - qw * qw + 1e-9) * rng.uniform(-1, 1) for _ in range(3)]
        rotations.append((qw, *qxyz))
    return {
        "count": n,
        "sh_degree": 0,
        "positions": positions,
        "dc": dc,
        "opacities": opacities,
        "scales": scales,
        "rotations": rotations,
    }


class TestSplatHotPaths(_TempDirCase):
    def _build_spz(self, n: int = 5000) -> tuple[Path, Path]:
        ply_path = self.tmp / "synthetic.ply"
        spz_path = self.tmp / "synthetic.spz"
        splat_mod.write_ply_gaussians(ply_path, _synthetic_splat_data(n))
        splat_mod.encode_spz(ply_path, spz_path)
        return ply_path, spz_path

    def test_spz_v2_roundtrip_benchmark_5000_splats(self) -> None:
        ply_path, spz_path = self._build_spz(5000)
        self.assertGreater(spz_path.stat().st_size, 0)

        start = time.perf_counter()
        meta = splat_mod.validate_splat_file(spz_path)
        validate_ms = _record("splat.validate_splat_file(spz, 5k splats)", time.perf_counter() - start)
        self.assertEqual(meta["format"], "spz")
        self.assertEqual(meta["version"], 2)
        self.assertEqual(meta["gaussian_count"], 5000)
        self.assertLess(validate_ms / 1000.0, GENEROUS_BOUND_S)

        out_ply = self.tmp / "decoded.ply"
        start = time.perf_counter()
        splat_mod.decode_spz(spz_path, out_ply)
        decode_ms = _record("splat.decode_spz(5k splats)", time.perf_counter() - start)
        self.assertLess(decode_ms / 1000.0, GENEROUS_BOUND_S)

        start = time.perf_counter()
        data = splat_mod.read_ply_gaussians(out_ply)
        read_ms = _record("splat.read_ply_gaussians(5k splats)", time.perf_counter() - start)
        self.assertEqual(data["count"], 5000)
        self.assertLess(read_ms / 1000.0, GENEROUS_BOUND_S)

    def test_encode_spz_benchmark_5000_splats(self) -> None:
        ply_path = self.tmp / "encode_src.ply"
        splat_mod.write_ply_gaussians(ply_path, _synthetic_splat_data(5000))
        spz_path = self.tmp / "encode_out.spz"
        start = time.perf_counter()
        info = splat_mod.encode_spz(ply_path, spz_path)
        encode_ms = _record("splat.encode_spz(5k splats)", time.perf_counter() - start)
        self.assertEqual(info["gaussian_count"], 5000)
        self.assertGreater(info["ply_size_bytes"], info["spz_size_bytes"])
        self.assertLess(encode_ms / 1000.0, GENEROUS_BOUND_S)

    def test_gzip_bounded_reader_rejects_oversized_fast(self) -> None:
        # Structural guard: the production default limit is 256 MiB.
        self.assertEqual(splat_mod.MAX_SPZ_DECOMPRESSED_BYTES, 256 * 1024 * 1024)

        gz_path = self.tmp / "oversized.spz"
        with gzip.open(gz_path, "wb", compresslevel=6) as gz:
            gz.write(bytes(1024 * 1024))  # 1 MiB of zeros, tiny on disk

        start = time.perf_counter()
        with self.assertRaises(ValueError) as ctx:
            splat_mod._read_gzip_bounded(gz_path, max_bytes=4096)
        elapsed = _record("splat._read_gzip_bounded(oversized fast-reject)", time.perf_counter() - start)
        self.assertIn("exceeds limit", str(ctx.exception))
        # Fast-reject must stop at the limit, not stream the whole payload.
        self.assertLess(elapsed, 2.0)

    def test_corrupt_gzip_fast_reject(self) -> None:
        not_gzip = self.tmp / "corrupt.spz"
        not_gzip.write_bytes(b"this is definitely not a gzip stream at all")
        start = time.perf_counter()
        with self.assertRaises(ValueError):
            splat_mod.validate_splat_file(not_gzip)
        elapsed = _record("splat.validate_splat_file(non-gzip reject)", time.perf_counter() - start)
        self.assertLess(elapsed, 2.0)

        # Valid gzip, invalid SPZ magic -> rejected without blowing up.
        bad_magic = self.tmp / "bad_magic.spz"
        header = struct.pack("<IIIBBBB", 0xDEADBEEF, 2, 10, 0, 12, 0, 0)
        with gzip.open(bad_magic, "wb", compresslevel=6) as gz:
            gz.write(header + bytes(190))
        start = time.perf_counter()
        with self.assertRaises(ValueError):
            splat_mod.validate_splat_file(bad_magic)
        elapsed = _record("splat.validate_splat_file(bad magic reject)", time.perf_counter() - start)
        self.assertLess(elapsed, 2.0)

        # Valid gzip + valid header, truncated payload -> exact-length check rejects.
        truncated = self.tmp / "truncated.spz"
        header = struct.pack("<IIIBBBB", splat_mod.SPZ_MAGIC, 2, 100, 0, 12, 0, 0)
        with gzip.open(truncated, "wb", compresslevel=6) as gz:
            gz.write(header + bytes(50))  # claims 100 points, needs 16 + 1900
        with self.assertRaises(ValueError):
            splat_mod.validate_splat_file(truncated)


# ---------------------------------------------------------------------------
# 3. studio_core/catalog.py hot paths
# ---------------------------------------------------------------------------


def _synthetic_catalog_entries(n: int) -> list[dict]:
    entries = []
    for i in range(n):
        entries.append(
            {
                "id": f"bench-org/model-{i:03d}",
                "repo_id": f"bench-org/model-{i:03d}",
                "name": f"Bench Model {i}",
                "engine": "mlx",
                "category": "image",
                "role": "checkpoint",
                "family": "z-image",
                "est_ram_gb": 4 + (i % 8),
                "unfiltered": False,
            }
        )
    return entries


class TestCatalogHotPaths(_TempDirCase):
    def _patch_catalog_paths(self) -> None:
        patcher_json = patch.object(catalog_mod, "MODELS_JSON_PATH", self.tmp / "models.json")
        patcher_hf = patch.object(catalog_mod, "HF_HUB_CACHE", self.tmp / "hf-cache")
        patcher_models = patch.object(catalog_mod, "MODELS_DIR", self.tmp / "models")
        for p in (patcher_json, patcher_hf, patcher_models):
            p.start()
            self.addCleanup(p.stop)

    def test_load_catalog_100_entries_benchmark(self) -> None:
        self._patch_catalog_paths()
        models_json = catalog_mod.MODELS_JSON_PATH
        # Include the default entries verbatim so the merge is a pure read:
        # 100 custom entries + defaults, all metadata complete -> no rewrite.
        entries = [dict(d) for d in catalog_mod.DEFAULT_CATALOG] + _synthetic_catalog_entries(100)
        models_json.write_text(json.dumps(entries), encoding="utf-8")
        before = models_json.read_bytes()

        start = time.perf_counter()
        catalog = catalog_mod.load_catalog()
        elapsed = _record("catalog.load_catalog(100 entries)", time.perf_counter() - start)

        self.assertEqual(len(catalog), 100 + len(catalog_mod.DEFAULT_CATALOG))
        self.assertLess(elapsed, GENEROUS_BOUND_S)
        # Complete, up-to-date file must not be rewritten on a clean merge.
        self.assertEqual(models_json.read_bytes(), before)

    def test_load_catalog_missing_file_seeds_defaults(self) -> None:
        self._patch_catalog_paths()
        catalog = catalog_mod.load_catalog()
        self.assertEqual(len(catalog), len(catalog_mod.DEFAULT_CATALOG))
        self.assertTrue(catalog_mod.MODELS_JSON_PATH.is_file())

    def test_load_catalog_corrupt_file_is_readonly(self) -> None:
        self._patch_catalog_paths()
        catalog_mod.MODELS_JSON_PATH.write_text("{corrupt!!", encoding="utf-8")
        before = catalog_mod.MODELS_JSON_PATH.read_bytes()
        catalog = catalog_mod.load_catalog()
        self.assertEqual(len(catalog), len(catalog_mod.DEFAULT_CATALOG))
        # Corrupt file is never overwritten: user data survives until hand-repair.
        self.assertEqual(catalog_mod.MODELS_JSON_PATH.read_bytes(), before)

    def test_inspect_repo_cache_snapshot_tree_benchmark(self) -> None:
        self._patch_catalog_paths()
        hf_root = catalog_mod.HF_HUB_CACHE
        repo_dir = hf_root / "models--bench--repo"
        snap = repo_dir / "snapshots" / "aaaa1111"
        snap.mkdir(parents=True)
        (snap / "config.json").write_text('{"_class_name": "WanPipeline"}', encoding="utf-8")
        (snap / "model.safetensors").write_bytes(bytes(8192))

        # A second repo whose download is still in flight (.incomplete blob).
        inc_dir = hf_root / "models--bench--inc"
        (inc_dir / "blobs").mkdir(parents=True)
        (inc_dir / "blobs" / "deadbeef.incomplete").write_bytes(bytes(64))
        (inc_dir / "snapshots" / "bbbb2222").mkdir(parents=True)

        start = time.perf_counter()
        result = catalog_mod._inspect_repo_cache("bench/repo")
        elapsed = _record("catalog._inspect_repo_cache(valid snapshot)", time.perf_counter() - start)
        self.assertTrue(result["downloaded"])
        self.assertFalse(result["incomplete"])
        self.assertIn("aaaa1111", result["local_path"] or "")
        self.assertGreater(result["disk_size_bytes"], 0)
        self.assertLess(elapsed, GENEROUS_BOUND_S)

        # Repeat loop for a stable per-call figure (structural: no network, pure FS walk).
        start = time.perf_counter()
        for _ in range(20):
            catalog_mod._inspect_repo_cache("bench/repo")
        loop_ms = _record("catalog._inspect_repo_cache x20", time.perf_counter() - start)
        self.assertLess(loop_ms / 1000.0, GENEROUS_BOUND_S)

        inc = catalog_mod._inspect_repo_cache("bench/inc")
        self.assertFalse(inc["downloaded"])
        self.assertTrue(inc["incomplete"])

        # Invalid repo ids are rejected without touching the filesystem.
        bad = catalog_mod._inspect_repo_cache("../escape/repo")
        self.assertFalse(bad["downloaded"])
        self.assertFalse(bad["incomplete"])


# ---------------------------------------------------------------------------
# 4. backend.py hot helpers (read-only benchmark; backend.py is NOT edited)
# ---------------------------------------------------------------------------


class TestBackendHelperHotPaths(_TempDirCase):
    def test_scrub_diagnostics_text_1000_calls(self) -> None:
        lines = [
            "2026-12-27 12:00:01 ERROR [worker] render failed for /Users/daniel/ai-media-studio/outputs/x.png "
            "with token hf_abcDEF1234567890xyz and header Bearer sk-ant-secret123456",
            "2026-12-27 12:00:02 INFO  loaded catalog from /Users/daniel/models.json (no secrets here)",
            "2026-12-27 12:00:03 WARN  retrying https://cdn.example/x with Bearer tok_live_999",
        ]
        start = time.perf_counter()
        for _ in range(1000):
            for ln in lines:
                backend._scrub_diagnostics_text(ln)
        elapsed = _record("backend._scrub_diagnostics_text(3000 calls)", time.perf_counter() - start)
        self.assertLess(elapsed, GENEROUS_BOUND_S)

        # Correctness spot-checks on each scrubbed line.
        scrubbed_all = [backend._scrub_diagnostics_text(ln) for ln in lines]
        for s in scrubbed_all:
            self.assertNotIn("/Users/daniel", s)
            self.assertNotIn("hf_abcDEF", s)
            self.assertNotIn("sk-ant-secret123456", s)
            self.assertNotIn("tok_live_999", s)
        self.assertIn("~/models.json", scrubbed_all[1])  # /Users/daniel collapsed to ~
        self.assertIn("hf_***", scrubbed_all[0])
        self.assertIn("Bearer ***", scrubbed_all[0])
        self.assertIn("Bearer ***", scrubbed_all[2])

    def test_validate_release_url_1000_calls(self) -> None:
        valid = "https://github.com/dgooding/ai-media-studio-2/releases/download/v1.5.1/app.dmg"
        cdn = "https://objects.githubusercontent.com/asset/app.dmg"
        invalid = [
            "http://github.com/dgooding/ai-media-studio-2/releases/download/v1/app.dmg",
            "https://evil.example.com/app.dmg",
            "https://user:pass@github.com/dgooding/ai-media-studio-2/releases/download/v1/app.dmg",
            "https://github.com/dgooding/ai-media-studio-2/releases/../../etc/passwd",
            "https://github.com/someone-else/repo/releases/download/v1/app.dmg",
            cdn,  # CDN host rejected when allow_cdn=False
        ]

        start = time.perf_counter()
        accepted = 0
        rejected = 0
        rounds = 1000 // 7
        for _ in range(rounds):
            accepted += 1 if backend._validate_release_url(valid) == valid else 0
            accepted += 1 if backend._validate_release_url(cdn, allow_cdn=True) == cdn else 0
            for bad in invalid:
                with self.assertRaises(ValueError):
                    backend._validate_release_url(bad)
                rejected += 1
        elapsed = _record(f"backend._validate_release_url({rounds * 7} calls)", time.perf_counter() - start)
        self.assertGreater(accepted, 0)
        self.assertGreater(rejected, 0)
        self.assertLess(elapsed, GENEROUS_BOUND_S)


# ---------------------------------------------------------------------------
# 5. studio_core/presets.py unit/coverage tests
# ---------------------------------------------------------------------------

_PRESET_REQUIRED_KEYS = {"id", "name", "media_type", "short_desc", "directive", "fallback_template"}


class TestPresetsCoverage(unittest.TestCase):
    def test_preset_lists_are_populated_and_well_formed(self) -> None:
        self.assertGreater(len(presets_mod.IMAGE_PRESETS), 0)
        self.assertGreater(len(presets_mod.VIDEO_PRESETS), 0)
        all_ids: set[str] = set()
        for preset in presets_mod.IMAGE_PRESETS + presets_mod.VIDEO_PRESETS:
            self.assertTrue(_PRESET_REQUIRED_KEYS.issubset(preset.keys()), f"missing keys in {preset.get('id')}")
            pid = preset["id"]
            self.assertNotIn(pid, all_ids, f"duplicate preset id {pid}")
            all_ids.add(pid)
            self.assertTrue(preset["name"].strip())
            self.assertTrue(preset["short_desc"].strip())
            self.assertTrue(preset["directive"].strip())
            self.assertIn("{prompt}", preset["fallback_template"])
        for preset in presets_mod.IMAGE_PRESETS:
            self.assertEqual(preset["media_type"], "image", f"{preset['id']} mislabeled")
        for preset in presets_mod.VIDEO_PRESETS:
            self.assertEqual(preset["media_type"], "video", f"{preset['id']} mislabeled")

    def test_preset_map_matches_lists(self) -> None:
        expected = {p["id"]: p for p in presets_mod.IMAGE_PRESETS + presets_mod.VIDEO_PRESETS}
        self.assertEqual(presets_mod._PRESET_MAP, expected)

    def test_get_presets_grouped_shape(self) -> None:
        grouped = presets_mod.get_presets_grouped()
        self.assertEqual(set(grouped.keys()), {"image", "video"})
        self.assertEqual(len(grouped["image"]), len(presets_mod.IMAGE_PRESETS))
        self.assertEqual(len(grouped["video"]), len(presets_mod.VIDEO_PRESETS))
        for entry in grouped["image"]:
            self.assertEqual(set(entry.keys()), {"id", "name", "short_desc", "media_type"})
            self.assertEqual(entry["media_type"], "image")
        for entry in grouped["video"]:
            self.assertEqual(entry["media_type"], "video")

    def test_get_preset_known_ids(self) -> None:
        first_image = presets_mod.IMAGE_PRESETS[0]
        first_video = presets_mod.VIDEO_PRESETS[0]
        self.assertEqual(presets_mod.get_preset(first_image["id"]), first_image)
        self.assertEqual(presets_mod.get_preset(first_video["id"]), first_video)
        # media_type hint is irrelevant when the id resolves.
        self.assertEqual(presets_mod.get_preset(first_image["id"], media_type="video"), first_image)

    def test_get_preset_fallbacks_and_edge_cases(self) -> None:
        first_image = presets_mod.IMAGE_PRESETS[0]
        first_video = presets_mod.VIDEO_PRESETS[0]
        # Unknown / empty / None ids fall back per media type.
        self.assertEqual(presets_mod.get_preset("no-such-preset"), first_image)
        self.assertEqual(presets_mod.get_preset(None), first_image)
        self.assertEqual(presets_mod.get_preset(""), first_image)
        self.assertEqual(presets_mod.get_preset("   "), first_image)
        self.assertEqual(presets_mod.get_preset("no-such-preset", media_type="video"), first_video)
        for alias in ("video", "t2v", "i2v", "VIDEO", " Video "):
            self.assertEqual(presets_mod.get_preset(None, media_type=alias), first_video, f"alias {alias!r}")
        self.assertEqual(presets_mod.get_preset(None, media_type=""), first_image)
        self.assertEqual(presets_mod.get_preset(None, media_type=None), first_image)
        # Whitespace around a known id still resolves.
        self.assertEqual(presets_mod.get_preset(f"  {first_image['id']} "), first_image)


# ---------------------------------------------------------------------------
# Ranked measurement report (runs last; alphabetical class ordering via name)
# ---------------------------------------------------------------------------


class TestZzPerfReport(unittest.TestCase):
    def test_print_ranked_measurements(self) -> None:
        ranked = sorted(PERF.items(), key=lambda kv: kv[1], reverse=True)
        print("\n=== perf hotpath measurements (ms, total per benchmark) ===")
        for name, ms in ranked:
            print(f"  {ms:9.2f} ms  {name}")
        if not ranked:
            print("  (no measurements recorded)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
