"""FastAPI backend for AI Media Studio (100% local Apple Silicon MLX)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
import posixpath
import re
import shutil
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

# Strict offline & zero-telemetry process defaults (set before importing huggingface_hub/mlx callers)
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["DO_NOT_TRACK"] = "1"
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["DISABLE_TELEMETRY"] = "1"
os.environ["PYTORCH_NO_TELEMETRY"] = "1"
os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
import httpx
from starlette.middleware.trustedhost import TrustedHostMiddleware
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from studio_core.catalog import (
    add_custom_model,
    check_model_integrity,
    clean_incomplete_downloads,
    delete_model_cache,
    discover_hf_models,
    get_cache_summary,
    import_discovered_model,
    list_incomplete_downloads,
    scan_hf_cache,
)
from studio_core import db as studio_db
from studio_core.config import (
    APP_VERSION,
    CONFIG_PATH,
    MODELS_DIR,
    OUTPUTS_DIR,
    STUDIO_HOME,
    THUMBS_DIR,
    TRASH_DIR,
    UPLOADS_DIR,
    WEB_DIR,
    add_custom_preset,
    check_hf_token,
    delete_custom_preset,
    delete_hf_token,
    find_available_port,
    find_ffmpeg_bin,
    get_active_port,
    get_disk_space_info,
    get_machine_info,
    get_memory_telemetry,
    get_runtimes_status,
    load_config,
    load_custom_presets,
    sanitize_filename,
    save_config,
    save_hf_token,
    validate_user_dir,
)
from studio_core.omlx import (
    camera_angle_delta_prompt,
    diagnose_photo_local,
    enhance_prompt_local,
    get_omlx_status,
    inspect_output_local,
    offload_omlx_if_needed,
    plan_angles_from_photo_local,
    plan_scene_beats_local,
    recommend_settings_local,
    restore_omlx_after_offload,
    suggest_i2v_motion_local,
)
from studio_core.presets import get_presets_grouped
from studio_core.runner import (
    JOB_MANAGER,
    FlythroughPayloadTooLargeError,
    InsufficientDiskSpaceError,
    build_history_export_zip,
    clean_splat_file,
    clone_history_item,
    collect_referenced_upload_paths,
    convert_splat_to_spz,
    delete_history_item,
    export_world_flythrough_mp4,
    get_app_versions,
    get_storage_summary,
    import_splat_file,
    list_trash_items,
    load_history,
    reclaim_storage,
    restore_history_item,
    save_history_item,
    set_history_rating,
    start_app_update_job,
    start_download_job,
    start_engine_install_job,
    start_enhance_job,
    start_image_job,
    start_promote_hq_job,
    start_panorama_room_job,
    start_room360_job,
    start_scene_cuts_job,
    start_video_extend_job,
    start_video_job,
    start_world_3d_job,
    toggle_history_favorite,
)

OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
THUMBS_DIR.mkdir(parents=True, exist_ok=True)

@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    try:
        JOB_MANAGER.kill_active_job(clear_queue=True)
    except Exception:
        pass


app = FastAPI(title="AI Media Studio", version=APP_VERSION, lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "::1"])


_CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self'; "
    "worker-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "media-src 'self' blob:; "
    "connect-src 'self'; "
    "font-src 'self'; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


@app.middleware("http")
async def _cache_outputs_headers(request: Request, call_next: Any) -> Response:
    # Block cross-site / CSRF mutating requests from external origins
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sec_fetch = (request.headers.get("sec-fetch-site") or "").strip().lower()
        if sec_fetch and sec_fetch not in {"same-origin", "none"}:
            return Response(
                status_code=403,
                content=json.dumps({"detail": "Cross-site request blocked."}),
                media_type="application/json",
            )
        origin = (request.headers.get("origin") or "").strip()
        if origin:
            parsed = urlparse(origin)
            host_hdr = (request.headers.get("host") or "").strip().lower()
            if (
                parsed.scheme != "http"
                or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
                or parsed.netloc.lower() != host_hdr
            ):
                return Response(
                    status_code=403,
                    content=json.dumps({"detail": "Cross-origin request blocked."}),
                    media_type="application/json",
                )

    path = request.url.path
    if path.startswith("/outputs/"):
        rel = path[len("/outputs/") :]
        decoded = unquote(rel)
        raw_parts = [p for p in decoded.split("/") if p]
        # Normalize duplicate/dot/encoded segments so bypasses like
        # /outputs//history.json or /outputs/history.json/ cannot slip past the
        # deny-list. Compare case-insensitively because macOS APFS (and Windows)
        # resolve files case-insensitively, so /outputs/HISTORY.JSON would
        # otherwise serve history.json and uppercase *.LOG would serve logs.
        norm = posixpath.normpath(decoded.lstrip("/")).lower()
        if (
            norm == "history.json"
            or norm.endswith(".log")
            or any(p.startswith(".") for p in raw_parts)
        ):
            return Response(status_code=404)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = _CSP_HEADER
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    if (
        request.method == "GET"
        and path.startswith("/outputs/")
        and response.status_code < 400
        and "cache-control" not in response.headers
    ):
        response.headers["Cache-Control"] = "public, max-age=86400"
    return response


app.mount("/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")


class ConfigUpdate(BaseModel):
    offline_lock: bool | None = None
    auto_offload_omlx: bool | None = None
    ltx_default_quant: str | None = None
    ltx_low_ram: bool | None = None
    mlx_low_ram: bool | None = None
    mlx_cache_limit_gb: int | None = None
    commercial_only: bool | None = None
    outputs_dir: str | None = None
    hf_home: str | None = None


class ReclaimStorageReq(BaseModel):
    targets: list[str]


class RevealOutputReq(BaseModel):
    path: str


class HistoryFavoriteReq(BaseModel):
    favorite: bool | None = None


class HistoryExportZipReq(BaseModel):
    ids: list[str]
    include_license_sidecar: bool = True


class HfTokenReq(BaseModel):
    token: str


class CustomPresetReq(BaseModel):
    name: str
    style_prompt: str


class CustomModelReq(BaseModel):
    repo_id: str
    filename: str | None = None
    family: str = "z-image"
    entry_type: str = "Unfiltered Model"
    name: str | None = None


class DiscoverModelsReq(BaseModel):
    preset: str = "unfiltered_video"
    query: str = ""
    limit: int = Field(default=25, ge=1, le=50)
    allow_online_once: bool = False


class DownloadReq(BaseModel):
    repo_id: str
    allow_online_once: bool = False


class AppUpdateReq(BaseModel):
    allow_online_once: bool = False


class DownloadReleaseReq(BaseModel):
    allow_online_once: bool = False
    dmg_url: str
    sha256_url: str | None = None
    reveal: bool = True


def _require_online_permission(allow_online_once: bool, action: str) -> None:
    if load_config().get("offline_lock", True) and not allow_online_once:
        raise HTTPException(
            status_code=403,
            detail=f"Offline Lock is active. Confirm one-time online access to {action}, or disable Offline Lock in System.",
        )


class EnhanceReq(BaseModel):
    raw_prompt: str
    media_type: str = "image"
    sync_audio: bool = False
    style_hint: str = ""
    preset_id: str = "auto"


class QwenI2VMotionReq(BaseModel):
    image_path: str
    user_hint: str = ""
    sync_audio: bool = True


class QwenInspectReq(BaseModel):
    media_path: str
    original_prompt: str = ""


class QwenRecommendReq(BaseModel):
    idea: str


class ImageGenReq(BaseModel):
    prompt: str
    model: str = "AbstractFramework/z-image-turbo-8bit"
    lora: str = ""
    lora_scale: float = Field(default=0.8, ge=0.0, le=1.5)
    draft_preview: bool = True
    width: int = 0
    height: int = 0
    steps: int = 0
    seed: int = -1
    input_image: str = ""
    image_strength: float = Field(default=0.75, ge=0.05, le=1.0)
    i2i_mode: str = "auto"
    quantize: int | None = Field(default=None, ge=0, le=8)
    negative_prompt: str = ""
    guidance: float = Field(default=0.0, ge=0.0, le=10.0)
    mlx_low_ram: bool | None = None
    use_seedvr2_hq: bool = True
    real_camera_finish: bool = False


class VideoGenReq(BaseModel):
    prompt: str
    model: str = "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4"
    lora: str = ""
    lora_scale: float = Field(default=0.8, ge=0.0, le=1.5)
    sync_audio: bool = True
    draft_preview: bool = True
    width: int = 0
    height: int = 0
    duration_sec: float = 2.0
    frames: int = 0
    seed: int = -1
    image_path: str = ""
    end_image_path: str = ""
    strength: float = Field(default=0.85, ge=0.0, le=1.0)


class PromoteHQReq(BaseModel):
    history_id: str
    use_seedvr2: bool = True


class QwenDiagnosePhotoReq(BaseModel):
    image_path: str
    preset: str = "ultra_10000x"


class EnhancePhotoReq(BaseModel):
    input_image: str
    mode: str = "ultra"
    scale: int = Field(default=2, ge=1, le=4)
    preset: str = "ultra_10000x"
    detail_boost: float = Field(default=0.75, ge=0.0, le=1.0)
    denoise_strength: float = Field(default=0.35, ge=0.0, le=1.0)
    color_boost: float = Field(default=0.65, ge=0.0, le=1.0)
    ai_strength: float = Field(default=0.28, ge=0.0, le=1.0)
    prompt: str = ""
    use_qwen_vision: bool = True
    seed: int = -1


class VideoExtendReq(BaseModel):
    video_path: str
    prompt: str = "Continue the scene smoothly with natural motion"
    model: str = "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4"
    sync_audio: bool = True
    draft_preview: bool = True
    extend_sec: float = Field(default=2.0, ge=1.0, le=8.0)
    seed: int = -1


class ScenePlanReq(BaseModel):
    brief: str
    preset: str = "arc"
    count: int = Field(default=0, ge=0, le=6)


class SceneAnglesReq(BaseModel):
    image_path: str
    extra_hint: str = ""


class SceneBeatImageReq(BaseModel):
    prompt: str
    model: str = "AbstractFramework/z-image-turbo-8bit"
    lora: str = ""
    lora_scale: float = Field(default=0.85, ge=0.0, le=1.5)
    reference_images: list[str] = Field(default_factory=list)
    draft_preview: bool = True
    width: int = 0
    height: int = 0
    steps: int = 0
    seed: int = -1
    i2i_mode: str = "auto"
    quantize: int | None = Field(default=None, ge=0, le=8)
    negative_prompt: str = ""
    image_strength: float = Field(default=0.75, ge=0.05, le=1.0)
    guidance: float = Field(default=0.0, ge=0.0, le=10.0)
    subject_summary: str = ""
    shot: str = ""


class SceneKeyframeSpec(BaseModel):
    path: str
    frame: str | int = "0"
    strength: float = Field(default=0.85, ge=0.1, le=1.0)
    binding: str = "guide"


class SceneRenderReq(BaseModel):
    prompt: str = ""
    model: str = "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4"
    mode: str = "continuous"
    keyframes: list[SceneKeyframeSpec]
    segments: list[str] = Field(default_factory=list)
    sync_audio: bool = True
    draft_preview: bool = True
    width: int = 0
    height: int = 0
    frames: int = 97
    seed: int = -1


class EngineInstallReq(BaseModel):
    engine: str
    allow_online_once: bool = False


class WorldGenReq(BaseModel):
    input_image: str
    device: str = "mps"


class WorldFlythroughReq(BaseModel):
    frames: list[str]
    fps: int = Field(default=24, ge=12, le=60)
    prompt: str = ""
    source_world_id: str | None = None


class Room360BuildReq(BaseModel):
    video_path: str | None = None
    photo_paths: list[str] = Field(default_factory=list)
    quality: str = "balanced"
    room_name: str = ""


class PanoramaRoomReq(BaseModel):
    image_path: str
    quality: str = "balanced"
    room_name: str = ""
    face_size: int = Field(default=512, ge=256, le=1024)


class SplatPathReq(BaseModel):
    splat_path: str
    level_floor: bool = True
    prune_floaters: bool = True


MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_SPLAT_UPLOAD_BYTES = 500 * 1024 * 1024
MAX_VIDEO_UPLOAD_BYTES = 500 * 1024 * 1024
_WORLD_OP_LOCK = threading.Lock()


def _limit_mb_label(num_bytes: int) -> str:
    """Human-readable MB label for an upload size limit, derived from the
    configured byte constant so error messages never drift from the real cap."""
    return f"{num_bytes // (1024 * 1024)} MB"


def _format_ext_list(exts: set[str]) -> str:
    """Sorted, human-readable extension list derived from the accepted-format
    sets so upload error messages never drift from what is actually allowed."""
    return ", ".join(sorted(e.lstrip(".").upper() for e in exts))


def _acquire_world_op_lock() -> None:
    if JOB_MANAGER.get_active_job():
        raise HTTPException(status_code=409, detail="Stop the active job before running 3D world operations.")
    if not _WORLD_OP_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Another 3D world operation is already running.")


def _resolve_world_splat_media_path(path_or_url: str) -> Path:
    val = (path_or_url or "").strip()
    if not val:
        raise ValueError("Missing splat path.")
    if val.startswith("/outputs/"):
        raw_candidate = OUTPUTS_DIR / val[len("/outputs/"):]
    else:
        raw_candidate = Path(val).expanduser()
    if raw_candidate.is_symlink():
        raise ValueError("Symlink splat paths are not allowed.")
    p = _resolve_studio_media_path(val)
    outputs_root = OUTPUTS_DIR.resolve()
    if outputs_root not in p.parents:
        raise ValueError("Splat path must stay inside the studio outputs directory.")
    for forbidden in (TRASH_DIR.resolve(), THUMBS_DIR.resolve()):
        if p == forbidden or forbidden in p.parents:
            raise ValueError("Splat path cannot be inside trash or thumbs.")
    models_root = MODELS_DIR.resolve()
    if p == models_root or models_root in p.parents:
        raise ValueError("Splat path cannot be inside the models directory.")
    if p.is_symlink():
        raise ValueError("Symlink splat paths are not allowed.")
    return p


def _find_ffmpeg() -> str:
    return find_ffmpeg_bin()


def _job_start_response(job_id: str) -> dict[str, Any]:
    job = JOB_MANAGER.get_job(job_id) or {}
    return {
        "job_id": job_id,
        "queued": job.get("status") == "queued",
        "queue_length": len(JOB_MANAGER.get_queue()),
    }


def _resolve_studio_media_path(path_or_url: str) -> Path:
    val = (path_or_url or "").strip()
    outputs_root = OUTPUTS_DIR.resolve()
    if val.startswith("/outputs/"):
        rel = val[len("/outputs/") :]
        p = (OUTPUTS_DIR / rel).resolve()
        if p != outputs_root and outputs_root not in p.parents:
            raise HTTPException(status_code=400, detail=f"Path outside studio media dirs: {p}")
        return p
    p = Path(val).expanduser().resolve()
    # Only studio-owned media may be fed to a render or the local VLM.
    allowed = (outputs_root, MODELS_DIR.resolve())
    if not any(p == root or root in p.parents for root in allowed):
        raise HTTPException(status_code=400, detail=f"Path outside studio media dirs: {p}")
    return p


_NO_CACHE_HEADERS = {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"}

_FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect width="32" height="32" rx="7" fill="#1C1C1A"/>'
    '<text x="16" y="21" text-anchor="middle" font-family="ui-monospace,Menlo,monospace" '
    'font-size="11.5" font-weight="700" fill="#F4F3EF">MLX</text>'
    "</svg>"
)


@app.api_route("/favicon.ico", methods=["GET", "HEAD"])
def serve_favicon() -> Response:
    return Response(
        content=_FAVICON_SVG,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.api_route("/", methods=["GET", "HEAD"])
def serve_index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html", headers=_NO_CACHE_HEADERS)


@app.api_route("/styles.css", methods=["GET", "HEAD"])
def serve_css() -> FileResponse:
    return FileResponse(WEB_DIR / "styles.css", media_type="text/css", headers=_NO_CACHE_HEADERS)


@app.api_route("/app.js", methods=["GET", "HEAD"])
def serve_js() -> FileResponse:
    return FileResponse(WEB_DIR / "app.js", media_type="application/javascript", headers=_NO_CACHE_HEADERS)


@app.api_route("/theme.js", methods=["GET", "HEAD"])
def serve_theme_js() -> FileResponse:
    return FileResponse(WEB_DIR / "theme.js", media_type="application/javascript", headers=_NO_CACHE_HEADERS)


@app.api_route("/splat_viewer.js", methods=["GET", "HEAD"])
def serve_splat_viewer_js() -> FileResponse:
    return FileResponse(WEB_DIR / "splat_viewer.js", media_type="application/javascript", headers=_NO_CACHE_HEADERS)


@app.api_route("/splat_sort_worker.js", methods=["GET", "HEAD"])
def serve_splat_sort_worker_js() -> FileResponse:
    return FileResponse(WEB_DIR / "splat_sort_worker.js", media_type="application/javascript", headers=_NO_CACHE_HEADERS)


@app.api_route("/tooltips.js", methods=["GET", "HEAD"])
def serve_tooltips_js() -> FileResponse:
    return FileResponse(WEB_DIR / "tooltips.js", media_type="application/javascript", headers=_NO_CACHE_HEADERS)


@app.get("/api/thumb/{rel_path:path}")
def serve_thumbnail(rel_path: str, w: int = Query(default=360, ge=64, le=1600)) -> FileResponse:
    """Generate and disk-cache fast WebP thumbnails/posters (JPEG fallback) for large PNGs and videos."""
    outputs_root = OUTPUTS_DIR.resolve()
    src = (OUTPUTS_DIR / rel_path).resolve()
    if outputs_root not in src.parents or not src.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")

    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    stat = src.stat()
    key = hashlib.sha1(f"{rel_path}:{stat.st_mtime_ns}:{w}:v2".encode("utf-8")).hexdigest()[:16]
    webp_path = THUMBS_DIR / f"{src.stem}_{key}.webp"
    jpg_path = THUMBS_DIR / f"{src.stem}_{key}.jpg"

    if webp_path.is_file():
        return FileResponse(webp_path, media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})
    if jpg_path.is_file():
        return FileResponse(jpg_path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})

    tmp_webp = THUMBS_DIR / f".tmp_{src.stem}_{key}_{uuid.uuid4().hex[:6]}.webp"
    tmp_jpg = THUMBS_DIR / f".tmp_{src.stem}_{key}_{uuid.uuid4().hex[:6]}.jpg"
    try:
        if src.suffix.lower() in {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}:
            ffmpeg_bin = _find_ffmpeg()
            vf = f"scale='min(iw,{w})':-2"
            res = subprocess.run(
                [ffmpeg_bin, "-y", "-ss", "0.1", "-i", str(src), "-frames:v", "1", "-vf", vf, "-c:v", "libwebp", "-quality", "80", str(tmp_webp)],
                capture_output=True,
                timeout=15,
            )
            if res.returncode == 0 and tmp_webp.is_file() and tmp_webp.stat().st_size > 0:
                tmp_webp.replace(webp_path)
                return FileResponse(webp_path, media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})
            tmp_webp.unlink(missing_ok=True)
            subprocess.run(
                [ffmpeg_bin, "-y", "-i", str(src), "-frames:v", "1", "-vf", vf, "-q:v", "4", str(tmp_jpg)],
                capture_output=True,
                timeout=15,
                check=True,
            )
            tmp_jpg.replace(jpg_path)
            return FileResponse(jpg_path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})
        else:
            with Image.open(src) as im:
                rgb = ImageOps.exif_transpose(im).convert("RGB")
                rgb.thumbnail((w, w), Image.Resampling.LANCZOS)
                q = 84 if w >= 1000 else 78
                rgb.save(tmp_webp, format="WEBP", quality=q, method=4)
            tmp_webp.replace(webp_path)
            return FileResponse(webp_path, media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})
    except Exception as exc:
        tmp_webp.unlink(missing_ok=True)
        tmp_jpg.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Thumbnail generation failed: {exc}") from exc


@app.get("/api/app/version")
def api_app_version() -> dict[str, Any]:
    return get_app_versions()


def _parse_semver_tuple(version: str) -> tuple[int, ...]:
    nums: list[int] = []
    for part in str(version or "").strip().lstrip("vV").split("."):
        digits = ""
        for ch in part:
            if ch.isdigit():
                digits += ch
            else:
                break
        if digits:
            nums.append(int(digits))
        else:
            break
    return tuple(nums) or (0,)


_ALLOWED_RELEASE_CDN_HOSTS = {
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}
_ALLOWED_RELEASE_HOSTS = {"github.com"} | _ALLOWED_RELEASE_CDN_HOSTS
_RELEASE_PATH_PREFIX = "/dgooding/ai-media-studio-2/releases/"


def _validate_release_url(url: str, *, allow_cdn: bool = False) -> str:
    parsed = urlparse((url or "").strip())
    if parsed.scheme != "https":
        raise ValueError("Release URL must use https://")
    if parsed.username or parsed.password:
        raise ValueError("Release URL must not contain credentials.")
    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_RELEASE_HOSTS:
        raise ValueError(f"Untrusted release host: {host}")
    if ".." in unquote(parsed.path).split("/"):
        raise ValueError("Release URL path must not contain traversal segments.")
    pinned_repo = host == "github.com" and parsed.path.startswith(_RELEASE_PATH_PREFIX)
    if allow_cdn:
        if not (pinned_repo or host in _ALLOWED_RELEASE_CDN_HOSTS):
            raise ValueError(f"Untrusted release host: {host}")
    elif not pinned_repo:
        if host == "github.com":
            raise ValueError("GitHub release URL must belong to dgooding/ai-media-studio-2.")
        raise ValueError(f"Untrusted release host: {host}")
    return parsed.geturl()


def _check_release_redirect(resp: httpx.Response) -> None:
    """Validate every redirect target before httpx follows it (event hook)."""
    if resp.is_redirect:
        loc = resp.headers.get("location", "")
        if not loc:
            raise ValueError("Release redirect is missing a Location header.")
        target = urljoin(str(resp.url), loc)
        _validate_release_url(target, allow_cdn=True)


def _scrub_diagnostics_text(text: str) -> str:
    out = re.sub(r"/Users/[^/\s\"']+", "~", text)
    out = re.sub(r"hf_[A-Za-z0-9_]+", "hf_***", out)
    out = re.sub(r"github_pat_[A-Za-z0-9_]+", "github_pat_***", out)
    out = re.sub(r"\bghp_[A-Za-z0-9_]+", "ghp_***", out)
    out = re.sub(r"\bsk-[A-Za-z0-9_\-]+", "sk-***", out)
    out = re.sub(r"(Bearer\s+)\S+", r"\1***", out, flags=re.IGNORECASE)
    out = re.sub(r"\b(token|key|password)=[^&\s\"']+", r"\1=***", out, flags=re.IGNORECASE)
    return out


def _tail_log_scrubbed(log_path: Path, lines: int = 40) -> list[str]:
    if not log_path.is_file():
        return []
    try:
        raw = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        return [_scrub_diagnostics_text(ln) for ln in raw[-lines:]]
    except Exception:
        return []


@app.get("/api/diagnostics")
def api_diagnostics() -> dict[str, Any]:
    cfg = load_config()
    cached = [
        {
            "id": m.get("id"),
            "license": m.get("license"),
            "commercial_ok": bool(m.get("commercial_ok", False)),
            "disk_size_human": m.get("disk_size_human"),
        }
        for m in scan_hf_cache(omlx_online=False)
        if m.get("downloaded")
    ]
    disk_info = dict(get_disk_space_info())
    if "path" in disk_info and isinstance(disk_info["path"], str):
        disk_info["path"] = _scrub_diagnostics_text(disk_info["path"])
    return {
        "versions": get_app_versions(),
        "machine": get_machine_info(),
        "memory": get_memory_telemetry(),
        "disk": disk_info,
        "runtimes": get_runtimes_status(),
        "active_port": get_active_port(cfg),
        "offline_lock": bool(cfg.get("offline_lock", True)),
        "commercial_only": bool(cfg.get("commercial_only", False)),
        "cached_models": cached,
        "logs": {
            "studio_app": _tail_log_scrubbed(OUTPUTS_DIR / "studio_app.log", 40),
            "setup": _tail_log_scrubbed(OUTPUTS_DIR / "setup.log", 40),
        },
    }


@app.post("/api/app/check-release")
def api_app_check_release(req: AppUpdateReq | None = None) -> dict[str, Any]:
    _require_online_permission(bool(req and req.allow_online_once), "check GitHub Releases for a newer app version")
    current = str(get_app_versions().get("studio_version") or APP_VERSION)
    url = "https://api.github.com/repos/dgooding/ai-media-studio-2/releases/latest"
    try:
        with httpx.Client(
            timeout=6.0,
            trust_env=False,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "AI-Media-Studio"},
        ) as client:
            resp = client.get(url)
            resp.raise_for_status()
            payload = resp.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not check releases: {exc}") from exc

    latest = str(payload.get("tag_name") or "").strip().lstrip("vV") or current
    # Fail-closed asset selection: only the exact canonical release asset names are
    # accepted. Never fall back to "first .dmg / any .sha256".
    dmg_name = f"AI-Media-Studio-{latest}-arm64.dmg"
    sha_name = f"{dmg_name}.sha256"
    dmg_url = None
    sha256_url = None
    for asset in payload.get("assets") or []:
        name = str(asset.get("name") or "")
        if name == dmg_name and not dmg_url:
            dmg_url = asset.get("browser_download_url")
        elif name == sha_name and not sha256_url:
            sha256_url = asset.get("browser_download_url")
    return {
        "current_version": current,
        "latest_version": latest,
        "update_available": _parse_semver_tuple(latest) > _parse_semver_tuple(current),
        "release_url": payload.get("html_url") or "",
        "dmg_url": dmg_url,
        "sha256_url": sha256_url,
        "release_notes": str(payload.get("body") or "")[:600],
    }


@app.post("/api/app/download-release")
def api_app_download_release(req: DownloadReleaseReq) -> dict[str, Any]:
    _require_online_permission(req.allow_online_once, "download verified app release DMG from GitHub")
    if not (req.dmg_url or "").strip():
        raise HTTPException(status_code=404, detail="Release DMG asset not found for this version.")
    try:
        dmg_url = _validate_release_url(req.dmg_url)
        sha_url = _validate_release_url(req.sha256_url) if req.sha256_url else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Fail-closed asset checks: canonical DMG name + matching .sha256 asset required.
    dmg_asset_name = Path(urlparse(dmg_url).path).name
    if not re.fullmatch(r"AI-Media-Studio-\d+\.\d+\.\d+-arm64\.dmg", dmg_asset_name):
        raise HTTPException(
            status_code=404,
            detail="Release DMG asset not found: expected AI-Media-Studio-<version>-arm64.dmg.",
        )
    if not sha_url:
        raise HTTPException(
            status_code=400,
            detail="Release checksum asset (.sha256) is required; refusing to download an unverified DMG.",
        )
    if Path(urlparse(sha_url).path).name != f"{dmg_asset_name}.sha256":
        raise HTTPException(
            status_code=400,
            detail="Checksum asset does not match the requested DMG (expected <dmg-name>.sha256).",
        )

    updates_dir = OUTPUTS_DIR / "updates"
    updates_dir.mkdir(parents=True, exist_ok=True)
    raw_name = Path(urlparse(dmg_url).path).name or "AI-Media-Studio-update.dmg"
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name)
    if not safe_name.lower().endswith(".dmg"):
        safe_name += ".dmg"
    dest = updates_dir / safe_name
    tmp = updates_dir / f".{safe_name}.{uuid.uuid4().hex[:8]}.part"

    digest = hashlib.sha256()
    size_bytes = 0
    verified = False
    try:
        with httpx.Client(
            timeout=60.0,
            follow_redirects=True,
            max_redirects=5,
            trust_env=False,
            event_hooks={"response": [_check_release_redirect]},
        ) as client:
            sr = client.get(sha_url)
            sr.raise_for_status()
            sha_text = sr.text.strip()
            expected_sha = sha_text.split()[0].lower() if sha_text else ""
            if not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
                raise HTTPException(
                    status_code=422,
                    detail="Release checksum file is empty or malformed; refusing to install.",
                )
            with client.stream("GET", dmg_url) as r:
                r.raise_for_status()
                with tmp.open("wb") as fh:
                    for chunk in r.iter_bytes(chunk_size=1024 * 256):
                        if not chunk:
                            continue
                        size_bytes += len(chunk)
                        if size_bytes > 250 * 1024 * 1024:
                            raise HTTPException(status_code=413, detail="Release DMG exceeds 250 MB safety limit.")
                        digest.update(chunk)
                        fh.write(chunk)
        actual_sha = digest.hexdigest().lower()
        if actual_sha != expected_sha:
            tmp.unlink(missing_ok=True)
            raise HTTPException(
                status_code=422,
                detail=f"SHA-256 verification failed (expected {expected_sha[:12]}…, got {actual_sha[:12]}…).",
            )
        verified = True
        os.replace(tmp, dest)
    except HTTPException:
        tmp.unlink(missing_ok=True)
        raise
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        raise HTTPException(status_code=502, detail=f"Release download failed: {exc}") from exc

    if req.reveal and dest.is_file():
        subprocess.Popen(["open", "-R", str(dest)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {
        "path": str(dest),
        "sha256": actual_sha,
        "verified": verified,
        "size_bytes": size_bytes,
    }


@app.post("/api/app/update")
def api_app_update(req: AppUpdateReq | None = None) -> dict[str, Any]:
    _require_online_permission(bool(req and req.allow_online_once), "update AI Media Studio and MLX engines")
    try:
        return {"job_id": start_app_update_job()}
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/status")
def api_status() -> dict[str, Any]:
    cfg = load_config()
    safe_cfg = {k: v for k, v in cfg.items() if k != "omlx_admin_token"}
    return {
        "config": safe_cfg,
        "security": {
            "offline_lock": bool(safe_cfg.get("offline_lock", True)),
            "loopback_only": True,
            "csp_enforced": True,
            "telemetry_disabled": True,
        },
        "memory": get_memory_telemetry(),
        "machine": get_machine_info(),
        "runtimes": get_runtimes_status(),
        "disk": get_disk_space_info(),
        "active_port": get_active_port(cfg),
        "omlx": get_omlx_status(timeout=1.5),
        "active_job": JOB_MANAGER.get_active_job(),
        "queue": JOB_MANAGER.get_queue(),
        "hf_token_present": check_hf_token(),
    }


@app.post("/api/config")
def api_update_config(req: ConfigUpdate) -> dict[str, Any]:
    cfg = load_config()
    if req.offline_lock is not None:
        cfg["offline_lock"] = bool(req.offline_lock)
    if req.auto_offload_omlx is not None:
        cfg["auto_offload_omlx"] = bool(req.auto_offload_omlx)
    if req.ltx_default_quant in ("q8", "q4"):
        cfg["ltx_default_quant"] = req.ltx_default_quant
    if req.ltx_low_ram is not None:
        cfg["ltx_low_ram"] = bool(req.ltx_low_ram)
    if req.mlx_low_ram is not None:
        cfg["mlx_low_ram"] = bool(req.mlx_low_ram)
    if req.mlx_cache_limit_gb is not None:
        cfg["mlx_cache_limit_gb"] = max(1, min(32, int(req.mlx_cache_limit_gb)))
    if req.commercial_only is not None:
        cfg["commercial_only"] = bool(req.commercial_only)
    if req.outputs_dir is not None:
        try:
            cfg["outputs_dir"] = validate_user_dir(req.outputs_dir)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if req.hf_home is not None:
        try:
            cfg["hf_home"] = validate_user_dir(req.hf_home)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"config": save_config(cfg)}


@app.get("/api/storage/summary")
def api_storage_summary() -> dict[str, Any]:
    return get_storage_summary()


@app.post("/api/storage/reclaim")
def api_storage_reclaim(req: ReclaimStorageReq) -> dict[str, Any]:
    try:
        return reclaim_storage(req.targets)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/omlx/offload")
def api_omlx_offload() -> dict[str, Any]:
    return offload_omlx_if_needed(required_gb=999.0, force=True, keep_small_llm=False)


@app.post("/api/omlx/restore")
def api_omlx_restore() -> dict[str, Any]:
    return restore_omlx_after_offload("cli_stop")


@app.get("/api/models")
def api_models() -> dict[str, Any]:
    omlx_up = get_omlx_status(timeout=0.6).get("online", True)
    models = scan_hf_cache(omlx_online=omlx_up)
    return {
        "models": models,
        "cache_summary": get_cache_summary(models),
        "hf_token_present": check_hf_token(),
    }


@app.delete("/api/models/cache")
def api_delete_model_cache(repo_id: str = Query(...)) -> dict[str, Any]:
    if JOB_MANAGER.get_active_job():
        raise HTTPException(status_code=409, detail="Stop the active render or download before deleting model cache.")
    try:
        deleted = delete_model_cache(repo_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    omlx_up = get_omlx_status(timeout=0.6).get("online", True)
    models = scan_hf_cache(omlx_online=omlx_up)
    return {
        "deleted": deleted,
        "models": models,
        "cache_summary": get_cache_summary(models),
    }


@app.post("/api/models/custom")
def api_add_custom_model(req: CustomModelReq) -> dict[str, Any]:
    try:
        item = add_custom_model(
            repo_id=req.repo_id,
            filename=req.filename,
            family=req.family,
            entry_type=req.entry_type,
            name=req.name,
        )
        omlx_up = get_omlx_status(timeout=0.6).get("online", True)
        return {"item": item, "models": scan_hf_cache(omlx_online=omlx_up)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/models/discover")
def api_discover_models(req: DiscoverModelsReq) -> dict[str, Any]:
    _require_online_permission(req.allow_online_once, "scan Hugging Face Hub for new models")
    omlx_up = get_omlx_status(timeout=0.6).get("online", True)
    results = discover_hf_models(
        preset=req.preset,
        query=req.query,
        limit=req.limit,
        omlx_online=omlx_up,
    )
    return {"results": results}


@app.post("/api/models/import")
def api_import_model(entry: dict[str, Any]) -> dict[str, Any]:
    for key in ("repo_id", "id"):
        val = entry.get(key)
        if val is not None and (not isinstance(val, str) or ".." in val):
            raise HTTPException(status_code=400, detail=f"Invalid {key}")
    engine = entry.get("engine")
    if engine is not None and engine != "" and engine not in {"hf", "ltx-2-mlx", "ml-sharp", "mlx-gen"}:
        raise HTTPException(status_code=400, detail=f"Invalid engine: {engine}")
    role = entry.get("role")
    if role is not None and role != "" and role not in {"checkpoint", "lora", "text_encoder", "upscaler"}:
        raise HTTPException(status_code=400, detail=f"Invalid role: {role}")
    try:
        item = import_discovered_model(entry)
        omlx_up = get_omlx_status(timeout=0.6).get("online", True)
        return {"item": item, "models": scan_hf_cache(omlx_online=omlx_up)}
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/engines/install")
def api_engines_install(req: EngineInstallReq) -> dict[str, Any]:
    _require_online_permission(req.allow_online_once, f"install local engine ({req.engine})")
    try:
        job_id = start_engine_install_job(req.engine)
        return _job_start_response(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except InsufficientDiskSpaceError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/download")
def api_download(req: DownloadReq) -> dict[str, Any]:
    _require_online_permission(req.allow_online_once, "download model weights from Hugging Face")
    try:
        job_id = start_download_job(req.repo_id)
        return _job_start_response(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except InsufficientDiskSpaceError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/presets")
def api_presets() -> dict[str, Any]:
    return get_presets_grouped()


@app.get("/api/presets/custom")
def api_custom_presets() -> dict[str, Any]:
    return {"presets": load_custom_presets()}


@app.post("/api/presets/custom")
def api_add_custom_preset(req: CustomPresetReq) -> dict[str, Any]:
    try:
        item = add_custom_preset(req.name, req.style_prompt)
        return {"item": item, "presets": load_custom_presets()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/presets/custom/{preset_id}")
def api_delete_custom_preset(preset_id: str) -> dict[str, Any]:
    deleted = delete_custom_preset(preset_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Custom look not found")
    return {"deleted": True, "presets": load_custom_presets()}


@app.post("/api/hf-token")
def api_save_hf_token(req: HfTokenReq) -> dict[str, Any]:
    try:
        present = save_hf_token(req.token)
        return {"hf_token_present": present}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/hf-token")
def api_delete_hf_token() -> dict[str, Any]:
    delete_hf_token()
    return {"hf_token_present": check_hf_token()}


@app.post("/api/outputs/reveal")
def api_reveal_output(req: RevealOutputReq) -> dict[str, Any]:
    resolved = _resolve_studio_media_path(req.path)
    p = Path(resolved).expanduser().resolve()
    outputs_root = OUTPUTS_DIR.resolve()
    if outputs_root not in p.parents or not p.is_file():
        raise HTTPException(status_code=400, detail="Path must be an existing file inside outputs/.")
    subprocess.Popen(["open", "-R", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"revealed": True, "path": str(p)}


@app.post("/api/enhance")
def api_enhance(req: EnhanceReq) -> dict[str, Any]:
    return enhance_prompt_local(
        raw_prompt=req.raw_prompt,
        media_type=req.media_type,
        sync_audio=req.sync_audio,
        style_hint=req.style_hint,
        preset_id=req.preset_id,
    )


@app.post("/api/qwen/i2v-motion")
def api_qwen_i2v_motion(req: QwenI2VMotionReq) -> dict[str, Any]:
    resolved = _resolve_studio_media_path(req.image_path)
    return suggest_i2v_motion_local(
        image_path=resolved,
        user_hint=req.user_hint,
        sync_audio=req.sync_audio,
    )


@app.post("/api/qwen/inspect")
def api_qwen_inspect(req: QwenInspectReq) -> dict[str, Any]:
    resolved = _resolve_studio_media_path(req.media_path)
    return inspect_output_local(media_path=resolved, original_prompt=req.original_prompt)


@app.post("/api/qwen/recommend")
def api_qwen_recommend(req: QwenRecommendReq) -> dict[str, Any]:
    return recommend_settings_local(req.idea, scan_hf_cache())


@app.post("/api/qwen/diagnose-photo")
def api_qwen_diagnose_photo(req: QwenDiagnosePhotoReq) -> dict[str, Any]:
    resolved = _resolve_studio_media_path(req.image_path)
    return diagnose_photo_local(resolved, req.preset)


@app.post("/api/scene/plan")
def api_scene_plan(req: ScenePlanReq) -> dict[str, Any]:
    return plan_scene_beats_local(req.brief, req.preset, req.count)


@app.post("/api/scene/angles-from-photo")
def api_scene_angles_from_photo(req: SceneAnglesReq) -> dict[str, Any]:
    resolved = _resolve_studio_media_path(req.image_path)
    return plan_angles_from_photo_local(resolved, req.extra_hint)


@app.post("/api/world/generate")
def api_world_generate(req: WorldGenReq) -> dict[str, Any]:
    try:
        resolved = _resolve_studio_media_path(req.input_image)
        job_id = start_world_3d_job(input_image=str(resolved), device=req.device)
        return _job_start_response(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/world/export-video")
async def api_world_export_video(req: WorldFlythroughReq) -> dict[str, Any]:
    _acquire_world_op_lock()
    try:
        return await asyncio.to_thread(
            export_world_flythrough_mp4,
            req.frames,
            fps=req.fps,
            prompt=req.prompt,
            source_world_id=req.source_world_id,
        )
    except FlythroughPayloadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Fly-through export failed: {exc}") from exc
    finally:
        _WORLD_OP_LOCK.release()


_VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".avif", ".bmp", ".tif", ".tiff", ".gif"}
_SPLAT_EXTS = {".ply", ".spz"}


def _probe_and_extract_video_frames(video_path: Path) -> dict[str, Any]:
    """Validate a video file via ffmpeg, parse duration, and extract first & last PNG frames."""
    ffmpeg_bin = _find_ffmpeg()
    first_png = UPLOADS_DIR / f"{video_path.stem}_first.png"
    last_png = UPLOADS_DIR / f"{video_path.stem}_last.png"

    # Extract first frame (also proves the file is a decodable video)
    r_first = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-y", "-i", str(video_path), "-frames:v", "1", str(first_png)],
        capture_output=True,
        text=True,
        timeout=25,
    )
    if r_first.returncode != 0 or not first_png.is_file() or first_png.stat().st_size == 0:
        first_png.unlink(missing_ok=True)
        last_png.unlink(missing_ok=True)
        raise ValueError("Uploaded file is not a valid or decodable video.")

    with Image.open(first_png) as im:
        width, height = im.size
    if width <= 0 or height <= 0:
        first_png.unlink(missing_ok=True)
        raise ValueError("Video has invalid dimensions.")

    duration_sec = 0.0
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r_first.stderr or "")
    if m_dur:
        duration_sec = round(int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3)), 2)

    fps = 24.0
    m_fps = re.search(r"(\d+(?:\.\d+)?)\s*fps", r_first.stderr or "")
    if m_fps:
        try:
            fps = max(1.0, float(m_fps.group(1)))
        except ValueError:
            pass

    seek_t = max(0.0, duration_sec - 0.12) if duration_sec > 0.25 else 0.0
    if seek_t > 0:
        subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{seek_t:.2f}", "-i", str(video_path), "-frames:v", "1", str(last_png)],
            capture_output=True,
            text=True,
            timeout=25,
        )
    if not last_png.is_file() or last_png.stat().st_size == 0:
        subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-sseof", "-0.15", "-i", str(video_path), "-update", "1", str(last_png)],
            capture_output=True,
            text=True,
            timeout=25,
        )
    if not last_png.is_file() or last_png.stat().st_size == 0:
        shutil.copy2(first_png, last_png)

    return {
        "width": int(width),
        "height": int(height),
        "duration_sec": duration_sec,
        "fps": round(fps, 2),
        "first_frame_path": str(first_png),
        "first_frame_url": f"/outputs/uploads/{first_png.name}",
        "last_frame_path": str(last_png),
        "last_frame_url": f"/outputs/uploads/{last_png.name}",
    }


def _transcode_video_to_mp4(src: Path, dst: Path) -> None:
    """Fast local transcode/remux of uploaded video into browser-playable H.264 MP4."""
    ffmpeg_bin = _find_ffmpeg()
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".mp4":
        r_copy = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-c", "copy", "-movflags", "+faststart", str(dst)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if r_copy.returncode == 0 and dst.is_file() and dst.stat().st_size > 0:
            return
    # Try hardware VideoToolbox first, fall back to libx264
    r_vt = subprocess.run(
        [
            ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:v", "h264_videotoolbox", "-b:v", "8M", "-allow_sw", "1",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(dst),
        ],
        capture_output=True,
        text=True,
        timeout=180,
    )
    if r_vt.returncode == 0 and dst.is_file() and dst.stat().st_size > 0:
        return
    subprocess.run(
        [
            ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:v", "libx264", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(dst),
        ],
        capture_output=True,
        text=True,
        timeout=180,
        check=True,
    )


def _prune_old_uploads(prefix: str = "upload_", keep: int = 50) -> None:
    if keep <= 0:
        return
    referenced, ok = collect_referenced_upload_paths()
    if not ok:
        return
    uploads_root = UPLOADS_DIR.resolve()
    candidates: list[tuple[float, Path]] = []
    for f in UPLOADS_DIR.glob(f"{prefix}*"):
        try:
            if f.is_symlink() or not f.is_file():
                continue
            rp = f.resolve()
            if uploads_root not in rp.parents:
                continue
            if rp in referenced:
                continue
            candidates.append((f.stat().st_mtime, f))
        except OSError:
            continue
    for _, stale in sorted(candidates, key=lambda pair: pair[0])[:-keep]:
        try:
            stale.unlink(missing_ok=True)
        except OSError:
            continue


@app.post("/api/upload/batch")
async def api_upload_batch(files: list[UploadFile] = File(...)) -> dict[str, Any]:
    """Upload a walkthrough video (.mp4/.mov/.webm/.mkv/.avi) or room photos (incl. HEIC) for 360° reconstruction."""
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded.")
    if len(files) > 120:
        raise HTTPException(status_code=400, detail="Maximum 120 files per batch.")

    video_path: str | None = None
    photo_paths: list[str] = []
    created_paths: list[Path] = []
    try:
        for uf in files:
            ext = Path(uf.filename or "").suffix.lower()
            is_video = ext in _VIDEO_EXTS
            is_img = ext in _IMAGE_EXTS
            if not (is_video or is_img):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Unsupported file type: {ext or '(none)'}. "
                        f"Accepted videos: {_format_ext_list(_VIDEO_EXTS)}. "
                        f"Accepted photos: {_format_ext_list(_IMAGE_EXTS)}."
                    ),
                )
            limit = MAX_VIDEO_UPLOAD_BYTES if is_video else MAX_UPLOAD_BYTES
            dest = UPLOADS_DIR / f"room_{uuid.uuid4().hex[:10]}{ext}"
            total = 0
            try:
                with dest.open("wb") as out_fh:
                    while True:
                        chunk = await uf.read(1024 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > limit:
                            raise HTTPException(
                                status_code=413,
                                detail=(
                                    f"Uploaded file exceeds the {_limit_mb_label(limit)} limit for "
                                    f"{'video' if is_video else 'photo'} uploads."
                                ),
                            )
                        out_fh.write(chunk)
                if total == 0:
                    raise HTTPException(
                        status_code=400,
                        detail="Empty upload: the file contains no data. Choose a non-empty file and try again.",
                    )
            except Exception:
                dest.unlink(missing_ok=True)
                raise

            if is_video:
                try:
                    info = await asyncio.to_thread(_probe_and_extract_video_frames, dest)
                    # Clean up probe frames right away for room batch uploads
                    Path(info["first_frame_path"]).unlink(missing_ok=True)
                    Path(info["last_frame_path"]).unlink(missing_ok=True)
                except ValueError as exc:
                    dest.unlink(missing_ok=True)
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                video_path = str(dest)
                created_paths.append(dest)
            else:
                if ext in {".heic", ".heif", ".avif", ".bmp", ".tif", ".tiff", ".gif"}:
                    try:
                        converted = await asyncio.to_thread(_convert_image_upload_to_png, dest)
                        created_paths.append(converted)
                        photo_paths.append(str(converted))
                    except ValueError as exc:
                        dest.unlink(missing_ok=True)
                        raise HTTPException(status_code=400, detail=str(exc)) from exc
                else:
                    try:
                        await asyncio.to_thread(_verify_image_file, dest)
                    except Exception as exc:
                        dest.unlink(missing_ok=True)
                        raise HTTPException(status_code=400, detail="Uploaded file is not a valid image.") from exc
                    created_paths.append(dest)
                    photo_paths.append(str(dest))
    except Exception:
        for p in created_paths:
            p.unlink(missing_ok=True)
        raise
    return {"video_path": video_path, "photo_paths": photo_paths, "count": len(photo_paths) + (1 if video_path else 0)}


@app.post("/api/upload/video")
async def api_upload_video(
    file: UploadFile = File(...),
    import_to_library: bool = Query(default=False),
) -> dict[str, Any]:
    """Upload a video clip (.mp4/.mov/.m4v/.webm/.mkv/.avi), extract first/last frames, and optionally save to Library."""
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    raw_name = sanitize_filename(file.filename or "video.mp4", fallback="video.mp4")
    ext = Path(raw_name).suffix.lower()
    if ext not in _VIDEO_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported video format '{ext or '(none)'}'. Supported: MP4, MOV, M4V, WebM, MKV, AVI.",
        )
    dest = UPLOADS_DIR / f"video_{uuid.uuid4().hex[:10]}{ext}"
    written = 0
    first = True
    try:
        while chunk := await file.read(1024 * 1024):
            written += len(chunk)
            if written > MAX_VIDEO_UPLOAD_BYTES:
                dest.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"Video exceeds the {_limit_mb_label(MAX_VIDEO_UPLOAD_BYTES)} limit.",
                )
            await asyncio.to_thread(_write_upload_chunk, dest, chunk, "wb" if first else "ab")
            first = False
        if first:
            dest.unlink(missing_ok=True)
            raise HTTPException(
                status_code=400,
                detail="Empty video upload: the file contains no data. Choose a non-empty video file and try again.",
            )
        probe = await asyncio.to_thread(_probe_and_extract_video_frames, dest)
    except HTTPException:
        raise
    except ValueError as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Video upload failed.") from exc

    history_item: dict[str, Any] | None = None
    if import_to_library:
        item_id = uuid.uuid4().hex[:10]
        lib_mp4 = OUTPUTS_DIR / f"vid_import_{item_id}.mp4"
        try:
            await asyncio.to_thread(_transcode_video_to_mp4, dest, lib_mp4)
            history_item = {
                "id": item_id,
                "media_type": "video",
                "mode": "import",
                "engine": "import",
                "prompt": f"Imported Video ({Path(raw_name).stem})",
                "model": "Uploaded Video",
                "sync_audio": False,
                "draft_preview": False,
                "width": probe["width"],
                "height": probe["height"],
                "frames": int(round((probe["duration_sec"] or 0.0) * (probe["fps"] or 24.0))),
                "fps": int(round(probe["fps"] or 24.0)),
                "seed": 0,
                "output_path": str(lib_mp4),
                "output_url": f"/outputs/{lib_mp4.name}",
                "render_time_sec": 0.0,
                "render_time_min": 0.0,
                "machine": get_machine_info(),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            save_history_item(history_item)
        except Exception:
            lib_mp4.unlink(missing_ok=True)
            raise

    await asyncio.to_thread(_prune_old_uploads, "video_", 40)
    size_bytes = dest.stat().st_size
    return {
        "video_path": str(dest),
        "video_url": f"/outputs/uploads/{dest.name}",
        "filename": dest.name,
        "original_name": raw_name,
        "width": probe["width"],
        "height": probe["height"],
        "duration_sec": probe["duration_sec"],
        "fps": probe["fps"],
        "first_frame_path": probe["first_frame_path"],
        "first_frame_url": probe["first_frame_url"],
        "last_frame_path": probe["last_frame_path"],
        "last_frame_url": probe["last_frame_url"],
        "file_size_bytes": size_bytes,
        "file_size_mb": round(size_bytes / (1024 * 1024), 2),
        "history_item": history_item,
    }


@app.post("/api/import/media")
async def api_import_media(file: UploadFile = File(...)) -> dict[str, Any]:
    """Unified importer for Library / Gallery: accepts images (incl. HEIC), videos, or .PLY/.SPZ 3D splats."""
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    raw_name = sanitize_filename(file.filename or "media", fallback="media")
    ext = Path(raw_name).suffix.lower()

    if ext in _SPLAT_EXTS:
        item = await api_world_import_splat(file)
        return {"media_type": "world_3d", "item": item}

    if ext in _VIDEO_EXTS:
        res = await api_upload_video(file, import_to_library=True)
        return {"media_type": "video", "item": res["history_item"], "upload": res}

    if ext in _IMAGE_EXTS or not ext:
        up = await api_upload(file)
        src = Path(up["path"])
        item_id = uuid.uuid4().hex[:10]
        out_ext = src.suffix.lower() if src.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} else ".png"
        dst = OUTPUTS_DIR / f"img_import_{item_id}{out_ext}"
        shutil.copy2(src, dst)
        item = {
            "id": item_id,
            "media_type": "image",
            "mode": "import",
            "engine": "import",
            "prompt": f"Imported Photo ({Path(raw_name).stem})",
            "model": "Uploaded Photo",
            "draft_preview": False,
            "width": up["width"],
            "height": up["height"],
            "seed": 0,
            "output_path": str(dst),
            "output_url": f"/outputs/{dst.name}",
            "render_time_sec": 0.0,
            "render_time_min": 0.0,
            "machine": get_machine_info(),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        save_history_item(item)
        return {"media_type": "image", "item": item, "upload": up}

    raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")


@app.post("/api/generate/video-extend")
def api_generate_video_extend(req: VideoExtendReq) -> dict[str, Any]:
    """Extend an uploaded/library video by generating a smooth I2V continuation and stitching with ffmpeg."""
    try:
        resolved = str(_resolve_studio_media_path(req.video_path))
        job_id = start_video_extend_job(
            video_path=resolved,
            prompt=req.prompt,
            model=req.model,
            sync_audio=req.sync_audio,
            draft_preview=req.draft_preview,
            extend_sec=req.extend_sec,
            seed=req.seed,
        )
        return _job_start_response(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/world/import-splat")
async def api_world_import_splat(file: UploadFile = File(...)) -> dict[str, Any]:
    """Import any .ply or .spz 3D Gaussian Splat directly into the library & viewer."""
    ext = Path(file.filename or "").suffix.lower()
    if ext not in {".ply", ".spz"}:
        raise HTTPException(status_code=400, detail="Only .ply and .spz Gaussian Splat files are supported.")
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = UPLOADS_DIR / f"splat_{uuid.uuid4().hex[:10]}{ext}"
    total = 0
    try:
        with tmp.open("wb") as fh:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_SPLAT_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Splat file exceeds 500 MB limit.")
                fh.write(chunk)
        return await asyncio.to_thread(import_splat_file, tmp, Path(file.filename or "splat").stem)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        tmp.unlink(missing_ok=True)


@app.post("/api/world/convert-spz")
async def api_world_convert_spz(req: SplatPathReq) -> dict[str, Any]:
    _acquire_world_op_lock()
    try:
        resolved = _resolve_world_splat_media_path(req.splat_path)
        return await asyncio.to_thread(convert_splat_to_spz, resolved)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"SPZ conversion failed: {exc}") from exc
    finally:
        _WORLD_OP_LOCK.release()


@app.post("/api/world/clean")
async def api_world_clean(req: SplatPathReq) -> dict[str, Any]:
    _acquire_world_op_lock()
    try:
        resolved = _resolve_world_splat_media_path(req.splat_path)
        return await asyncio.to_thread(
            clean_splat_file,
            resolved,
            level_floor=req.level_floor,
            prune_floaters=req.prune_floaters,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Splat cleanup failed: {exc}") from exc
    finally:
        _WORLD_OP_LOCK.release()


@app.post("/api/world/build-room")
def api_world_build_room(req: Room360BuildReq) -> dict[str, Any]:
    try:
        v_path = str(_resolve_studio_media_path(req.video_path)) if req.video_path else None
        p_paths = [str(_resolve_studio_media_path(p)) for p in (req.photo_paths or [])]
        job_id = start_room360_job(
            video_path=v_path,
            photo_paths=p_paths,
            quality=req.quality,
            room_name=req.room_name,
        )
        return _job_start_response(job_id)
    except InsufficientDiskSpaceError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/world/build-panorama-room")
def api_world_build_panorama_room(req: PanoramaRoomReq) -> dict[str, Any]:
    """Build an enclosed 360° room from a single equirectangular panorama."""
    try:
        resolved = str(_resolve_studio_media_path(req.image_path))
        job_id = start_panorama_room_job(
            image_path=resolved,
            quality=req.quality,
            room_name=req.room_name,
            face_size=req.face_size,
        )
        return _job_start_response(job_id)
    except InsufficientDiskSpaceError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/scene/beat-image")
def api_scene_beat_image(req: SceneBeatImageReq) -> dict[str, Any]:
    try:
        resolved_refs = [str(_resolve_studio_media_path(p)) for p in req.reference_images if p.strip()]
        prompt_to_send = (
            camera_angle_delta_prompt(req.prompt, req.shot, subject_summary=req.subject_summary)
            if resolved_refs
            else req.prompt
        )
        job_id = start_image_job(
            prompt=prompt_to_send,
            model=req.model,
            lora=req.lora,
            lora_scale=req.lora_scale,
            reference_images=resolved_refs,
            draft_preview=req.draft_preview,
            width=req.width,
            height=req.height,
            steps=req.steps,
            seed=req.seed,
            i2i_mode=req.i2i_mode,
            quantize=req.quantize,
            negative_prompt=req.negative_prompt,
            image_strength=req.image_strength,
            guidance=req.guidance,
        )
        return _job_start_response(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/scene/render")
def api_scene_render(req: SceneRenderReq) -> dict[str, Any]:
    if len(req.keyframes) < 2:
        raise HTTPException(status_code=400, detail="Add at least 2 shot images before rendering a dynamic scene.")
    try:
        kfs: list[dict[str, Any]] = []
        for kf in req.keyframes:
            resolved = str(_resolve_studio_media_path(kf.path))
            binding = kf.binding if kf.binding in {"auto", "replace", "guide"} else "guide"
            kfs.append(
                {
                    "path": resolved,
                    "frame": str(kf.frame),
                    "strength": float(kf.strength),
                    "binding": binding,
                }
            )
        segs = [s.strip() for s in req.segments if s and s.strip()]
        if req.mode == "cuts":
            job_id = start_scene_cuts_job(
                prompt=req.prompt,
                model=req.model,
                keyframes=kfs,
                segments=segs,
                sync_audio=req.sync_audio,
                draft_preview=req.draft_preview,
                width=req.width,
                height=req.height,
                frames_per_cut=49 if req.draft_preview else 73,
                seed=req.seed,
            )
        else:
            job_id = start_video_job(
                prompt=req.prompt or " | ".join(segs) or "Smooth dynamic camera movement connecting the keyframes",
                model=req.model,
                keyframes=kfs,
                segments=segs,
                sync_audio=req.sync_audio,
                draft_preview=req.draft_preview,
                width=req.width,
                height=req.height,
                frames=req.frames,
                seed=req.seed,
            )
        return _job_start_response(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/enhance/photo")
def api_enhance_photo(req: EnhancePhotoReq) -> dict[str, Any]:
    try:
        resolved = _resolve_studio_media_path(req.input_image)
        job_id = start_enhance_job(
            input_image=str(resolved),
            mode=req.mode,
            scale=req.scale,
            preset=req.preset,
            detail_boost=req.detail_boost,
            denoise_strength=req.denoise_strength,
            color_boost=req.color_boost,
            ai_strength=req.ai_strength,
            prompt=req.prompt,
            use_qwen_vision=req.use_qwen_vision,
            seed=req.seed,
        )
        return _job_start_response(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _verify_image_file(path: Path) -> tuple[int, int]:
    with Image.open(path) as im:
        width, height = ImageOps.exif_transpose(im).size
    if width <= 0 or height <= 0:
        raise ValueError("Invalid image dimensions")
    return width, height


def _convert_image_upload_to_png(dest: Path) -> Path:
    """Convert non-native image formats (HEIC/HEIF/AVIF/BMP/TIFF/GIF) to PNG using PIL or macOS sips."""
    png_dest = dest.with_suffix(".png")
    try:
        with Image.open(dest) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGBA" if im.mode in ("RGBA", "LA", "PA") else "RGB")
            rgb.save(png_dest, format="PNG")
        if png_dest != dest:
            dest.unlink(missing_ok=True)
        return png_dest
    except Exception as pil_exc:
        sips = shutil.which("sips") or "/usr/bin/sips"
        if Path(sips).is_file():
            res = subprocess.run(
                [sips, "-s", "format", "png", str(dest), "--out", str(png_dest)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if res.returncode == 0 and png_dest.is_file() and png_dest.stat().st_size > 0:
                try:
                    _verify_image_file(png_dest)
                    if png_dest != dest:
                        dest.unlink(missing_ok=True)
                    return png_dest
                except Exception:
                    png_dest.unlink(missing_ok=True)
        png_dest.unlink(missing_ok=True)
        raise ValueError(f"Uploaded file is not a valid image: {pil_exc}") from pil_exc


def _validate_and_prune_upload(dest: Path) -> tuple[Path, int, int, int]:
    """Blocking image validation (with HEIC/TIFF/BMP conversion) & upload pruning run inside a threadpool."""
    final_dest = dest
    ext = dest.suffix.lower()
    if ext in {".png", ".jpg", ".jpeg", ".webp"}:
        try:
            width, height = _verify_image_file(dest)
        except Exception:
            # Handle mislabeled HEIC/HEIF files (e.g. iOS Photos drag/drop)
            head = dest.read_bytes()[:32]
            if any(tag in head for tag in (b"ftypheic", b"ftypmif1", b"ftypheix", b"ftyphevc", b"ftypavif")):
                final_dest = _convert_image_upload_to_png(dest)
                width, height = _verify_image_file(final_dest)
            else:
                raise
    else:
        final_dest = _convert_image_upload_to_png(dest)
        width, height = _verify_image_file(final_dest)
    size_bytes = final_dest.stat().st_size
    _prune_old_uploads("upload_", 50)
    return final_dest, size_bytes, width, height


def _write_upload_chunk(dest: Path, chunk: bytes, mode: str) -> None:
    with dest.open(mode) as out:
        out.write(chunk)


@app.post("/api/upload")
async def api_upload(file: UploadFile = File(...)) -> dict[str, Any]:
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    raw_name = sanitize_filename(file.filename or "keyframe.png", fallback="keyframe.png")
    suffix = Path(raw_name).suffix.lower()
    if suffix not in _IMAGE_EXTS:
        suffix = ".png"
    dest = UPLOADS_DIR / f"upload_{uuid.uuid4().hex[:10]}{suffix}"
    written = 0
    first = True
    try:
        while chunk := await file.read(1024 * 1024):
            written += len(chunk)
            if written > MAX_UPLOAD_BYTES:
                dest.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"Upload exceeds the {_limit_mb_label(MAX_UPLOAD_BYTES)} limit.",
                )
            await asyncio.to_thread(_write_upload_chunk, dest, chunk, "wb" if first else "ab")
            first = False
        if first:
            dest.unlink(missing_ok=True)
            raise HTTPException(
                status_code=400,
                detail="Empty upload: the file contains no data. Choose a non-empty image file and try again.",
            )
        final_dest, size_bytes, width, height = await asyncio.to_thread(_validate_and_prune_upload, dest)
    except HTTPException:
        raise
    except Exception as exc:
        dest.unlink(missing_ok=True)
        dest.with_suffix(".png").unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is not a valid image (PNG, JPEG, WebP, or HEIC).",
        ) from exc
    size_mb = round(size_bytes / (1024 * 1024), 2)
    return {
        "path": str(final_dest),
        "url": f"/outputs/uploads/{final_dest.name}",
        "filename": final_dest.name,
        "width": width,
        "height": height,
        "file_size_bytes": size_bytes,
        "file_size_mb": size_mb,
    }


@app.post("/api/generate/image")
def api_generate_image(req: ImageGenReq) -> dict[str, Any]:
    try:
        input_img = str(_resolve_studio_media_path(req.input_image)) if req.input_image.strip() else ""
        job_id = start_image_job(
            prompt=req.prompt,
            model=req.model,
            lora=req.lora,
            lora_scale=req.lora_scale,
            draft_preview=req.draft_preview,
            width=req.width,
            height=req.height,
            steps=req.steps,
            seed=req.seed,
            input_image=input_img,
            i2i_mode=req.i2i_mode,
            quantize=req.quantize,
            negative_prompt=req.negative_prompt,
            image_strength=req.image_strength,
            guidance=req.guidance,
            mlx_low_ram=req.mlx_low_ram,
            use_seedvr2_hq=req.use_seedvr2_hq,
            real_camera_finish=req.real_camera_finish,
        )
        return _job_start_response(job_id)
    except InsufficientDiskSpaceError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/generate/video")
def api_generate_video(req: VideoGenReq) -> dict[str, Any]:
    try:
        input_img = str(_resolve_studio_media_path(req.image_path)) if req.image_path.strip() else ""
        end_img = str(_resolve_studio_media_path(req.end_image_path)) if req.end_image_path.strip() else ""
        job_id = start_video_job(
            prompt=req.prompt,
            model=req.model,
            lora=req.lora,
            lora_scale=req.lora_scale,
            sync_audio=req.sync_audio,
            draft_preview=req.draft_preview,
            width=req.width,
            height=req.height,
            duration_sec=req.duration_sec,
            frames=req.frames,
            seed=req.seed,
            image_path=input_img,
            end_image_path=end_img,
            strength=req.strength,
        )
        return _job_start_response(job_id)
    except InsufficientDiskSpaceError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/promote-hq")
def api_promote_hq(req: PromoteHQReq) -> dict[str, Any]:
    try:
        job_id = start_promote_hq_job(req.history_id, use_seedvr2=req.use_seedvr2)
        return _job_start_response(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/security/self-audit")
def api_security_self_audit() -> dict[str, Any]:
    """Verify core privacy/security invariants live offline."""
    import stat as _stat

    cfg = load_config()
    cfg_mode = oct(_stat.S_IMODE(CONFIG_PATH.stat().st_mode)) if CONFIG_PATH.exists() else "missing"
    checks = {
        "offline_lock_enabled": bool(cfg.get("offline_lock", True)),
        "hf_hub_offline_env": os.environ.get("HF_HUB_OFFLINE") == "1",
        "telemetry_disabled": os.environ.get("HF_HUB_DISABLE_TELEMETRY") == "1",
        "config_mode_0600": cfg_mode in {"0o600", "missing"},
        "config_mode": cfg_mode,
        "loopback_host": str(cfg.get("host") or "127.0.0.1") in {"127.0.0.1", "localhost", "::1"},
    }
    checks["all_ok"] = all(
        [
            checks["offline_lock_enabled"],
            checks["hf_hub_offline_env"],
            checks["telemetry_disabled"],
            checks["config_mode_0600"],
            checks["loopback_host"],
        ]
    )
    return checks


@app.get("/api/workspace/export")
def api_workspace_export() -> Response:
    """Export portable workspace settings (zero tokens/secrets)."""
    cfg = load_config()
    safe_cfg = {k: v for k, v in cfg.items() if "token" not in k.lower() and "key" not in k.lower()}
    history = load_history()
    payload = {
        "version": APP_VERSION,
        "config": safe_cfg,
        "custom_presets": load_custom_presets(),
        "favorites": [h.get("id") for h in history if h.get("favorite")],
        "ratings": {h.get("id"): h.get("rating") for h in history if h.get("rating")},
    }
    return Response(
        content=json.dumps(payload, indent=2) + "\n",
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="ai-media-studio-workspace-backup.json"'},
    )


@app.get("/api/models/integrity")
def api_model_integrity(repo_id: str = Query(...)) -> dict[str, Any]:
    return check_model_integrity(repo_id)


@app.get("/api/models/incomplete")
def api_models_incomplete() -> dict[str, Any]:
    items = list_incomplete_downloads()
    return {"items": items, "count": len(items)}


@app.post("/api/models/clean-incomplete")
def api_models_clean_incomplete() -> dict[str, Any]:
    if JOB_MANAGER.get_active_job():
        raise HTTPException(status_code=409, detail="Stop active render or download before cleaning partial blobs.")
    return clean_incomplete_downloads()


@app.get("/api/stats/eta")
def api_stats_eta(model: str = Query(...), media_type: str = Query(default="")) -> dict[str, Any]:
    return studio_db.get_rolling_eta(model, media_type)


@app.get("/api/jobs/resumable")
def api_jobs_resumable() -> dict[str, Any]:
    return {"items": studio_db.list_pending_jobs()}


@app.post("/api/jobs/resumable/clear")
def api_jobs_resumable_clear() -> dict[str, Any]:
    return {"cleared": studio_db.clear_pending_jobs()}


@app.get("/api/jobs/active-summary")
def api_jobs_active_summary() -> dict[str, Any]:
    active = JOB_MANAGER.get_active_job()
    queue = JOB_MANAGER.get_queue()
    return {
        "busy": bool(active or queue),
        "active_job": (
            {
                "id": active["id"],
                "kind": active.get("kind"),
                "label": active.get("label"),
                "progress": int(active.get("progress") or 0),
            }
            if active
            else None
        ),
        "queue_count": len(queue),
    }


@app.post("/api/jobs/kill")
def api_kill_active_job(clear_queue: bool = Query(default=False)) -> dict[str, Any]:
    return JOB_MANAGER.kill_active_job(clear_queue=clear_queue)


@app.post("/api/jobs/queue/clear")
def api_clear_queue() -> dict[str, Any]:
    return {"cleared": JOB_MANAGER.clear_queue()}


@app.delete("/api/jobs/queue/{job_id}")
def api_cancel_queued_job(job_id: str) -> dict[str, Any]:
    return {"cancelled": JOB_MANAGER.cancel_queued_job(job_id)}


@app.get("/api/jobs/{job_id}")
def api_get_job(job_id: str) -> dict[str, Any]:
    job = JOB_MANAGER.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/api/jobs/{job_id}/events")
async def api_job_events(
    job_id: str,
    request: Request,
    last_event_id: int = Query(default=0, ge=0, le=10**12),
) -> StreamingResponse:
    if not JOB_MANAGER.get_job(job_id):
        raise HTTPException(status_code=404, detail="Job not found")

    hdr = (request.headers.get("last-event-id") or "").strip()
    effective_last = last_event_id
    if len(hdr) <= 18 and hdr.isascii() and hdr.isdigit():
        try:
            effective_last = max(effective_last, int(hdr))
        except ValueError:
            pass

    q = JOB_MANAGER.subscribe(job_id, last_event_id=effective_last)

    async def event_stream():
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15.0)
                    seq = ev.get("seq")
                    prefix = f"id: {seq}\n" if seq is not None else ""
                    yield f"{prefix}data: {json.dumps(ev)}\n\n"
                    if ev.get("type") in ("done", "error", "killed"):
                        break
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield ": keepalive\n\n"
        finally:
            JOB_MANAGER.unsubscribe(job_id, q)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


class HistoryRatingReq(BaseModel):
    rating: int = Field(ge=0, le=5)


class CheckDuplicateReq(BaseModel):
    model: str
    prompt: str
    seed: int = -1
    width: int = 0
    height: int = 0


@app.get("/api/history")
def api_history() -> dict[str, Any]:
    return {"items": load_history()}


@app.get("/api/history/search")
def api_history_search(q: str = Query(default=""), limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    items = load_history()
    query = (q or "").strip()
    if not query:
        return {"items": items[:limit], "engine": "all"}
    try:
        ids = studio_db.search_assets_fts(query, limit=limit)
        if not ids and items:
            studio_db.sync_history_to_db(items)
            ids = studio_db.search_assets_fts(query, limit=limit)
        by_id = {x.get("id"): x for x in items}
        return {"items": [by_id[i] for i in ids if i in by_id], "engine": "fts5"}
    except Exception:
        ql = query.lower()
        return {
            "items": [x for x in items if ql in f"{x.get('prompt','')} {x.get('model','')}".lower()][:limit],
            "engine": "scan",
        }


@app.post("/api/history/check-duplicate")
def api_history_check_duplicate(req: CheckDuplicateReq) -> dict[str, Any]:
    hit = studio_db.find_duplicate_asset(req.model, req.prompt, req.seed, req.width, req.height)
    return {"duplicate": hit is not None, "item": hit}


@app.get("/api/history/trash")
def api_history_trash() -> dict[str, Any]:
    return {"items": list_trash_items()}


@app.post("/api/history/restore/{history_id}")
def api_history_restore(history_id: str) -> dict[str, Any]:
    try:
        return {"item": restore_history_item(history_id)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/history/{history_id}/rating")
def api_history_rating(history_id: str, req: HistoryRatingReq) -> dict[str, Any]:
    try:
        return {"item": set_history_rating(history_id, req.rating)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/history/{history_id}/clone")
def api_history_clone(history_id: str) -> dict[str, Any]:
    try:
        return {"item": clone_history_item(history_id)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/history/{history_id}/favorite")
def api_toggle_history_favorite(history_id: str, req: HistoryFavoriteReq | None = None) -> dict[str, Any]:
    try:
        updated = toggle_history_favorite(history_id, favorite=(req.favorite if req else None))
        return {"item": updated}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/history/export-zip")
def api_export_history_zip(req: HistoryExportZipReq) -> Response:
    try:
        zip_bytes, filename = build_history_export_zip(
            req.ids, include_license_sidecar=req.include_license_sidecar
        )
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/history/{history_id}")
def api_delete_history_item(history_id: str) -> dict[str, Any]:
    try:
        return delete_history_item(history_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


if __name__ == "__main__":
    import uvicorn

    _cfg = load_config()
    _host = str(_cfg.get("host") or "127.0.0.1")
    _preferred = int(_cfg.get("port") or 7860)
    _port = find_available_port(host=_host, preferred=_preferred)
    os.environ["AI_MEDIA_STUDIO_PORT"] = str(_port)
    uvicorn.run("backend:app", host=_host, port=_port)
