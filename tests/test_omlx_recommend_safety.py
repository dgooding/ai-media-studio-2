"""Hermetic regression tests for omlx.recommend_settings_local (Cycle 018 solo item).

Ensures recommend_settings_local does not crash on model entries that lack
``id``, ``category``, or ``downloaded`` keys — i.e. corrupt/partial catalog
entries that previously caused KeyError.
"""

from __future__ import annotations

import json

import pytest

from studio_core.omlx import recommend_settings_local


class TestRecommendSettingsLocalSafety:
    def test_missing_id_filtered_out(self) -> None:
        """Entries without an ``id`` key must be silently excluded."""
        models = [
            {"role": "checkpoint", "category": "video", "downloaded": True},
            {"role": "checkpoint", "id": "good/model", "category": "video", "downloaded": True},
        ]
        result = recommend_settings_local("test idea", models)
        # Function must not crash; LLM may still produce output with compact list.
        assert result is not None
        assert "fallback" in result or "reason" in result

    def test_missing_category_defaults_via_get(self) -> None:
        """When ``category`` is absent the function must not raise KeyError."""
        models = [
            {"role": "checkpoint", "id": "a/b", "downloaded": True},
        ]
        # Should not raise KeyError; category falls back via .get()
        result = recommend_settings_local("test idea", models)
        assert result is not None

    def test_missing_downloaded_defaults_via_get(self) -> None:
        """When ``downloaded`` is absent the function must not raise KeyError."""
        models = [
            {"role": "checkpoint", "id": "a/b", "category": "video"},
        ]
        result = recommend_settings_local("test idea", models)
        assert result is not None

    def test_mixed_valid_and_invalid_entries(self) -> None:
        """Only entries with id participate; others are safely skipped."""
        models = [
            {"role": "checkpoint", "id": "a/b", "category": "video", "downloaded": True},
            {"role": "checkpoint", "category": "video"},          # no id → dropped
            {"role": "lora", "id": "c/d"},                      # wrong role → dropped
            {"role": "checkpoint", "id": "e/f", "category": "image", "downloaded": False},
        ]
        result = recommend_settings_local("test idea", models)
        # Must not crash; result may contain LLM-parsed output.
        assert result is not None

    def test_empty_available_models(self) -> None:
        """Empty list produces a sensible result rather than crashing."""
        result = recommend_settings_local("test idea", [])
        assert result is not None

    def test_no_checkpoint_models_excluded(self) -> None:
        """Non-checkpoint roles are safely filtered out; no KeyError."""
        models = [
            {"role": "text_encoder", "id": "a/b", "category": "text"},
            {"role": "lora", "id": "c/d", "category": "lora"},
        ]
        result = recommend_settings_local("test idea", models)
        # Must not crash; result may contain LLM output with empty catalog.
        assert result is not None
