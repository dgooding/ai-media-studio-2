"""Hermetic regression tests for MCP list_models KeyError safety (solo bank item).

`mcp_server.list_models` projects scan_hf_cache() items through direct dict access.
Custom models.json entries (user-added, only est_ram_gb/unfiltered backfilled by
load_catalog) can lack name/category/role/family/engine/gated/supports_audio, which
must not crash the tool with a KeyError. All tests are hermetic: scan_hf_cache,
get_omlx_status and get_memory_telemetry are mocked; no network, disk scan, or
oMLX probe happens.
"""

from __future__ import annotations

import unittest
from unittest import mock

import mcp_server


FULL_ITEM = {
    "id": "dgrauet/ltx-2.3-mlx-q8",
    "name": "LTX-2.3 MLX (int8)",
    "category": "video_audio",
    "role": "checkpoint",
    "family": "ltx-2.3",
    "engine": "ltx-2-mlx",
    "downloaded": True,
    "status_label": "Already Downloaded",
    "disk_size_human": "12.3 GB",
    "gated": False,
    "unfiltered": False,
    "supports_audio": True,
    "est_ram_gb": 24.0,
    "hw_fit": "fit",
    "hw_badge": "64GB fit",
    "hw_note": "ok",
    "auto_discovered": False,
}


class McpListModelsSafetyTest(unittest.TestCase):
    def setUp(self) -> None:
        # Hermetic: never probe oMLX or read real memory telemetry.
        p_status = mock.patch.object(mcp_server, "get_omlx_status", return_value={"online": True})
        p_mem = mock.patch.object(mcp_server, "get_memory_telemetry", return_value={"ram_gb": 64})
        p_status.start()
        p_mem.start()
        self.addCleanup(p_status.stop)
        self.addCleanup(p_mem.stop)

    def _scan(self, items):
        patcher = mock.patch.object(mcp_server, "scan_hf_cache", return_value=list(items))
        patcher.start()
        self.addCleanup(patcher.stop)

    # --- KeyError safety ---------------------------------------------------

    def test_id_only_item_gets_safe_defaults(self) -> None:
        # A custom models.json entry with nothing but an id must not raise KeyError.
        self._scan([{"id": "me/custom-model"}])
        result = mcp_server.list_models()
        self.assertEqual(len(result["models"]), 1)
        model = result["models"][0]
        self.assertEqual(model["id"], "me/custom-model")
        self.assertEqual(model["name"], "me/custom-model")  # name falls back to id
        self.assertEqual(model["category"], "unknown")
        self.assertEqual(model["role"], "checkpoint")
        self.assertEqual(model["family"], "unknown")
        self.assertEqual(model["engine"], "unknown")
        self.assertIs(model["downloaded"], False)
        self.assertEqual(model["status_label"], "Unknown")
        self.assertEqual(model["disk_size_human"], "0 B")
        self.assertIs(model["gated"], False)
        self.assertIs(model["unfiltered"], False)
        self.assertIs(model["supports_audio"], False)
        self.assertIsNone(model["est_ram_gb"])
        self.assertIs(model["auto_discovered"], False)

    def test_empty_item_does_not_raise(self) -> None:
        self._scan([{}])
        result = mcp_server.list_models()
        self.assertEqual(result["models"][0]["id"], "")
        self.assertEqual(result["models"][0]["name"], "")

    def test_none_values_do_not_raise(self) -> None:
        # Explicit None (e.g. hand-edited JSON null) must fall back to defaults,
        # not crash or leak nulls into the MCP response.
        self._scan([{"id": "x/y", "name": None, "category": None, "supports_audio": None}])
        model = mcp_server.list_models()["models"][0]
        self.assertEqual(model["name"], "x/y")
        self.assertEqual(model["category"], "unknown")
        self.assertIs(model["supports_audio"], False)

    def test_full_item_passes_through_unchanged(self) -> None:
        self._scan([dict(FULL_ITEM)])
        model = mcp_server.list_models()["models"][0]
        for key, value in FULL_ITEM.items():
            self.assertEqual(model[key], value, msg=f"key={key}")

    def test_memory_telemetry_included(self) -> None:
        self._scan([])
        result = mcp_server.list_models()
        self.assertEqual(result["memory"], {"ram_gb": 64})
        self.assertEqual(result["models"], [])

    # --- category filtering still works on partial entries ------------------

    def test_recommended_filter(self) -> None:
        self._scan(
            [
                {"id": "a/a", "recommended": True},
                {"id": "b/b", "recommended": False},
                {"id": "c/c"},  # missing key -> filtered out, no crash
            ]
        )
        ids = [m["id"] for m in mcp_server.list_models(category="recommended")["models"]]
        self.assertEqual(ids, ["a/a"])

    def test_category_and_role_filter_on_partial_entries(self) -> None:
        self._scan(
            [
                {"id": "a/a", "category": "video"},
                {"id": "b/b", "role": "lora"},
                {"id": "c/c"},
            ]
        )
        by_cat = [m["id"] for m in mcp_server.list_models(category="video")["models"]]
        by_role = [m["id"] for m in mcp_server.list_models(category="lora")["models"]]
        self.assertEqual(by_cat, ["a/a"])
        self.assertEqual(by_role, ["b/b"])

    def test_all_and_case_insensitive_category(self) -> None:
        self._scan([{"id": "a/a", "category": "video"}])
        self.assertEqual(len(mcp_server.list_models(category="all")["models"]), 1)
        self.assertEqual(len(mcp_server.list_models(category=" VIDEO ")["models"]), 1)

    # --- additive-only surface rule -----------------------------------------

    def test_list_models_signature_unchanged(self) -> None:
        # mcp_server.py is additive-only: list_models keeps its single optional arg.
        import inspect

        sig = inspect.signature(mcp_server.list_models)
        self.assertEqual(list(sig.parameters), ["category"])
        self.assertEqual(sig.parameters["category"].default, "all")


if __name__ == "__main__":
    unittest.main()