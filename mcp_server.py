"""On-demand stdio MCP server for AI Media Studio (100% local MLX + local VLM)."""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

STUDIO_HOME = Path(os.environ.get("AI_MEDIA_STUDIO_HOME", Path(__file__).resolve().parent))
if str(STUDIO_HOME) not in sys.path:
    sys.path.insert(0, str(STUDIO_HOME))

from studio_core.catalog import discover_hf_models, scan_hf_cache
from studio_core.config import MODELS_DIR, OUTPUTS_DIR, STUDIO_PYTHON, get_memory_telemetry, load_config
from studio_core.omlx import (
    enhance_prompt_local as _enhance_prompt_local,
    get_omlx_status,
    inspect_output_local as _inspect_output_local,
    suggest_i2v_motion_local as _suggest_i2v_motion_local,
)
from studio_core.runner import (
    JOB_MANAGER,
    start_image_job,
    start_promote_hq_job,
    start_video_job,
)

mcp = MCPServer("local-media-studio")


def _resolve_media_path(path_or_url: str) -> str:
    """Contain media paths to studio-owned dirs (outputs/ + models/).

    Mirrors backend._resolve_studio_media_path so the MCP surface enforces the same
    studio-owned-media invariant as the HTTP API before a path reaches the VLM or a
    render subprocess. Raises ValueError (MCP tool error) instead of HTTPException.

    Explicit symlink check: if the path resolves to a symlink target outside the
    allowed directories, it is rejected before the downstream VLM/render subprocess
    receives an unsafe path.
    """
    import os
    val = (path_or_url or "").strip()
    outputs_root = OUTPUTS_DIR.resolve()
    if val.startswith("/outputs/"):
        rel = val[len("/outputs/"):]
        p = (OUTPUTS_DIR / rel).resolve()
        # Symlink escape: if the original path was a symlink, verify its target
        # is inside the studio-owned dirs; resolve() already follows the target,
        # so the parent check below catches escapes, but we additionally guard
        # against broken/surprising symlink behaviour.
        if os.path.islink(str(OUTPUTS_DIR / rel)) or os.path.islink(val):
            # Resolve the symlink target and verify it stays inside OUTPUTS_DIR
            resolved_target = Path(val).resolve()
            if resolved_target != outputs_root and outputs_root not in resolved_target.parents:
                raise ValueError(f"Path outside studio media dirs (symlink target): {p}")
        if p != outputs_root and outputs_root not in p.parents:
            raise ValueError(f"Path outside studio media dirs: {p}")
        return str(p)
    p = Path(val).expanduser().resolve()
    # Symlink check for non-/outputs/ paths: verify the resolved target is
    # inside OUTPUTS_DIR or MODELS_DIR.
    allowed = (outputs_root, MODELS_DIR.resolve())
    if not any(p == root or root in p.parents for root in allowed):
        raise ValueError(f"Path outside studio media dirs: {p}")
    # Additional symlink guard: if the original path was a symlink, ensure its
    # target also stays within allowed roots.
    if os.path.islink(val):
        resolved_target = Path(val).resolve()
        if not any(resolved_target == root or root in resolved_target.parents for root in allowed):
            raise ValueError(f"Path outside studio media dirs (symlink target): {p}")
    return str(p)


# Bounded waits for render jobs (audit 2026-12-28: the render MCP tools relied on
# the runner default with no explicit bound and surfaced a bare TimeoutError with
# no job context). Values mirror test_workflow.py expectations per job class.
WAIT_TIMEOUT_IMAGE_SEC = 900.0
WAIT_TIMEOUT_VIDEO_SEC = 1800.0
WAIT_TIMEOUT_PROMOTE_SEC = 1200.0


def _wait_for_render_job(job_id: str, timeout: float) -> dict[str, Any]:
    """Wait for a render job with an explicit bound and a clear timeout error.

    Additive helper (mcp_server.py is additive-only). On timeout the job keeps
    running in the background, so the error names the job id, its current status,
    and the wait bound instead of leaking the runner's bare TimeoutError.
    """
    if not (timeout > 0):
        raise ValueError(f"wait timeout must be positive, got {timeout!r}")
    try:
        return JOB_MANAGER.wait_for_job(job_id, timeout=timeout)
    except TimeoutError as exc:
        job = JOB_MANAGER.get_job(job_id) or {}
        status = job.get("status") or "unknown (job no longer tracked)"
        raise TimeoutError(
            f"Job {job_id} did not finish within the {timeout:.0f}s wait bound "
            f"(status: {status}). The job keeps running in the background; "
            "check job status or history before starting a new render."
        ) from exc


