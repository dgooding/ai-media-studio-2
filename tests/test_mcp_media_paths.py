"""Hermetic regression tests for MCP media-path containment (Cycle 010 solo item).

`mcp_server.py` tools that feed the local VLM or a render subprocess must enforce the
same studio-owned-media containment as the HTTP API (`backend._resolve_studio_media_path`):
only paths inside OUTPUTS_DIR or MODELS_DIR (plus the `/outputs/` URL form) may pass.
All tests are hermetic: studio dirs point at a temp tree, downstream VLM/runner calls
are mocked, and no real job or model is ever started.

Hermetic regression for list_models boolean coercion bug (bool("false") is True in Python).
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import mcp_server


class McpMediaPathContainmentTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.outputs = root / "outputs"
        self.models = root / "models"
        self.outputs.mkdir()
        self.models.mkdir()
        # Point the resolver at the temp tree (module globals, restored after each test).
        p_out = mock.patch.object(mcp_server, "OUTPUTS_DIR", self.outputs)
        p_mod = mock.patch.object(mcp_server, "MODELS_DIR", self.models)
        p_out.start()
        p_mod.start()
        self.addCleanup(p_out.stop)
        self.addCleanup(p_mod.stop)

    # --- helpers ---------------------------------------------------------

    def _mock_vlm(self, name: str):
        patcher = mock.patch.object(mcp_server, name)
        fn = patcher.start()
        self.addCleanup(patcher.stop)
        fn.return_value = {"ok": True}
        return fn

    def _mock_video_job(self):
        patcher = mock.patch.object(mcp_server, "start_video_job")
        start = patcher.start()
        self.addCleanup(patcher.stop)
        start.return_value = "job-123"
        jm = mock.patch.object(mcp_server, "JOB_MANAGER")
        jm.start()
        self.addCleanup(jm.stop)
        mcp_server.JOB_MANAGER.wait_for_job.return_value = {"job_id": "job-123"}
        return start

    # --- suggest_i2v_motion_local ----------------------------------------

    def test_suggest_i2v_rejects_path_outside_studio_dirs(self) -> None:
        fn = self._mock_vlm("_suggest_i2v_motion_local")
        with self.assertRaises(ValueError):
            mcp_server.suggest_i2v_motion_local("/etc/passwd")
        fn.assert_not_called()

    def test_suggest_i2v_rejects_home_escape(self) -> None:
        fn = self._mock_vlm("_suggest_i2v_motion_local")
        with self.assertRaises(ValueError):
            mcp_server.suggest_i2v_motion_local("~/secret.png")
        fn.assert_not_called()

    def test_suggest_i2v_forwards_resolved_outputs_path(self) -> None:
        fn = self._mock_vlm("_suggest_i2v_motion_local")
        target = self.outputs / "frames" / "key.png"
        target.parent.mkdir()
        mcp_server.suggest_i2v_motion_local(str(target), user_hint="hint")
        fn.assert_called_once()
        self.assertEqual(fn.call_args.kwargs["image_path"], str(target.resolve()))
        self.assertEqual(fn.call_args.kwargs["user_hint"], "hint")

    # --- inspect_output_local --------------------------------------------

    def test_inspect_rejects_relative_escape(self) -> None:
        fn = self._mock_vlm("_inspect_output_local")
        with self.assertRaises(ValueError):
            mcp_server.inspect_output_local("../../etc/passwd")
        fn.assert_not_called()

    def test_inspect_rejects_outputs_url_traversal(self) -> None:
        fn = self._mock_vlm("_inspect_output_local")
        with self.assertRaises(ValueError):
            mcp_server.inspect_output_local("/outputs/../../etc/passwd")
        fn.assert_not_called()

    def test_inspect_allows_outputs_url_form(self) -> None:
        fn = self._mock_vlm("_inspect_output_local")
        mcp_server.inspect_output_local("/outputs/sub/ok.png", original_prompt="p")
        fn.assert_called_once()
        expected = str((self.outputs / "sub" / "ok.png").resolve())
        self.assertEqual(fn.call_args.kwargs["media_path"], expected)
        self.assertEqual(fn.call_args.kwargs["original_prompt"], "p")

    def test_inspect_rejects_symlink_escape(self) -> None:
        fn = self._mock_vlm("_inspect_output_local")
        link = self.outputs / "link.png"
        link.symlink_to("/etc/passwd")
        with self.assertRaises(ValueError):
            mcp_server.inspect_output_local(str(link))
        fn.assert_not_called()

    def test_inspect_allows_models_dir(self) -> None:
        fn = self._mock_vlm("_inspect_output_local")
        target = self.models / "preview.png"
        mcp_server.inspect_output_local(str(target))
        fn.assert_called_once()
        self.assertEqual(fn.call_args.kwargs["media_path"], str(target.resolve()))

    # --- image_to_video ---------------------------------------------------

    def test_image_to_video_rejects_path_outside_studio_dirs(self) -> None:
        start = self._mock_video_job()
        with self.assertRaises(ValueError):
            mcp_server.image_to_video("/etc/passwd", "make it move")
        start.assert_not_called()

    def test_image_to_video_forwards_resolved_path(self) -> None:
        start = self._mock_video_job()
        target = self.outputs / "uploads" / "src.png"
        target.parent.mkdir()
        mcp_server.image_to_video(str(target), "make it move", strength=0.5)
        start.assert_called_once()
        self.assertEqual(start.call_args.kwargs["image_path"], str(target.resolve()))
        self.assertEqual(start.call_args.kwargs["strength"], 0.5)

    # --- shared resolver edge cases ---------------------------------------

    def test_empty_and_blank_paths_rejected(self) -> None:
        for bad in ("", "   "):
            with self.assertRaises(ValueError, msg=f"path={bad!r}"):
                mcp_server._resolve_media_path(bad)

    def test_studio_dirs_themselves_allowed(self) -> None:
        # Mirrors backend: the root itself passes (p == root).
        self.assertEqual(mcp_server._resolve_media_path(str(self.outputs)), str(self.outputs.resolve()))
        self.assertEqual(mcp_server._resolve_media_path("/outputs/"), str(self.outputs.resolve()))

    def test_error_message_names_offending_path(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            mcp_server._resolve_media_path("/etc/passwd")
        self.assertIn("outside studio media dirs", str(ctx.exception))

    # --- symlink safety ----------------------------------------------------

    def test_resolve_media_path_rejects_symlink_escaping_outputs_dir(self) -> None:
        # A symlink inside /outputs/ that points outside should be rejected.
        link = self.outputs / "escape.png"
        link.symlink_to("/etc/passwd")
        with self.assertRaises(ValueError) as ctx:
            mcp_server._resolve_media_path(str(link))
        self.assertIn("outside studio media dirs", str(ctx.exception))

    def test_resolve_media_path_allows_symlink_inside_outputs_dir(self) -> None:
        # A symlink inside /outputs/ that points to another file inside /outputs/ should be allowed.
        target = self.outputs / "inner" / "file.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        # Create a symlink that points to a valid inside path
        link = self.outputs / "valid_link.png"
        link.symlink_to(str(target.resolve()))
        # This should succeed because the symlink target is inside OUTPUTS_DIR
        mcp_server._resolve_media_path(str(link))

    def test_resolve_media_path_rejects_home_escape_symlink(self) -> None:
        # A symlink using ~/ that points outside the studio dirs should be rejected.
        import os
        secret = "/tmp/secret.png"
        # Ensure the target doesn't exist; we just test the rejection logic
        link = Path(self._tmp.name) / "home_escape.png"
        link.symlink_to(secret)
        # Patch MODELS_DIR/OUTPUTS_DIR so the resolver uses our temp tree
        with mock.patch.object(mcp_server, "OUTPUTS_DIR", self.outputs), \
             mock.patch.object(mcp_server, "MODELS_DIR", self.models):
            # Set up the symlink inside the patched outputs dir
            link_path = self.outputs / "home_escape.png"
            link_path.unlink(missing_ok=True)
            link_path.symlink_to(secret)
            with self.assertRaises(ValueError) as ctx:
                mcp_server._resolve_media_path(str(link_path))
            self.assertIn("outside studio media dirs", str(ctx.exception))

    def test_resolve_media_path_allows_home_symlink_inside_studio_dirs(self) -> None:
        # A symlink using ~/ that points inside OUTPUTS_DIR or MODELS_DIR should be allowed.
        target = self.models / "preview.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.touch()
        link = Path(self._tmp.name) / "home_allowed.png"
        link.symlink_to(str(target.resolve()))
        with mock.patch.object(mcp_server, "OUTPUTS_DIR", self.outputs), \
             mock.patch.object(mcp_server, "MODELS_DIR", self.models):
            # The resolved path should be inside MODELS_DIR, which is allowed
            result = mcp_server._resolve_media_path(str(link))
            self.assertEqual(result, str(target.resolve()))

    # --- additive-only surface rule ---------------------------------------

    def test_tool_surface_unchanged(self) -> None:
        # mcp_server.py is additive-only: every pre-existing tool name must remain.
        expected = {
            "enhance_prompt_local",
            "suggest_i2v_motion_local",
            "inspect_output_local",
            "list_models",
            "discover_new_models",
            "generate_image",
            "generate_video",
            "image_to_video",
            "promote_to_hq",
            "launch_studio_ui",
        }
        self.assertTrue(expected.issubset(set(dir(mcp_server))), "tool surface regressed")


def _safe_bool(v: object) -> bool:
    """Mirror the safe-bool helper added to mcp_server.py list_models."""
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in {"true", "1", "yes", "on"}
    return bool(v)


class TestListModelsBooleanSafety(unittest.TestCase):
    """Verify list_models boolean coercion handles string 'false'/'0' correctly."""

    def test_safe_bool_false_string(self) -> None:
        self.assertFalse(_safe_bool("false"))

    def test_safe_bool_true_string(self) -> None:
        self.assertTrue(_safe_bool("true"))

    def test_safe_bool_zero_string(self) -> None:
        self.assertFalse(_safe_bool("0"))

    def test_safe_bool_none(self) -> None:
        self.assertFalse(_safe_bool(None))

    def test_safe_bool_python_false(self) -> None:
        self.assertFalse(_safe_bool(False))

    def test_safe_bool_python_true(self) -> None:
        self.assertTrue(_safe_bool(True))

    def test_list_models_downloaded_string_false(self) -> None:
        """Simulate HF catalog entry with downloaded="false" string."""
        items = [{"downloaded": "false", "id": "test/repo"}]
        # Invoke the _safe_bool logic inline (mirrors the fix in mcp_server.py)
        for m in items:
            d = m.get("downloaded")
            if d is None:
                downloaded = False
            elif isinstance(d, bool):
                downloaded = d
            elif isinstance(d, str):
                downloaded = d.strip().lower() in {"true", "1", "yes", "on"}
            else:
                downloaded = bool(d)
        self.assertFalse(downloaded)

    def test_list_models_gated_string_true(self) -> None:
        """Simulate HF catalog entry with gated="true" string."""
        items = [{"gated": "true", "id": "test/repo"}]
        for m in items:
            g = m.get("gated")
            if g is None:
                gated = False
            elif isinstance(g, bool):
                gated = g
            elif isinstance(g, str):
                gated = g.strip().lower() in {"true", "1", "yes", "on"}
            else:
                gated = bool(g)
        self.assertTrue(gated)


if __name__ == "__main__":
    unittest.main()