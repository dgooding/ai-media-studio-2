"""Safety tests for the hardened SHARP predict CLI (Cycle 007 Backend #2).

The core .venv has no torch or sharp, so these tests stub both via
sys.modules and exercise the fail-fast validation, device resolution, and
atomic PLY save logic directly.
"""
from __future__ import annotations

import contextlib
import sys
import tempfile
import types
import unittest
from unittest import mock
from pathlib import Path


class _Any:
    """Permissive stand-in for tensors/modules: every operation returns itself."""

    def __getattr__(self, name):
        return self

    def __getitem__(self, key):
        return self

    def __setitem__(self, key, value):
        pass

    def __call__(self, *args, **kwargs):
        return self

    def __truediv__(self, other):
        return self

    def __mul__(self, other):
        return self

    def __imul__(self, other):
        return self

    def __str__(self):
        return "<fake>"


class _FakeDevice:
    def __init__(self, spec):
        self._spec = str(spec)
        self.type = self._spec.split(":")[0]

    def __str__(self):
        return self._spec


class _StopAfterLoad(Exception):
    """Sentinel raised by the fake torch.load to stop the pipeline post-load."""


def _install_fake_torch(test_case: unittest.TestCase, cuda=False, mps=False, load_error=None):
    """Patch stub torch modules into sys.modules for this test; return a call-count dict."""
    calls = {"load": 0}
    torch = types.ModuleType("torch")
    torch.device = _FakeDevice
    torch.float32 = "float32"
    torch.cuda = types.SimpleNamespace(is_available=lambda: cuda)
    torch.backends = types.SimpleNamespace(mps=types.SimpleNamespace(is_available=lambda: mps))
    torch.no_grad = lambda: contextlib.nullcontext()

    def _load(*args, **kwargs):
        calls["load"] += 1
        if load_error is not None:
            raise load_error
        return object()

    torch.load = _load
    torch.from_numpy = lambda arr: _Any()
    torch.tensor = lambda *args, **kwargs: _Any()
    torch.eye = lambda *args, **kwargs: _Any()
    nn = types.ModuleType("torch.nn")
    functional = types.ModuleType("torch.nn.functional")
    functional.interpolate = lambda *args, **kwargs: _Any()
    nn.functional = functional
    torch.nn = nn
    patcher = mock.patch.dict(
        sys.modules,
        {"torch": torch, "torch.nn": nn, "torch.nn.functional": functional},
    )
    patcher.start()
    test_case.addCleanup(patcher.stop)
    return calls


def _install_fake_sharp(test_case: unittest.TestCase):
    """Patch stub sharp modules into sys.modules for this test."""
    sharp = types.ModuleType("sharp")
    models = types.ModuleType("sharp.models")
    models.PredictorParams = lambda: object()
    models.create_predictor = lambda params: _Any()
    utils = types.ModuleType("sharp.utils")
    io_mod = types.ModuleType("sharp.utils.io")

    class _FakeImage:
        shape = (24, 32, 3)

        def copy(self):
            return object()

    io_mod.load_rgb = lambda path: (_FakeImage(), None, 1000.0)
    gaussians_mod = types.ModuleType("sharp.utils.gaussians")
    gaussians_mod.save_ply = lambda g, f_px, hw, path: Path(path).write_bytes(b"ply-fake")
    gaussians_mod.unproject_gaussians = lambda *args, **kwargs: _Any()
    utils.io = io_mod
    utils.gaussians = gaussians_mod
    sharp.models = models
    sharp.utils = utils
    patcher = mock.patch.dict(
        sys.modules,
        {
            "sharp": sharp,
            "sharp.models": models,
            "sharp.utils": utils,
            "sharp.utils.io": io_mod,
            "sharp.utils.gaussians": gaussians_mod,
        },
    )
    patcher.start()
    test_case.addCleanup(patcher.stop)


class TestSharpPredictCli(unittest.TestCase):
    def test_cli_device_default_is_default(self) -> None:
        from studio_core.sharp_predict import _build_parser

        args = _build_parser().parse_args(["-i", "a.png", "-o", "b.ply", "-c", "c.ckpt"])
        self.assertEqual(args.device, "default")


class TestSharpPredictDeviceResolution(unittest.TestCase):
    def test_default_falls_back_to_cpu_when_cuda_and_mps_unavailable(self) -> None:
        _install_fake_torch(self, cuda=False, mps=False)
        from studio_core.sharp_predict import _resolve_device

        self.assertEqual(_resolve_device("default").type, "cpu")

    def test_default_prefers_cuda_then_mps_when_available(self) -> None:
        _install_fake_torch(self, cuda=True, mps=False)
        from studio_core.sharp_predict import _resolve_device

        self.assertEqual(_resolve_device("default").type, "cuda")
        _install_fake_torch(self, cuda=False, mps=True)
        self.assertEqual(_resolve_device("default").type, "mps")

    def test_explicit_unavailable_device_fails_fast_before_load(self) -> None:
        calls = _install_fake_torch(self, cuda=False, mps=False)
        _install_fake_sharp(self)
        from studio_core.sharp_predict import predict_single

        with tempfile.TemporaryDirectory() as td:
            inp = Path(td) / "in.png"
            inp.write_bytes(b"img")
            ckpt = Path(td) / "c.ckpt"
            ckpt.write_bytes(b"ckpt")
            out = Path(td) / "no_stray_dir" / "out.ply"
            for bad in ("mps", "cuda"):
                with self.subTest(device=bad):
                    with self.assertRaises(RuntimeError):
                        predict_single(inp, out, ckpt, bad)
                    self.assertEqual(calls["load"], 0)
                    self.assertFalse(out.parent.exists())