@mcp.tool()
def enhance_prompt_local(
    raw_prompt: str,
    media_type: str = "image",
    sync_audio: bool = False,
    preset_id: str = "auto",
) -> dict[str, Any]:
    """Expand a rough prompt into a detailed production prompt via local oMLX Qwen 4 and optional style preset."""
    return _enhance_prompt_local(
        raw_prompt=raw_prompt,
        media_type=media_type,
        sync_audio=sync_audio,
        preset_id=preset_id,
    )


@mcp.tool()
def suggest_i2v_motion_local(
    image_path: str,
    user_hint: str = "",
    sync_audio: bool = True,
) -> dict[str, Any]:
    """Inspect a keyframe image using local oMLX Qwen 4 VLM and generate an I2V motion + audio prompt."""
    return _suggest_i2v_motion_local(
        image_path=_resolve_media_path(image_path),
        user_hint=user_hint,
        sync_audio=sync_audio,
    )


@mcp.tool()
def inspect_output_local(media_path: str, original_prompt: str = "") -> dict[str, Any]:
    """Visually inspect a generated image or video frame using local oMLX Qwen 4 VLM."""
    return _inspect_output_local(media_path=_resolve_media_path(media_path), original_prompt=original_prompt)


@mcp.tool()
def list_models(category: str = "all") -> dict[str, Any]:
    """List local studio models and LoRAs with cache status and 64GB hardware-fit recommendation tags."""
    omlx_up = get_omlx_status(timeout=0.6).get("online", True)
    items = scan_hf_cache(omlx_online=omlx_up)
    cat = category.strip().lower()
    if cat == "recommended":
        items = [m for m in items if m.get("recommended")]
    elif cat and cat != "all":
        items = [m for m in items if m.get("category") == cat or m.get("role") == cat]
    # Custom models.json entries may lack catalog metadata keys (or carry JSON nulls);
    # .get + fallbacks keep list_models total (no KeyError/None leaks) for
    # user-added or partially-specified entries. NOTE: bool() on a string is
    # truthy in Python (bool("false") is True), so use safe_bool() below.
    def _safe_bool(v: Any) -> bool:
        if v is None:
            return False
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.strip().lower() in {"true", "1", "yes", "on"}
        return bool(v)

    return {
        "models": [
            {
                "id": m.get("id") or "",
                "name": m.get("name") or m.get("id") or "",
                "category": m.get("category") or "unknown",
                "role": m.get("role") or "checkpoint",
                "family": m.get("family") or "unknown",
                "engine": m.get("engine") or "unknown",
                "downloaded": _safe_bool(m.get("downloaded")),
                "status_label": m.get("status_label") or "Unknown",
                "disk_size_human": m.get("disk_size_human") or "0 B",
                "gated": _safe_bool(m.get("gated")),
                "unfiltered": _safe_bool(m.get("unfiltered")),
                "supports_audio": _safe_bool(m.get("supports_audio")),
                "est_ram_gb": m.get("est_ram_gb"),
                "hw_fit": m.get("hw_fit"),
                "hw_badge": m.get("hw_badge"),
                "hw_note": m.get("hw_note"),
                "auto_discovered": _safe_bool(m.get("auto_discovered")),
            }
            for m in items
        ],
        "memory": get_memory_telemetry(),
    }


@mcp.tool()
def discover_new_models(preset: str = "unfiltered_video", query: str = "") -> dict[str, Any]:
    """Scan Hugging Face Hub on demand for new MLX video, audio+video, unfiltered, or image models."""
    omlx_up = get_omlx_status(timeout=0.6).get("online", True)
    results = discover_hf_models(preset=preset, query=query, limit=20, omlx_online=omlx_up)
    return {"results": results}


@mcp.tool()
def generate_image(
    prompt: str,
    model: str = "darknight9121/FLUX.2-klein-base-9B-bucket-uncensored",
    lora: str = "",
    lora_scale: float = 0.8,
    draft_preview: bool = True,
    width: int = 0,
    height: int = 0,
    seed: int = -1,
) -> dict[str, Any]:
    """Generate a local image via mlxgen subprocess (0 GB idle RAM after exit). Use draft_preview=True first."""
    job_id = start_image_job(
        prompt=prompt,
        model=model,
        lora=lora,
        lora_scale=lora_scale,
        draft_preview=draft_preview,
        width=width,
        height=height,
        seed=seed,
    )
    return _wait_for_render_job(job_id, WAIT_TIMEOUT_IMAGE_SEC)


