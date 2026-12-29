"""Local oMLX vision-language model integration (prompt enhancement, vision motion, draft QA)."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx
from PIL import Image

from .config import OMLX_BIN, find_ffmpeg_bin, get_memory_telemetry, load_config
from .presets import get_preset

THINK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)

OMLX_LABEL = "com.omlx.server"
OMLX_PLIST = Path.home() / "Library" / "LaunchAgents" / f"{OMLX_LABEL}.plist"


def _launchd_target() -> str:
    return f"gui/{os.getuid()}/{OMLX_LABEL}"


def _wait_omlx(online: bool, timeout: float = 10.0) -> bool:
    """Poll the server until it is online (or offline) so RAM figures are truthful."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if bool(get_omlx_status(timeout=0.5).get("online")) is online:
            return True
        time.sleep(0.5)
    return False


def _omlx_server_alive(timeout: float = 0.8) -> bool:
    """True when the oMLX HTTP server process answers /health (model may be lazy-unloaded)."""
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            return client.get(f"{_root_url()}/health").status_code == 200
    except Exception:
        return False


def _wait_server_alive(timeout: float = 10.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _omlx_server_alive(timeout=0.5):
            return True
        time.sleep(0.5)
    return False


_restore_lock = threading.Lock()
_restore_timer: threading.Timer | None = None
_restore_gen = 0


def cancel_scheduled_omlx_restore() -> bool:
    """Cancel a pending background restore; True if one was waiting (oMLX still unloaded)."""
    global _restore_timer, _restore_gen
    with _restore_lock:
        _restore_gen += 1
        if _restore_timer is not None:
            _restore_timer.cancel()
            _restore_timer = None
            return True
    return False


def schedule_omlx_restore(method: str | None, delay: float = 4.0) -> None:
    """Restore oMLX off the job worker thread; debounce so back-to-back renders don't thrash it."""
    global _restore_timer, _restore_gen
    if method == "admin_api":
        return  # admin_api keeps the server running; the model reloads lazily on demand
    with _restore_lock:
        _restore_gen += 1
        gen = _restore_gen
        if _restore_timer is not None:
            _restore_timer.cancel()
        timer = threading.Timer(delay, _run_scheduled_restore, args=(method, gen))
        timer.daemon = True
        _restore_timer = timer
        timer.start()


def _run_scheduled_restore(method: str, gen: int) -> None:
    global _restore_timer
    with _restore_lock:
        if gen != _restore_gen:
            return  # superseded by a newer schedule/cancel; leave the newer handle intact
        _restore_timer = None
    try:
        restore_omlx_after_offload(method)
    except Exception:
        pass


def _strip_think(text: str) -> str:
    cleaned = THINK_RE.sub("", text or "")
    return cleaned.strip()


def _extract_json_block(text: str) -> dict[str, Any] | None:
    cleaned = _strip_think(text)
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    candidate = fenced.group(1) if fenced else cleaned
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(candidate[start : end + 1])
        except Exception:
            return None
    return None


def _base_url() -> str:
    cfg = load_config()
    raw = str(cfg.get("omlx_base_url", "http://127.0.0.1:8000/v1")).strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return "http://127.0.0.1:8000/v1"
    return raw


def _root_url() -> str:
    base = _base_url()
    return base[:-3] if base.endswith("/v1") else base


def get_omlx_status(timeout: float = 2.0) -> dict[str, Any]:
    """Detect local oMLX server, loaded model ID, and resident unified RAM footprint."""
    base = _base_url()
    root = _root_url()
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            resp = client.get(f"{base}/models")
            resp.raise_for_status()
            payload = resp.json()
            models = payload.get("data") or []
            first = models[0] if models else {}

            mem_gb = 0.0
            active_reqs = 0
            loaded_models: list[str] = []
            try:
                st_resp = client.get(f"{root}/api/status")
                if st_resp.status_code == 200:
                    st = st_resp.json()
                    mem_gb = round(float(st.get("model_memory_used") or 0) / (1024**3), 1)
                    active_reqs = int(st.get("active_requests") or 0)
                    loaded_models = list(st.get("loaded_models") or [])
            except Exception:
                pass

            cfg = load_config()
            preferred = str(cfg.get("omlx_model") or "").strip()
            available_ids = [m.get("id") for m in models if m.get("id")]
            if preferred and preferred in available_ids:
                model_id = preferred
            elif loaded_models:
                model_id = loaded_models[0]
            else:
                model_id = first.get("id")

            return {
                "online": bool(models) or bool(loaded_models),
                "base_url": base,
                "model_id": model_id,
                "model_type": first.get("model_type", "unknown"),
                "models": [m.get("id") for m in models if m.get("id")],
                "loaded_models": loaded_models,
                "model_memory_gb": mem_gb,
                "active_requests": active_reqs,
            }
    except Exception as exc:
        return {
            "online": False,
            "base_url": base,
            "model_id": None,
            "model_type": None,
            "models": [],
            "loaded_models": [],
            "model_memory_gb": 0.0,
            "active_requests": 0,
            "error": str(exc),
        }


def offload_omlx_if_needed(required_gb: float, force: bool = False, keep_small_llm: bool = True) -> dict[str, Any]:
    """Automatically free oMLX LLM unified memory when a render needs more headroom."""
    # A new render supersedes any pending background restore; remember it so this job
    # still restores oMLX when it finishes (the server may already be unloaded).
    had_pending_restore = cancel_scheduled_omlx_restore()
    cfg = load_config()
    status = get_omlx_status(timeout=1.5)
    ram_before = get_memory_telemetry()
    avail_gb = float(ram_before["available_gb"])
    mem_gb = float(status.get("model_memory_gb") or 0.0)

    if not status["online"] or mem_gb < 1.0:
        return {
            "offloaded": False,
            "needs_restore": had_pending_restore,
            "reason": "oMLX not holding significant RAM"
            + (" (already unloaded for previous render)" if had_pending_restore else ""),
            "available_gb": avail_gb,
        }

    small_max = float(cfg.get("small_llm_max_gb", 12.0))
    # A small uncensored LLM (~6 GB resident) is cheap enough to stay loaded next
    # to image/video renders; only big oMLX models (35B/95B) get force-offloaded.
    effective_force = force and mem_gb > small_max
    if not effective_force and avail_gb >= required_gb:
        reason = f"Sufficient free RAM ({avail_gb:.1f} GB >= {required_gb:.1f} GB)"
        if 1.0 <= mem_gb <= small_max:
            reason += f" · small LLM (~{mem_gb:.1f} GB) stays loaded"
        elif mem_gb > small_max:
            reason += f" · big LLM (~{mem_gb:.1f} GB) stays loaded"
        return {
            "offloaded": False,
            "needs_restore": had_pending_restore,
            "reason": reason,
            "available_gb": avail_gb,
        }

    # Never unload under a live request, even when forced: another client
    # (Antigravity / OpenCode) may be mid-generation on the same server.
    if int(status.get("active_requests") or 0) > 0:
        return {
            "offloaded": False,
            "needs_restore": had_pending_restore,
            "reason": "oMLX is currently serving an active request",
            "available_gb": avail_gb,
        }

    token = (cfg.get("omlx_admin_token") or os.environ.get("OMLX_API_KEY") or "").strip()
    root = _root_url()
    admin_error = ""
    admin_unloaded: list[str] = []
    admin_failed: list[str] = []
    kept: list[str] = []
    sizes: dict[str, float] = {}
    if token:
        headers = {"Authorization": f"Bearer {token}"}
        try:
            with httpx.Client(timeout=8.0, headers=headers, trust_env=False) as client:
                loaded = status.get("loaded_models") or ([status["model_id"]] if status.get("model_id") else [])
                # Keep small LLMs resident next to renders: unload only models
                # larger than small_max (big 35B/95B checkpoints).
                try:
                    models_resp = client.get(f"{root}/admin/api/models")
                    models_resp.raise_for_status()
                    sizes = {
                        m.get("id"): float(m.get("actual_size") or 0) / (1024**3)
                        for m in models_resp.json().get("models") or []
                        if m.get("id")
                    }
                except Exception:
                    sizes = {}
                for mid in loaded:
                    if keep_small_llm and sizes and sizes.get(mid, 0.0) <= small_max:
                        kept.append(mid)
                        continue
                    try:
                        r = client.post(f"{root}/admin/api/models/{quote(str(mid), safe='')}/unload")
                        r.raise_for_status()
                    except Exception as exc:
                        admin_failed.append(f"{mid}: {exc}")
                        continue
                    admin_unloaded.append(mid)
                if not admin_unloaded and (kept or not admin_failed):
                    reason = f"Kept small local LLM ({', '.join(kept)})"
                    if admin_failed:
                        reason += f" · unload failed: {'; '.join(admin_failed)}"
                    return {
                        "offloaded": False,
                        "needs_restore": had_pending_restore,
                        "available_gb": avail_gb,
                        "reason": reason,
                    }
                if not admin_unloaded and admin_failed:
                    # Every admin unload failed and nothing was kept: surface the error
                    # and fall through to the launchctl bootout / `omlx stop` fallback.
                    admin_error = "; ".join(admin_failed)
                if admin_unloaded:
                    try:
                        client.post(f"{root}/admin/api/hot-cache/clear")
                    except Exception as exc:
                        admin_failed.append(f"hot-cache clear: {exc}")
        except Exception as exc:
            admin_error = str(exc)

    # If at least one model already unloaded via the admin API, never fall through
    # to launchctl bootout / `omlx stop`: that would hard-restart the shared server.
    if admin_unloaded:
        time.sleep(0.6)
        try:
            ram_after = get_memory_telemetry()
            avail_after = ram_after["available_gb"]
        except Exception:
            avail_after = avail_gb
        freed_gb = round(sum(sizes.get(mid, 0.0) for mid in admin_unloaded), 1) if sizes else mem_gb
        reason = f"Unloaded oMLX LLM (~{freed_gb:.1f} GB) via admin API"
        if kept:
            reason += f" · kept small LLM: {', '.join(kept)}"
        if admin_failed:
            reason += f" · partial errors: {'; '.join(admin_failed)}"
        elif admin_error:
            reason += f" · {admin_error}"
        return {
            "offloaded": True,
            "method": "admin_api",
            "freed_gb": freed_gb,
            "available_gb": avail_after,
            "reason": reason,
        }

    # `omlx stop` refuses for a custom LaunchAgent, and KeepAlive would restart it
    # anyway. bootout unloads the agent so the RAM actually stays free until restore.
    if OMLX_PLIST.exists():
        try:
            res = subprocess.run(
                ["launchctl", "bootout", _launchd_target()],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if res.returncode == 0 and _wait_omlx(online=False):
                time.sleep(1.5)  # let the kernel return the pages before reporting free RAM
                ram_after = get_memory_telemetry()
                return {
                    "offloaded": True,
                    "method": "launchd_bootout",
                    "freed_gb": mem_gb,
                    "available_gb": ram_after["available_gb"],
                    "reason": f"Unloaded oMLX LaunchAgent to free ~{mem_gb:.1f} GB unified RAM",
                }
            admin_error = f"launchctl bootout rc={res.returncode}: {(res.stderr or res.stdout).strip()}"
        except Exception as exc:
            admin_error = f"launchctl bootout failed: {exc}"

    if OMLX_BIN.exists():
        res = subprocess.run([str(OMLX_BIN), "stop", "--timeout", "15"], capture_output=True, text=True, timeout=20)
        if res.returncode == 0:
            time.sleep(1.0)
            ram_after = get_memory_telemetry()
            return {
                "offloaded": True,
                "method": "cli_stop",
                "freed_gb": mem_gb,
                "available_gb": ram_after["available_gb"],
                "reason": f"Stopped oMLX server to free ~{mem_gb:.1f} GB unified RAM",
            }
        return {
            "offloaded": False,
            "needs_restore": had_pending_restore,
            "reason": f"omlx stop returned {res.returncode}: {(res.stderr or res.stdout).strip()}"
            + (f" | {admin_error}" if admin_error else ""),
            "available_gb": avail_gb,
        }

    return {
        "offloaded": False,
        "needs_restore": had_pending_restore,
        "reason": "No oMLX LaunchAgent, CLI or admin token available"
        + (f" | {admin_error}" if admin_error else ""),
        "available_gb": avail_gb,
    }


def restore_omlx_after_offload(method: str | None) -> dict[str, Any]:
    """Restore managed oMLX server after a heavy render exits (method-agnostic, idempotent)."""
    if method == "admin_api":
        # Admin-API unload leaves the server process up; oMLX reloads the model on the next request.
        if _omlx_server_alive(timeout=0.8):
            return {"restored": True, "method": "admin_api_lazy"}
        # Server is actually down: fall through to the launchd/CLI recovery paths below.
    if _omlx_server_alive(timeout=0.8):
        return {"restored": True, "method": "already_online"}
    if OMLX_PLIST.exists():
        # bootstrap can race the bootout teardown (rc=5); retry until the job is live.
        rc = 0
        for attempt in range(6):
            loaded = subprocess.run(
                ["launchctl", "print", _launchd_target()], capture_output=True, timeout=10
            ).returncode == 0
            if not loaded:
                res = subprocess.run(
                    ["launchctl", "bootstrap", f"gui/{os.getuid()}", str(OMLX_PLIST)],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                rc = res.returncode
            elif attempt == 0:
                # Job is loaded but the process is not answering: force a clean restart.
                subprocess.run(
                    ["launchctl", "kickstart", "-k", _launchd_target()],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
            if _wait_server_alive(timeout=10.0):
                return {
                    "restored": True,
                    "method": "launchd_bootstrap" if not loaded else "launchd_kickstart",
                    "rc": rc,
                }
            time.sleep(1.0)
        return {"restored": False, "method": "launchd_bootstrap", "rc": rc}
    if OMLX_BIN.exists():
        res = subprocess.run([str(OMLX_BIN), "start", "--no-wait"], capture_output=True, text=True, timeout=15)
        if res.returncode == 0:
            _wait_server_alive(timeout=10.0)
        return {"restored": res.returncode == 0, "method": "cli_start"}
    return {"restored": False, "method": method or "lazy"}


def _image_to_data_url(image_path: Path, max_dim: int = 1024) -> str:
    with Image.open(image_path) as img:
        rgb = img.convert("RGB")
        rgb.thumbnail((max_dim, max_dim))
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=88)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"


def _extract_video_frame(video_path: Path) -> Path | None:
    try:
        ffmpeg_bin = find_ffmpeg_bin()
    except Exception:
        return None
    tmp = Path(tempfile.mkdtemp(prefix="studio_vlm_")) / "frame.jpg"
    cmd = [
        ffmpeg_bin,
        "-y",
        "-ss",
        "0.5",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(tmp),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    if res.returncode == 0 and tmp.exists():
        return tmp
    # Fallback to frame 0 if clip < 0.5s
    cmd_first = [ffmpeg_bin, "-y", "-i", str(video_path), "-frames:v", "1", "-q:v", "2", str(tmp)]
    res2 = subprocess.run(cmd_first, capture_output=True, text=True, timeout=15)
    if res2.returncode == 0 and tmp.exists():
        return tmp
    shutil.rmtree(tmp.parent, ignore_errors=True)
    return None


def _chat_completion(
    messages: list[dict[str, Any]],
    *,
    max_tokens: int = 1000,
    temperature: float = 0.5,
    timeout: float = 60.0,
    enable_thinking: bool = False,
) -> tuple[str, str]:
    status = get_omlx_status(timeout=2.0)
    if not status["online"] or not status["model_id"]:
        raise RuntimeError("Local oMLX server is offline or has no model loaded.")
    model_id = status["model_id"]
    base = status["base_url"]
    with httpx.Client(timeout=timeout, trust_env=False) as client:
        resp = client.post(
            f"{base}/chat/completions",
            json={
                "model": model_id,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "chat_template_kwargs": {"enable_thinking": enable_thinking},
            },
        )
        resp.raise_for_status()
        data = resp.json()
        choice = data["choices"][0]
        msg = choice["message"]
        raw = msg.get("content") or ""
        reason = choice.get("finish_reason")
        if reason == "length":
            # Truncated: the visible answer is incomplete (Qwen burns budget on
            # reasoning_content first), so callers must not treat it as a result.
            raise RuntimeError(f"local model hit max_tokens={max_tokens} before finishing")
        return _strip_think(raw), model_id


def enhance_prompt_local(
    raw_prompt: str,
    media_type: str = "image",
    sync_audio: bool = False,
    style_hint: str = "",
    preset_id: str = "auto",
) -> dict[str, Any]:
    """Expand a rough user prompt using the local oMLX LLM and a cinematography preset, with offline template fallback."""
    raw_prompt = (raw_prompt or "").strip()
    if not raw_prompt:
        return {"enhanced_prompt": "", "original_prompt": "", "fallback": True, "reason": "Empty prompt"}

    mt = media_type.lower().strip()
    preset = get_preset(preset_id, mt)
    directive = preset["directive"]

    if mt in ("video", "t2v"):
        system_msg = (
            "You are a film director and prompt architect for LTX-2.3 and Wan 2.2 local video diffusion. "
            "Rewrite the user's idea into ONE single flowing paragraph of 4 to 7 present-tense sentences (roughly 55-95 words), "
            "with NO line breaks, NO bullet points, NO buzzwords like '8k' or 'masterpiece'. "
            "Include shot scale, concrete directional lighting, chronological physical action, exact camera movement verbs "
            "(such as 'pushes in', 'pulls back', 'circles around', 'tracks', or 'locked-off static frame'), and describe the ending frame state. "
            f"Directed style preset ({preset['name']}): {directive} "
            + (
                "Because synchronized 48kHz audio is enabled, weave explicit environmental soundscapes, foley, or a short quoted spoken line naturally into the paragraph. "
                if sync_audio
                else "Keep the description strictly visual with zero audio references. "
            )
            + "Output ONLY the final prompt paragraph, no preamble or quotes wrapping the paragraph."
        )
    elif mt == "i2v":
        system_msg = (
            "You are a motion director for Image-to-Video AI generation (LTX-2.3 / Wan 2.2). "
            "Rewrite the user's idea into ONE concise, present-tense paragraph (3 to 6 sentences) starting from the keyframe, "
            "preserving subject identity while choreographing physical motion, secondary atmospheric movement, camera trajectory, and ending state. "
            f"Directed style preset ({preset['name']}): {directive} "
            + (
                "Include rich synchronized 48kHz ambient audio & foley cues naturally inside the paragraph. "
                if sync_audio
                else "Focus strictly on visual motion with zero audio references. "
            )
            + "Output ONLY the final motion prompt paragraph, no preamble."
        )
    else:
        anti_ai_guard = (
            "Keep the tone strictly unedited, documentary, and candid — do NOT add 'cinematic', 'dramatic', "
            "'glowing', 'ethereal', 'flawless', 'symmetrical', 'glossy', or airbrushed beauty language; "
            "include natural imperfections, ambient lighting falloff, and lived-in realism. "
            if preset.get("id") == "img_true_camera"
            else ""
        )
        system_msg = (
            "You are an art director and cinematographer for local MLX image models (Z-Image Turbo / FLUX / Qwen Image). "
            "Rewrite the user's rough idea into ONE vivid, cohesive paragraph leading with camera/lens setup, subject & action, "
            "environment, lighting architecture, surface micro-textures, and color/film stock. "
            "Never use vague buzzwords like '8k', 'masterpiece', 'hyperrealistic', or 'unreal engine'. "
            f"{anti_ai_guard}"
            f"Directed style preset ({preset['name']}): {directive} "
            "Output ONLY the final prompt paragraph, no preamble, no bullet lists."
        )

    user_msg = raw_prompt if not style_hint else f"Idea: {raw_prompt}\nExtra direction: {style_hint}"

    try:
        enhanced, model_id = _chat_completion(
            [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            max_tokens=900,
            temperature=0.6,
        )
        if not enhanced:
            fb_text = preset["fallback_template"].format(prompt=raw_prompt)
            return {
                "enhanced_prompt": fb_text,
                "original_prompt": raw_prompt,
                "preset_id": preset["id"],
                "preset_name": preset["name"],
                "fallback": True,
                "model_id": model_id,
                "reason": "Empty model response",
            }
        return {
            "enhanced_prompt": enhanced,
            "original_prompt": raw_prompt,
            "preset_id": preset["id"],
            "preset_name": preset["name"],
            "fallback": False,
            "model_id": model_id,
            "media_type": mt,
            "sync_audio": sync_audio,
        }
    except Exception as exc:
        fb_text = preset["fallback_template"].format(prompt=raw_prompt)
        return {
            "enhanced_prompt": fb_text,
            "original_prompt": raw_prompt,
            "preset_id": preset["id"],
            "preset_name": preset["name"],
            "fallback": True,
            "model_id": None,
            "reason": str(exc),
        }


def suggest_i2v_motion_local(
    image_path: str | Path,
    user_hint: str = "",
    sync_audio: bool = True,
) -> dict[str, Any]:
    """Use the local oMLX vision LLM (VLM) to inspect a keyframe and write an I2V motion+audio prompt."""
    path = Path(image_path).expanduser().resolve()
    if not path.exists():
        return {"motion_prompt": user_hint or "Subtle cinematic camera push-in with natural ambient motion.", "fallback": True, "reason": "Image not found"}

    try:
        data_url = _image_to_data_url(path)
        audio_clause = (
            "Include matching 48kHz ambient sound and foley cues (e.g. wind, rain, mechanical ticks, room tone)."
            if sync_audio
            else "Focus strictly on visual motion."
        )
        instruction = (
            "Inspect this starting keyframe image carefully. Write ONE cohesive Image-to-Video prompt (2-4 sentences) "
            "describing plausible physics-accurate subject motion, secondary atmospheric movement (steam, rain, light flicker, "
            "fabric, reflections), and a smooth camera trajectory that respects the image composition. "
            f"{audio_clause} Output ONLY the prompt text."
        )
        if user_hint.strip():
            instruction += f"\nUser motion preference: {user_hint.strip()}"

        motion_prompt, model_id = _chat_completion(
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": instruction},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            max_tokens=900,
            temperature=0.5,
        )
        return {
            "motion_prompt": motion_prompt or user_hint,
            "fallback": not bool(motion_prompt),
            "model_id": model_id,
        }
    except Exception as exc:
        fallback_prompt = (
            user_hint.strip()
            or "Gentle cinematic dolly-in while fine atmospheric elements shift naturally and lighting shimmers across surfaces."
        )
        return {
            "motion_prompt": fallback_prompt,
            "fallback": True,
            "model_id": None,
            "reason": str(exc),
        }


def inspect_output_local(media_path: str | Path, original_prompt: str = "") -> dict[str, Any]:
    """Use the local oMLX vision LLM (VLM) to inspect a generated image or video frame for quality & prompt adherence."""
    path = Path(media_path).expanduser().resolve()
    if not path.exists():
        return {"error": f"Media file not found: {path}", "fallback": True}

    extracted_frame: Path | None = None
    try:
        if path.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}:
            extracted_frame = _extract_video_frame(path)
            if not extracted_frame:
                return {"error": "Could not extract video frame with ffmpeg", "fallback": True}
            img_for_vlm = extracted_frame
        else:
            img_for_vlm = path

        data_url = _image_to_data_url(img_for_vlm)
        prompt_text = (
            "Evaluate this generated media frame against the target prompt. Return ONLY valid JSON with keys: "
            '"score_1_to_10" (integer), "strengths" (short string), "issues" (short string), '
            '"refined_prompt" (improved prompt fixing any flaws or preserving strengths), and '
            '"recommend_promote_hq" (boolean: true if composition is strong enough to promote to full HD/HQ).'
            f"\nTarget prompt: {original_prompt or 'N/A'}"
        )
        raw, model_id = _chat_completion(
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt_text},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            max_tokens=1200,
            temperature=0.3,
        )
        parsed = _extract_json_block(raw)
        if parsed:
            parsed["model_id"] = model_id
            parsed["fallback"] = False
            return parsed
        return {
            "score_1_to_10": 7,
            "strengths": raw[:300],
            "issues": "Structured JSON unavailable; raw critique returned.",
            "refined_prompt": original_prompt,
            "recommend_promote_hq": True,
            "model_id": model_id,
            "fallback": False,
        }
    except Exception as exc:
        return {
            "score_1_to_10": None,
            "strengths": "",
            "issues": f"Local vision LLM unavailable: {exc}",
            "refined_prompt": original_prompt,
            "recommend_promote_hq": False,
            "fallback": True,
        }
    finally:
        if extracted_frame and extracted_frame.exists():
            try:
                extracted_frame.unlink()
                extracted_frame.parent.rmdir()
            except OSError:
                pass


def recommend_settings_local(idea: str, available_models: list[dict[str, Any]]) -> dict[str, Any]:
    """Ask the local LLM to suggest the optimal local model, mode, and parameters from the catalog."""
    compact = [
        {
            "id": m.get("id") or "",
            "category": m.get("category") or "unknown",
            "downloaded": m.get("downloaded", False),
            "supports_audio": m.get("supports_audio", False),
        }
        for m in available_models
        if m.get("role") == "checkpoint" and m.get("id")
    ]
    prompt = (
        "Given the user's creative idea and the local model catalog below, choose the best checkpoint "
        "(strongly prefer downloaded=true when suitable). Return ONLY JSON with keys: "
        '"model_id", "media_type" ("image"|"video"|"i2v"), "sync_audio" (bool), "reason" (1 sentence).\n'
        f"Idea: {idea}\nCatalog: {json.dumps(compact)}"
    )
    try:
        raw, model_id = _chat_completion([{"role": "user", "content": prompt}], max_tokens=260, temperature=0.2)
        parsed = _extract_json_block(raw)
        if parsed:
            parsed["model_id_llm"] = model_id
            parsed["fallback"] = False
            return parsed
    except Exception as exc:
        return {"fallback": True, "reason": str(exc)}
    return {"fallback": True, "reason": "Could not parse recommendation JSON"}


_VALID_ENHANCE_PRESETS = {
    "ultra_10000x",
    "portrait_studio",
    "cinematic_hdr",
    "restore_old",
    "landscape_crisp",
}


def diagnose_photo_local(image_path: str | Path, preset: str = "ultra_10000x") -> dict[str, Any]:
    """Use the local oMLX vision LLM (VLM) to diagnose photo quality and build a faithful restoration prompt."""
    path = Path(image_path).expanduser().resolve()
    fallback_prompt = (
        "Ultra-sharp high-resolution photograph faithfully preserving the exact subject, "
        "composition, lighting, and natural colors, with crisp fine surface textures, "
        "clean edges, and natural photographic depth."
    )
    safe_preset = preset if preset in _VALID_ENHANCE_PRESETS else "ultra_10000x"
    if not path.is_file():
        return {
            "diagnosis": "Source file not found; using balanced optical + detail restoration defaults.",
            "enhancement_prompt": fallback_prompt,
            "recommended_preset": safe_preset,
            "fallback": True,
            "model_id": None,
        }

    try:
        data_url = _image_to_data_url(path, max_dim=1024)
        prompt_text = (
            "Inspect this photograph as a master digital imaging & restoration technician. "
            "Return ONLY valid JSON with exact keys: "
            '"diagnosis" (1 to 2 concise sentences pinpointing optical flaws such as soft focus, '
            'noise, flat dynamic range, low resolution, or muted color), '
            '"enhancement_prompt" (ONE faithful photographic paragraph describing the exact subject, '
            'textures, lighting, materials, and fine details to restore and sharpen WITHOUT altering '
            'identity, pose, colors, or inventing new objects), and '
            '"recommended_preset" (exactly one of: "ultra_10000x", "portrait_studio", '
            '"cinematic_hdr", "restore_old", "landscape_crisp").'
        )
        raw, model_id = _chat_completion(
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt_text},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            max_tokens=700,
            temperature=0.3,
        )
        parsed = _extract_json_block(raw)
        if parsed:
            rec_preset = str(parsed.get("recommended_preset") or safe_preset).strip()
            if rec_preset not in _VALID_ENHANCE_PRESETS:
                rec_preset = safe_preset
            return {
                "diagnosis": str(parsed.get("diagnosis") or "Optical detail and dynamic range restoration ready.").strip(),
                "enhancement_prompt": str(parsed.get("enhancement_prompt") or fallback_prompt).strip(),
                "recommended_preset": rec_preset,
                "fallback": False,
                "model_id": model_id,
            }
        cleaned = (raw or "").strip()
        return {
            "diagnosis": cleaned[:260] if cleaned else "Photo analyzed for crisp local detail enhancement.",
            "enhancement_prompt": fallback_prompt,
            "recommended_preset": safe_preset,
            "fallback": True,
            "model_id": model_id,
        }
    except Exception as exc:
        return {
            "diagnosis": f"Local vision LLM offline ({exc}); applying balanced restoration guidance.",
            "enhancement_prompt": fallback_prompt,
            "recommended_preset": safe_preset,
            "fallback": True,
            "model_id": None,
        }


SCENE_PRESETS: dict[str, list[dict[str, Any]]] = {
    "arc": [
        {
            "shot": "WIDE",
            "binding": "replace",
            "strength": 0.95,
            "frame_tpl": "Wide establishing shot, full body and environment clearly visible, {brief}",
            "relay": "Slow cinematic push-in across the scene establishing subject and space",
        },
        {
            "shot": "MEDIUM",
            "binding": "guide",
            "strength": 0.75,
            "frame_tpl": "Medium tracking shot, same subject, outfit, and lighting in dynamic mid-action pose, {brief}",
            "relay": "Smooth dolly arc left following subject motion continuously",
        },
        {
            "shot": "CLOSE-UP",
            "binding": "guide",
            "strength": 0.90,
            "frame_tpl": "Dramatic close-up portrait, exact same face, styling, and rim lighting, shallow depth of field, {brief}",
            "relay": "Tighten smoothly onto the subject's expression and key lighting",
        },
    ],
    "sheet": [
        {
            "shot": "FRONT",
            "binding": "replace",
            "strength": 0.95,
            "frame_tpl": "Straight-on front view, clear neutral stance, balanced lighting, sharp wardrobe details, {brief}",
            "relay": "Steady front hold transitioning into a smooth quarter turn",
        },
        {
            "shot": "3/4 TURN",
            "binding": "guide",
            "strength": 0.75,
            "frame_tpl": "Three-quarter angle view, identical face, hair, clothing seams, and lighting palette, {brief}",
            "relay": "Continuous turntable orbit revealing three-quarter silhouette",
        },
        {
            "shot": "PROFILE",
            "binding": "guide",
            "strength": 0.75,
            "frame_tpl": "Crisp 90-degree side profile view, matching facial structure, outfit details, and lighting, {brief}",
            "relay": "Smooth camera sweep continuing around the side profile",
        },
        {
            "shot": "OVER-SHLDR",
            "binding": "guide",
            "strength": 0.90,
            "frame_tpl": "Over-the-shoulder three-quarter rear angle looking into the scene ahead, wardrobe back and rim light preserved, {brief}",
            "relay": "Settle behind the shoulder revealing the environment ahead",
        },
    ],
    "orbit": [
        {
            "shot": "LOW WIDE",
            "binding": "replace",
            "strength": 0.95,
            "frame_tpl": "Low-angle wide shot looking slightly upward, dramatic perspective, full environment framing, {brief}",
            "relay": "Crane rising smoothly from low ground angle to eye level",
        },
        {
            "shot": "DOLLY-IN",
            "binding": "guide",
            "strength": 0.75,
            "frame_tpl": "Waist-up dolly-in shot, identical subject and wardrobe, subtle motion in hair and fabric, {brief}",
            "relay": "Steady forward dolly pivoting slightly toward the right side",
        },
        {
            "shot": "SIDE TRACK",
            "binding": "guide",
            "strength": 0.75,
            "frame_tpl": "Lateral side-tracking shot, subject in motion past foreground depth cues, matching lighting, {brief}",
            "relay": "Sweep laterally with natural motion blur behind foreground edges",
        },
        {
            "shot": "HIGH REVEAL",
            "binding": "guide",
            "strength": 0.90,
            "frame_tpl": "Elevated high-angle reveal capturing the full scene scale and lingering shadows, {brief}",
            "relay": "Pull upward smoothly into the closing high establishing frame",
        },
    ],
}


def plan_scene_beats_local(
    brief: str,
    preset: str = "arc",
    count: int = 0,
) -> dict[str, Any]:
    """Break a scene brief into consistent multi-angle shot prompts and motion relay beats offline."""
    clean_brief = (brief or "").strip() or "Cinematic subject under dramatic directional lighting, consistent wardrobe and palette"
    preset_key = preset if preset in SCENE_PRESETS else "arc"
    base_tpls = SCENE_PRESETS[preset_key]

    target_count = int(count) if count and 2 <= int(count) <= 6 else len(base_tpls)
    fallback_beats: list[dict[str, Any]] = []
    for i in range(target_count):
        tpl = base_tpls[min(i, len(base_tpls) - 1)]
        if i == 0:
            binding, strength = "replace", 0.95
        elif i == target_count - 1:
            binding, strength = "guide", 0.90
        else:
            binding, strength = "guide", 0.75
        fallback_beats.append(
            {
                "shot": tpl["shot"],
                "prompt": tpl["frame_tpl"].format(brief=clean_brief),
                "relay": tpl["relay"],
                "binding": binding,
                "strength": strength,
            }
        )

    status = get_omlx_status(timeout=1.2)
    if not status.get("online"):
        return {"beats": fallback_beats, "fallback": True, "model_id": None}

    try:
        shot_list = ", ".join(b["shot"] for b in fallback_beats)
        sys_msg = (
            "You are a film director designing keyframes for FLUX.2 edit-reference and LTX-2.3 multi-keyframe video. "
            "Respond with strict JSON only: "
            '{"beats":[{"shot":"SHORT LABEL","prompt":"single-frame visual description keeping exact same character/outfit/lighting","relay":"present-tense camera and subject motion bridge to the next beat"}]}'
        )
        usr_msg = (
            f"Scene brief: {clean_brief}\n"
            f"Preset: {preset_key}\n"
            f"Create exactly {target_count} sequential beats with shot labels: {shot_list}. "
            "Keep character identity, wardrobe, and lighting identical across every beat; only change camera angle, framing, and pose. "
            "Keep each prompt under 45 words and each relay under 20 words."
        )
        raw, model_id = _chat_completion(
            [{"role": "system", "content": sys_msg}, {"role": "user", "content": usr_msg}],
            max_tokens=900,
            temperature=0.45,
            timeout=35.0,
        )
        parsed = _extract_json_block(raw)
        items = parsed.get("beats") if isinstance(parsed, dict) else None
        if not isinstance(items, list) or len(items) < 2:
            return {"beats": fallback_beats, "fallback": True, "model_id": model_id}

        merged: list[dict[str, Any]] = []
        for i in range(target_count):
            fb = fallback_beats[i]
            src = items[i] if i < len(items) and isinstance(items[i], dict) else {}
            merged.append(
                {
                    "shot": str(src.get("shot") or fb["shot"]).strip().upper()[:14],
                    "prompt": str(src.get("prompt") or fb["prompt"]).strip(),
                    "relay": str(src.get("relay") or fb["relay"]).strip(),
                    "binding": fb["binding"],
                    "strength": fb["strength"],
                }
            )
        return {"beats": merged, "fallback": False, "model_id": model_id}
    except Exception:
        return {"beats": fallback_beats, "fallback": True, "model_id": None}


IDENTITY_LOCK_CLAUSE = (
    "Same exact character as reference image, identical face/head shape, skin color, "
    "outfit, jewelry, colors and lighting; change ONLY camera angle. "
)
IDENTITY_LOCK_TAIL = (
    " Keep full head, neck, torso and outfit clearly visible, sharp, no melting, "
    "no double exposure, no extra limbs/hair."
)

SCENE_ANGLE_DELTAS: dict[str, str] = {
    "FRONT": "Original front reference frame.",
    "3/4 TURN": "Rotate camera 45 degrees right to a front-right three-quarter view, eye-level medium shot.",
    "PROFILE": "Rotate camera 90 degrees right to a side profile view, eye-level medium shot.",
    "OVER-SHLDR": "Rotate camera 135 degrees behind the right shoulder to a three-quarter rear view, elevated medium shot.",
}

SCENE_ANGLE_LORA_CUES: dict[str, str] = {
    "FRONT": "<sks> front view eye-level shot medium shot",
    "3/4 TURN": "<sks> front-left quarter view eye-level shot close-up",
    "PROFILE": "<sks> right side view eye-level shot medium shot",
    "OVER-SHLDR": "<sks> back-right quarter view elevated shot medium shot",
}

_LEGACY_LOCK_CLAUSE_RE = re.compile(
    r"Same exact character[^.]*change ONLY camera angle\.?\s*",
    flags=re.IGNORECASE,
)
_LEGACY_LOCK_TAIL_RE = re.compile(
    r"\s*Keep full head[^.]*no extra limbs/hair\.?",
    flags=re.IGNORECASE,
)
_LEGACY_NO_MELT_RE = re.compile(
    r"\s*\bno melting[^.]*\.?",
    flags=re.IGNORECASE,
)


def strip_scene_boilerplate(prompt: str, subject_summary: str = "") -> str:
    """Remove legacy identity-lock boilerplate, negative tails, and full subject summaries."""
    text = (prompt or "").strip()
    if not text:
        return ""
    text = text.replace(IDENTITY_LOCK_CLAUSE.strip(), " ")
    text = text.replace(IDENTITY_LOCK_TAIL.strip(), " ")
    text = _LEGACY_LOCK_CLAUSE_RE.sub(" ", text)
    text = _LEGACY_LOCK_TAIL_RE.sub(" ", text)
    text = _LEGACY_NO_MELT_RE.sub(" ", text)

    summary = (subject_summary or "").strip()
    if summary:
        bare_summary = summary.rstrip(".").strip()
        for candidate in (summary, f"{bare_summary}.", bare_summary):
            if candidate and len(candidate) >= 4:
                text = re.sub(re.escape(candidate), " ", text, flags=re.IGNORECASE)

    text = re.sub(r"\.{2,}", ".", text)
    text = re.sub(r"\s{2,}", " ", text)
    text = re.sub(r"^[\s.,;:·\-]+", "", text)
    text = re.sub(r"[\s,;:\-]+\.?$", "", text)
    return text.strip()


def camera_angle_delta_prompt(prompt: str, shot: str = "", *, subject_summary: str = "") -> str:
    """Return only the camera-angle delta for a per-shot reference edit prompt."""
    raw = (prompt or "").strip()
    if raw.startswith("<sks>"):
        return re.sub(r"\s{2,}", " ", raw).strip()
    cleaned = strip_scene_boilerplate(raw, subject_summary)
    if cleaned:
        return cleaned
    shot_key = (shot or "").upper().strip()
    return SCENE_ANGLE_DELTAS.get(
        shot_key,
        "Change camera angle cleanly while preserving the reference image.",
    )


def identity_locked_prompt(subject_summary: str, prompt: str) -> str:
    """Legacy wrapper — returns camera-angle delta without injecting boilerplate."""
    return camera_angle_delta_prompt(prompt, subject_summary=subject_summary)


def plan_angles_from_photo_local(image_path: str | Path, extra_hint: str = "") -> dict[str, Any]:
    """Generate 4 consistent camera-angle shot deltas directly from 1 character photo offline."""
    hint = (extra_hint or "").strip()
    fallback_beats: list[dict[str, Any]] = [
        {
            "shot": "FRONT",
            "binding": "replace",
            "strength": 0.95,
            "uses_original": True,
            "prompt": SCENE_ANGLE_DELTAS["FRONT"],
            "angle_cue": SCENE_ANGLE_LORA_CUES["FRONT"],
            "relay": "Hold front pose then begin smooth camera orbit to three-quarter angle",
        },
        {
            "shot": "3/4 TURN",
            "binding": "guide",
            "strength": 0.65,
            "uses_original": False,
            "prompt": SCENE_ANGLE_DELTAS["3/4 TURN"],
            "angle_cue": SCENE_ANGLE_LORA_CUES["3/4 TURN"],
            "relay": "Smooth continuous orbit rotating from three-quarter angle to side profile",
        },
        {
            "shot": "PROFILE",
            "binding": "guide",
            "strength": 0.65,
            "uses_original": False,
            "prompt": SCENE_ANGLE_DELTAS["PROFILE"],
            "angle_cue": SCENE_ANGLE_LORA_CUES["PROFILE"],
            "relay": "Continue camera sweep behind the shoulder revealing three-quarter rear view",
        },
        {
            "shot": "OVER-SHLDR",
            "binding": "guide",
            "strength": 0.65,
            "uses_original": False,
            "prompt": SCENE_ANGLE_DELTAS["OVER-SHLDR"],
            "angle_cue": SCENE_ANGLE_LORA_CUES["OVER-SHLDR"],
            "relay": "Settle gently behind the shoulder with natural ambient motion",
        },
    ]

    path = Path(image_path).expanduser().resolve()
    if not path.is_file():
        return {"subject_summary": hint or "Character turnaround from reference photo", "beats": fallback_beats, "fallback": True, "model_id": None}

    status = get_omlx_status(timeout=1.2)
    if not status.get("online"):
        return {"subject_summary": hint or "Character turnaround from reference photo", "beats": fallback_beats, "fallback": True, "model_id": None}

    try:
        data_url = _image_to_data_url(path, max_dim=768)
        prompt_text = (
            "Inspect this character/subject photo and design 4 camera-angle turnaround keyframes "
            "for reference-conditioned image editing and LTX-2.3 video. "
            "Return ONLY valid JSON with exact keys: "
            '"subject_summary" (1 concise sentence naming visible hair, face, outfit, colors, and lighting — used for UI context only), '
            '"beats" (array of exactly 4 objects in order for shot labels FRONT, 3/4 TURN, PROFILE, OVER-SHLDR, '
            'each with keys "shot", "prompt", "relay"). '
            "For every non-FRONT beat, write ONLY a short camera-angle delta under 18 words specifying "
            "camera rotation/azimuth, elevation, and framing/distance. "
            "DO NOT describe the subject's appearance, face, outfit, jewelry, background, colors, or lighting in beat prompts, "
            "and DO NOT include negative boilerplate (such as 'no melting' or 'same exact character'). "
            "Keep each relay under 18 words."
            + (f" Extra user note: {hint}" if hint else "")
        )
        raw, model_id = _chat_completion(
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt_text},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            max_tokens=900,
            temperature=0.35,
            timeout=35.0,
        )
        parsed = _extract_json_block(raw)
        items = parsed.get("beats") if isinstance(parsed, dict) else None
        if not isinstance(items, list) or len(items) < 2:
            return {"subject_summary": hint or "Character turnaround from reference photo", "beats": fallback_beats, "fallback": True, "model_id": model_id}

        summary = str(parsed.get("subject_summary") or hint or "Character turnaround from reference photo").strip()
        merged: list[dict[str, Any]] = []
        for i, fb in enumerate(fallback_beats):
            src = items[i] if i < len(items) and isinstance(items[i], dict) else {}
            merged.append(
                {
                    "shot": fb["shot"],
                    "binding": fb["binding"],
                    "strength": fb["strength"],
                    "uses_original": fb["uses_original"],
                    "angle_cue": fb["angle_cue"],
                    "prompt": fb["prompt"]
                    if fb["uses_original"]
                    else camera_angle_delta_prompt(
                        str(src.get("prompt") or fb["prompt"]),
                        fb["shot"],
                        subject_summary=summary,
                    ),
                    "relay": str(src.get("relay") or fb["relay"]).strip(),
                }
            )
        return {"subject_summary": summary, "beats": merged, "fallback": False, "model_id": model_id}
    except Exception:
        return {"subject_summary": hint or "Character turnaround from reference photo", "beats": fallback_beats, "fallback": True, "model_id": None}