class TestSharpPredictInputValidation(unittest.TestCase):
    def _fixtures(self, td: str):
        inp = Path(td) / "in.png"
        inp.write_bytes(b"img")
        ckpt = Path(td) / "c.ckpt"
        ckpt.write_bytes(b"ckpt")
        return inp, ckpt

    def test_missing_input_fails_fast_before_load(self) -> None:
        calls = _install_fake_torch(self)
        _install_fake_sharp(self)
        from studio_core.sharp_predict import predict_single

        with tempfile.TemporaryDirectory() as td:
            _, ckpt = self._fixtures(td)
            with self.assertRaises(FileNotFoundError):
                predict_single(Path(td) / "nope.png", Path(td) / "out.ply", ckpt, "default")
            self.assertEqual(calls["load"], 0)

    def test_missing_checkpoint_fails_fast_before_load(self) -> None:
        calls = _install_fake_torch(self)
        _install_fake_sharp(self)
        from studio_core.sharp_predict import predict_single

        with tempfile.TemporaryDirectory() as td:
            inp, _ = self._fixtures(td)
            with self.assertRaises(FileNotFoundError):
                predict_single(inp, Path(td) / "out.ply", Path(td) / "nope.ckpt", "default")
            self.assertEqual(calls["load"], 0)

    def test_output_directory_fails_fast_before_load(self) -> None:
        calls = _install_fake_torch(self)
        _install_fake_sharp(self)
        from studio_core.sharp_predict import predict_single

        with tempfile.TemporaryDirectory() as td:
            inp, ckpt = self._fixtures(td)
            out_dir = Path(td) / "out.ply"
            out_dir.mkdir()
            with self.assertRaises(IsADirectoryError):
                predict_single(inp, out_dir, ckpt, "default")
            self.assertEqual(calls["load"], 0)

    def test_output_parent_created_before_load(self) -> None:
        _install_fake_torch(self, load_error=_StopAfterLoad("stop"))
        _install_fake_sharp(self)
        from studio_core.sharp_predict import predict_single

        with tempfile.TemporaryDirectory() as td:
            inp, ckpt = self._fixtures(td)
            out = Path(td) / "nested" / "deep" / "out.ply"
            with self.assertRaises(_StopAfterLoad):
                predict_single(inp, out, ckpt, "default")
            self.assertTrue(out.parent.is_dir())


class TestSharpPredictAtomicSave(unittest.TestCase):
    def test_atomic_save_replaces_target_cleanly(self) -> None:
        from studio_core.sharp_predict import _save_ply_atomic

        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "out.ply"
            target.write_bytes(b"original")
            _save_ply_atomic(target, lambda tmp: Path(tmp).write_bytes(b"fresh"))
            self.assertEqual(target.read_bytes(), b"fresh")
            self.assertEqual([f.name for f in Path(td).iterdir() if ".tmp" in f.name], [])

    def test_atomic_save_cleans_tmp_and_preserves_target_on_error(self) -> None:
        from studio_core.sharp_predict import _save_ply_atomic

        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "out.ply"
            target.write_bytes(b"original")

            def bad_save(tmp):
                Path(tmp).write_bytes(b"partial-garbage")
                raise OSError("simulated disk failure")

            with self.assertRaises(OSError):
                _save_ply_atomic(target, bad_save)
            self.assertEqual(target.read_bytes(), b"original")
            self.assertEqual([f.name for f in Path(td).iterdir() if ".tmp" in f.name], [])

    def test_predict_single_writes_via_atomic_path(self) -> None:
        _install_fake_torch(self)
        _install_fake_sharp(self)
        from studio_core.sharp_predict import predict_single

        with tempfile.TemporaryDirectory() as td:
            inp = Path(td) / "in.png"
            inp.write_bytes(b"img")
            ckpt = Path(td) / "c.ckpt"
            ckpt.write_bytes(b"ckpt")
            out = Path(td) / "out.ply"
            out.write_bytes(b"stale")
            predict_single(inp, out, ckpt, "default")
            self.assertEqual(out.read_bytes(), b"ply-fake")
            self.assertEqual([f.name for f in Path(td).iterdir() if ".tmp" in f.name], [])


if __name__ == "__main__":
    unittest.main()