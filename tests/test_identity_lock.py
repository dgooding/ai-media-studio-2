"""Identity-lock & multi-angle shot pipeline regression tests."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import backend
from studio_core import omlx, runner


class TestCameraAngleDeltaPrompt(unittest.TestCase):
    def test_strip_legacy_boilerplate_and_summary(self) -> None:
        summary = "A slender pale alien woman wearing a white gown and gold jewelry"
        bloated = (
            f"{omlx.IDENTITY_LOCK_CLAUSE}{summary}. "
            "Rotate camera 45 degrees right to a front-right three-quarter view."
            f"{omlx.IDENTITY_LOCK_TAIL}"
        )
        out = omlx.camera_angle_delta_prompt(bloated, "3/4 TURN", subject_summary=summary)
        self.assertEqual(out, "Rotate camera 45 degrees right to a front-right three-quarter view.")
        self.assertNotIn("Same exact character", out)
        self.assertNotIn("no melting", out)
        self.assertNotIn("alien woman", out)

    def test_identity_locked_prompt_wrapper_does_not_inject_boilerplate(self) -> None:
        out = omlx.identity_locked_prompt(
            "Green alien queen with gold jewelry",
            "Side profile view",
        )
        self.assertEqual(out, "Side profile view")
        self.assertNotIn("Same exact character", out)
        self.assertNotIn("no melting", out)

    def test_sks_lora_cue_preserved_intact(self) -> None:
        cue = "<sks> front-right quarter view eye-level shot medium shot"
        out = omlx.camera_angle_delta_prompt(cue, "3/4 TURN", subject_summary="Alien queen")
        self.assertEqual(out, cue)

    def test_empty_after_strip_falls_back_to_shot_delta(self) -> None:
        summary = "Alien queen"
        only_boilerplate = f"{omlx.IDENTITY_LOCK_CLAUSE}{summary}.{omlx.IDENTITY_LOCK_TAIL}"
        out = omlx.camera_angle_delta_prompt(only_boilerplate, "PROFILE", subject_summary=summary)
        self.assertEqual(out, omlx.SCENE_ANGLE_DELTAS["PROFILE"])

    def test_fallback_beats_are_delta_only_with_angle_cues(self) -> None:
        res = omlx.plan_angles_from_photo_local(Path("/nonexistent/anchor.png"), "alien queen with white gown")
        for beat in res["beats"][1:]:
            self.assertNotIn("Same exact character", beat["prompt"])
            self.assertNotIn("no melting", beat["prompt"])
            self.assertNotIn("alien queen", beat["prompt"])
            self.assertTrue(beat["angle_cue"].startswith("<sks> "))


def _build(model: str, entry: dict, **kw):
    with patch.object(runner, "_ensure_model_available", return_value=entry), \
         patch.object(runner, "_resolve_model_arg", return_value=(model, entry)), \
         patch.object(runner, "_resolve_lora_arg", side_effect=lambda l: (l, None)), \
         patch.object(runner, "load_config", return_value={}):
        return runner.build_image_job_args(
            prompt=kw.pop("prompt", "Rotate camera 45 degrees right."),
            model=model,
            reference_images=kw.pop("reference_images", ["/tmp/anchor.png"]),
            **kw,
        )


class TestRunnerConditioningModes(unittest.TestCase):
    def test_base_flux2_auto_uses_mlxgen_image_flow_and_non_quantized_override(self) -> None:
        cmd, meta = _build(
            "darknight9121/FLUX.2-klein-base-9B-bucket-uncensored",
            {"family": "flux2", "unfiltered": True, "custom": True, "quantize": 8},
            draft_preview=False,
            steps=20,
            seed=424242,
            width=768,
            height=768,
            image_strength=0.65,
            guidance=0.0,
            i2i_mode="auto",
            quantize=0,
        )
        self.assertEqual(cmd[:2], [str(runner.MLXGEN_BIN), "generate"])
        self.assertIn("--image", cmd)
        self.assertNotIn("--images", cmd)
        self.assertNotIn("--i2i-mode", cmd)
        self.assertNotIn("--quantize", cmd)
        self.assertNotIn("--image-strength", cmd)
        self.assertEqual(cmd[cmd.index("--steps") + 1], "20")
        self.assertEqual(cmd[cmd.index("--guidance") + 1], "3.5")
        self.assertEqual(meta["i2i_mode"], "auto")
        self.assertIsNone(meta["quantize"])
        self.assertEqual(meta["seed"], 424242)

    def test_base_flux2_latent_mode_sends_image_strength(self) -> None:
        cmd, meta = _build(
            "darknight9121/FLUX.2-klein-base-9B-bucket-uncensored",
            {"family": "flux2", "unfiltered": True, "custom": True, "quantize": 8},
            draft_preview=False,
            steps=20,
            seed=424242,
            width=768,
            height=768,
            image_strength=0.65,
            guidance=4.0,
            i2i_mode="latent",
            quantize=8,
        )
        self.assertEqual(cmd[cmd.index("--i2i-mode") + 1], "latent")
        self.assertIn("--image", cmd)
        self.assertEqual(cmd[cmd.index("--image-strength") + 1], "0.65")
        self.assertEqual(cmd[cmd.index("--guidance") + 1], "4.0")
        self.assertEqual(cmd[cmd.index("--quantize") + 1], "8")
        self.assertEqual(meta["i2i_mode"], "latent")
        self.assertEqual(meta["image_strength"], 0.65)
        self.assertEqual(meta["quantize"], 8)

    def test_base_flux2_multi_ref_uses_multi_reference_images(self) -> None:
        cmd, meta = _build(
            "darknight9121/FLUX.2-klein-base-9B-bucket-uncensored",
            {"family": "flux2", "unfiltered": True, "custom": True, "quantize": 8},
            reference_images=["/tmp/anchor.png", "/tmp/loc.png"],
            draft_preview=False,
            steps=20,
            seed=424242,
            width=768,
            height=768,
        )
        self.assertEqual(cmd[cmd.index("--i2i-mode") + 1], "multi-reference")
        self.assertIn("--images", cmd)
        self.assertEqual(meta["i2i_mode"], "multi-reference")

    def test_distilled_flux2_clamps_guidance_to_one(self) -> None:
        cmd, meta = _build(
            "AbstractFramework/flux.2-klein-9b-8bit",
            {"family": "flux2"},
            draft_preview=False,
            steps=12,
            seed=1,
            width=768,
            height=768,
            guidance=3.5,
        )
        self.assertEqual(cmd[cmd.index("--guidance") + 1], "1.0")
        self.assertEqual(meta["guidance"], 1.0)

    def test_non_flux_refs_honor_requested_strength(self) -> None:
        cmd, meta = _build(
            "AbstractFramework/z-image-turbo-8bit",
            {"family": "z-image"},
            draft_preview=False,
            steps=12,
            seed=1,
            width=768,
            height=768,
            image_strength=0.9,
        )
        self.assertEqual(cmd[cmd.index("--image-strength") + 1], "0.9")
        self.assertEqual(meta["image_strength"], 0.9)

    def test_qwen_edit_2511_with_multi_angle_lora(self) -> None:
        lora_id = "fal/Qwen-Image-Edit-2511-Multiple-Angles-LoRA:qwen-image-edit-2511-multiple-angles-lora.safetensors"
        cmd, meta = _build(
            "AbstractFramework/qwen-image-edit-2511-8bit",
            {"family": "qwen", "default_guidance": 4.0},
            prompt="<sks> front-right quarter view eye-level shot medium shot",
            lora=lora_id,
            lora_scale=0.9,
            draft_preview=False,
            steps=20,
            seed=424242,
            width=768,
            height=768,
            image_strength=0.65,
            guidance=0.0,
        )
        self.assertIn("--image", cmd)
        self.assertNotIn("--image-strength", cmd)
        self.assertEqual(cmd[cmd.index("--guidance") + 1], "4.0")
        self.assertEqual(cmd[cmd.index("--lora-paths") + 1], lora_id)
        self.assertEqual(cmd[cmd.index("--lora-scales") + 1], "0.9")
        self.assertEqual(meta["image_strength"], 0.65)
        self.assertEqual(meta["guidance"], 4.0)


class TestSceneBeatImageEndpoint(unittest.TestCase):
    def test_strips_boilerplate_and_forwards_controls(self) -> None:
        client = TestClient(backend.app, base_url="http://127.0.0.1:7860")
        captured: dict = {}

        def _fake_start(**kwargs):
            captured.update(kwargs)
            return "job_test_123"

        with patch.object(backend, "_resolve_studio_media_path", return_value=Path("/tmp/anchor.png")), \
             patch.object(backend, "start_image_job", side_effect=_fake_start), \
             patch.object(backend, "_job_start_response", return_value={"job_id": "job_test_123"}):
            resp = client.post(
                "/api/scene/beat-image",
                json={
                    "prompt": (
                        f"{omlx.IDENTITY_LOCK_CLAUSE}Pale alien woman. "
                        "Rotate camera 90 degrees right to side profile."
                        f"{omlx.IDENTITY_LOCK_TAIL}"
                    ),
                    "model": "AbstractFramework/qwen-image-edit-2511-8bit",
                    "lora": "fal/Qwen-Image-Edit-2511-Multiple-Angles-LoRA:qwen-image-edit-2511-multiple-angles-lora.safetensors",
                    "lora_scale": 0.9,
                    "reference_images": ["/tmp/anchor.png"],
                    "draft_preview": False,
                    "width": 768,
                    "height": 768,
                    "steps": 20,
                    "seed": 424242,
                    "i2i_mode": "latent",
                    "quantize": 0,
                    "guidance": 4.0,
                    "image_strength": 0.65,
                    "subject_summary": "Pale alien woman",
                    "shot": "PROFILE",
                },
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(captured["prompt"], "Rotate camera 90 degrees right to side profile.")
        self.assertEqual(captured["i2i_mode"], "latent")
        self.assertEqual(captured["quantize"], 0)
        self.assertEqual(captured["guidance"], 4.0)
        self.assertEqual(captured["image_strength"], 0.65)
        self.assertEqual(captured["seed"], 424242)
        self.assertEqual(captured["lora_scale"], 0.9)
        self.assertIn("Multiple-Angles-LoRA", captured["lora"])


if __name__ == "__main__":
    unittest.main()