@mcp.tool()
def generate_video(
    prompt: str,
    model: str = "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4",
    lora: str = "",
    lora_scale: float = 0.8,
    sync_audio: bool = True,
    draft_preview: bool = True,
    duration_sec: float = 2.0,
    seed: int = -1,
) -> dict[str, Any]:
    """Generate a local video (with optional 48kHz sync audio on LTX-2) via isolated MLX subprocess."""
    job_id = start_video_job(
        prompt=prompt,
        model=model,
        lora=lora,
        lora_scale=lora_scale,
        sync_audio=sync_audio,
        draft_preview=draft_preview,
        duration_sec=duration_sec,
        seed=seed,
    )
    return _wait_for_render_job(job_id, WAIT_TIMEOUT_VIDEO_SEC)


@mcp.tool()
def image_to_video(
    image_path: str,
    prompt: str,
    model: str = "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4",
    lora: str = "",
    lora_scale: float = 0.8,
    sync_audio: bool = True,
    draft_preview: bool = True,
    strength: float = 0.85,
    duration_sec: float = 2.0,
    seed: int = -1,
) -> dict[str, Any]:
    """Animate a local image into video via LTX-2 or Wan 2.2 isolated MLX subprocess."""
    job_id = start_video_job(
        prompt=prompt,
        model=model,
        lora=lora,
        lora_scale=lora_scale,
        sync_audio=sync_audio,
        draft_preview=draft_preview,
        duration_sec=duration_sec,
        seed=seed,
        image_path=_resolve_media_path(image_path),
        strength=strength,
    )
    return _wait_for_render_job(job_id, WAIT_TIMEOUT_VIDEO_SEC)


@mcp.tool()
def promote_to_hq(history_id: str) -> dict[str, Any]:
    """Promote a completed draft image or video to full High Quality using its locked seed and prompt."""
    job_id = start_promote_hq_job(history_id, use_seedvr2=True)
    return _wait_for_render_job(job_id, WAIT_TIMEOUT_PROMOTE_SEC)


def _ui_is_serving(url: str) -> bool:
    """True when the studio HTTP API answers 200 at url."""
    try:
        return httpx.get(f"{url}/api/status", timeout=1.5).status_code == 200
    except Exception:
        return False


def _spawn_uvicorn(host: str, port: int, url: str) -> int:
    """Spawn an isolated uvicorn server (start_new_session so idle RAM returns to 0)
    and wait, bounded, until it serves. Returns the child pid.

    The lock is held by the caller through this wait so a concurrent launch_studio_ui
    call blocks, re-checks liveness, and reports already_running instead of spawning
    a duplicate uvicorn on the same port.
    """
    outputs_dir = STUDIO_HOME / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    with (outputs_dir / "studio_server.log").open("a", encoding="utf-8") as log_file:
        proc = subprocess.Popen(
            [str(STUDIO_PYTHON), "-m", "uvicorn", "backend:app", "--host", host, "--port", str(port)],
            cwd=str(STUDIO_HOME),
            stdout=log_file,
            stderr=log_file,
            start_new_session=True,
        )
    for _ in range(25):
        if proc.poll() is not None:
            break  # exited immediately (e.g. port already bound elsewhere) — stop waiting
        try:
            if httpx.get(f"{url}/api/status", timeout=1.0).status_code == 200:
                break
        except Exception:
            pass
        time.sleep(0.3)
    return proc.pid


@mcp.tool()
def launch_studio_ui() -> dict[str, Any]:
    """Start the local AI Media Studio web UI at http://127.0.0.1:7860 if not running and open it in the browser."""
    cfg = load_config()
    host = str(cfg.get("host") or "127.0.0.1")
    # config.json is user-editable: a non-integer or out-of-range port must fall
    # back to the default instead of crashing the MCP tool with an uncaught
    # ValueError/TypeError from int().
    try:
        port = int(cfg.get("port", 7860))
    except (TypeError, ValueError):
        port = 7860
    if not 1 <= port <= 65535:
        port = 7860
    url = f"http://{host}:{port}"

    # Serialize check-then-spawn across processes and threads with an flock so
    # concurrent MCP clients cannot each see a dead port and double-spawn uvicorn.
    outputs_dir = STUDIO_HOME / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    with (outputs_dir / ".studio_ui.lock").open("a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            if _ui_is_serving(url):
                already_running, pid = True, None
            else:
                already_running = False
                pid = _spawn_uvicorn(host, port, url)
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)

    subprocess.run(["open", url], check=False)
    return {"url": url, "already_running": already_running, "pid": pid}


if __name__ == "__main__":
    mcp.run(transport="stdio")
