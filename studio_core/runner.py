"""Isolated subprocess runner, job manager, history store, and CLI command builders."""

from __future__ import annotations

import asyncio
import base64
import codecs
import glob
import io
import json
import math
import os
import random
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .catalog import _estimate_disk_gb, get_model_entry, scan_hf_cache
from . import db as studio_db
from .config import (
    APP_VERSION,
    HF_HUB_CACHE,
    HISTORY_PATH,
    LTX_BIN,
    METAL_CACHE_DIR,
    MFLUX_GENERATE_BIN,
    MLXGEN_BIN,
    MLXGEN_PYTHON,
    MODELS_DIR,
    OUTPUTS_DIR,
    SHARP_PYTHON,
    SHARP_SCRIPT,
    STUDIO_HOME,
    STUDIO_PYTHON,
    THUMBS_DIR,
    TRASH_DIR,
    UPLOADS_DIR,
    apfs_clone_file,
    atomic_write_json,
    find_ffmpeg_bin,
    get_disk_space_info,
    get_effective_hf_home,
    get_machine_info,
    get_memory_telemetry,
    get_runtimes_status,
    load_config,
    sanitize_filename,
    write_spotlight_comment,
)
from .omlx import diagnose_photo_local, offload_omlx_if_needed, schedule_omlx_restore

MAX_FLYTHROUGH_FRAME_BYTES = 4 * 1024 * 1024
MAX_FLYTHROUGH_TOTAL_BYTES = 128 * 1024 * 1024
_FLYTHROUGH_DATA_URL_RE = re.compile(r"^data:image/(?:jpeg|jpg|png|webp);base64,", re.IGNORECASE)


class FlythroughPayloadTooLargeError(ValueError):
    """Raised when fly-through frame payload exceeds decoded byte limits."""


VALID_CATALOG_ENGINES = {"hf", "ltx-2-mlx", "ml-sharp", "mlx-gen"}
VALID_VIDEO_ENGINES = {"ltx-2-mlx", "mlx-gen"}

_ENGINE_TO_SETUP_KEY = {
    "mlx-gen": "mlxgen",
    "ltx-2-mlx": "ltx",
    "ml-sharp": "sharp",
}
_VALID_INSTALL_ENGINES = {"mlxgen", "ltx", "sharp", "room360", "all"}


class InsufficientDiskSpaceError(Exception):
    """Raised when free disk space is below the estimated requirement."""

    def __init__(self, message: str, *, required_gb: float = 0.0, free_gb: float = 0.0) -> None:
        super().__init__(message)
        self.required_gb = required_gb
        self.free_gb = free_gb


def _preflight_disk_space(required_gb: float, what: str) -> None:
    """Fail fast (HTTP 507 at the route) when a job's scratch/output won't fit."""
    disk = get_disk_space_info(STUDIO_HOME)
    free_gb = float(disk["free_gb"])
    if free_gb < required_gb:
        raise InsufficientDiskSpaceError(
            f"Not enough free disk space to build {what}: need ~{required_gb:.1f} GB, "
            f"only {free_gb:.1f} GB free. Free up space and try again.",
            required_gb=required_gb,
            free_gb=free_gb,
        )


def _snap_div32(val: int, minimum: int = 256) -> int:
    val = max(minimum, int(val))
    return max(minimum, (val // 32) * 32)


def _snap_ltx_frames(frames: int) -> int:
    """LTX-2 requires frame counts satisfying 8*k + 1 (e.g. 25, 33, 49, 73, 97)."""
    frames = max(9, int(frames))
    k = max(1, round((frames - 1) / 8))
    return 8 * k + 1


def _read_image_dims(image_path: str) -> tuple[int, int]:
    """Best-effort keyframe dimensions for I2V aspect matching."""
    if not image_path:
        return 0, 0
    try:
        from PIL import Image

        raw = image_path.strip()
        if raw.startswith("/outputs/"):
            path = OUTPUTS_DIR / raw[len("/outputs/") :]
        else:
            path = Path(raw)
        with Image.open(path.expanduser()) as im:
            return int(im.width), int(im.height)
    except Exception:
        return 0, 0


def _aspect_video_dims(src_w: int, src_h: int, draft_preview: bool) -> tuple[int, int]:
    """Match an I2V keyframe's aspect ratio: short edge ~288 draft / ~704 HQ, long edge capped 512 / 1280."""
    short_edge = 288 if draft_preview else 704
    long_cap = 512 if draft_preview else 1280
    if src_w <= 0 or src_h <= 0:
        return (512, 288) if draft_preview else (1280, 704)
    ratio = float(max(src_w, src_h)) / float(max(1, min(src_w, src_h)))
    long_edge = min(float(long_cap), float(short_edge) * ratio)
    if long_edge >= 0.95 * long_cap:
        long_edge = float(long_cap)
    short = max(1, int(round(long_edge / ratio)))
    long_side = max(short, int(round(long_edge)))
    w, h = (long_side, short) if src_w >= src_h else (short, long_side)
    return _snap_div32(w, minimum=256), _snap_div32(h, minimum=256)


def _resolve_seed(seed: int | None) -> int:
    if seed is None or int(seed) < 0:
        return random.randint(1, 2_147_483_647)
    return int(seed)


_HISTORY_LOCK = threading.Lock()


def _attach_file_size(item: dict[str, Any]) -> dict[str, Any]:
    """Populate physical file_size_bytes and file_size_mb from outputs/ if missing or updated."""
    raw_path = (item.get("output_path") or "").strip()
    if not raw_path:
        return item
    try:
        outputs_root = OUTPUTS_DIR.resolve()
        p = Path(raw_path).expanduser().resolve()
        if outputs_root in p.parents and p.is_file():
            size_bytes = p.stat().st_size
            item["file_size_bytes"] = size_bytes
            item["file_size_mb"] = round(size_bytes / (1024 * 1024), 2)
    except Exception:
        pass
    return item


def load_history() -> list[dict[str, Any]]:
    """Read outputs/history.json newest-first."""
    if not HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        data = [item for item in data if isinstance(item, dict)]
        outputs_root = OUTPUTS_DIR.resolve()
        for item in data:
            if item.get("file_size_bytes") is None or item.get("file_size_mb") is None:
                _attach_file_size(item)
            src_img = (item.get("source_image") or "").strip()
            if src_img and item.get("source_url"):
                try:
                    sp = Path(src_img).expanduser().resolve()
                    if outputs_root in sp.parents and not sp.is_file():
                        item["source_url"] = None
                except Exception:
                    pass
        return data
    except Exception:
        return []


def _normalize_media_ref(raw: Any) -> Path | None:
    """Normalize a history path or /outputs/... URL to a resolved filesystem Path."""
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    try:
        if s.startswith("/outputs/"):
            p = OUTPUTS_DIR / s[len("/outputs/"):]
        else:
            p = Path(s).expanduser()
        return p.resolve()
    except Exception:
        return None


def collect_referenced_upload_paths() -> tuple[set[Path], bool]:
    """Collect resolved paths referenced by history.json and .trash/index.json.

    Returns ``(referenced_paths, ok)``. A missing history.json is treated as a healthy
    fresh install (``ok=True``) so unreferenced uploads can still be reclaimed. A
    corrupt or unreadable history/trash index fails closed (``set(), False``) so callers
    delete zero uploads when references cannot be trusted.
    """
    referenced: set[Path] = set()
    items: list[dict[str, Any]] = []

    try:
        if HISTORY_PATH.exists():
            history_raw = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
            if not isinstance(history_raw, list):
                return set(), False
            items.extend(x for x in history_raw if isinstance(x, dict))
    except Exception:
        return set(), False

    try:
        trash_index = TRASH_DIR / "index.json"
        if trash_index.exists():
            trash_raw = json.loads(trash_index.read_text(encoding="utf-8"))
            if not isinstance(trash_raw, list):
                return set(), False
            for entry in trash_raw:
                if not isinstance(entry, dict):
                    continue
                inner = entry.get("item")
                if isinstance(inner, dict):
                    items.append(inner)
    except Exception:
        return set(), False

    for item in items:
        for key in (
            "input_image",
            "end_image",
            "source_image",
            "source_video",
            "output_path",
            "source_url",
            "output_url",
        ):
            ref = _normalize_media_ref(item.get(key))
            if ref is not None:
                referenced.add(ref)
        refs = item.get("reference_images")
        if isinstance(refs, (list, tuple)):
            for raw_ref in refs:
                ref = _normalize_media_ref(raw_ref)
                if ref is not None:
                    referenced.add(ref)
        keyframes = item.get("keyframes")
        if isinstance(keyframes, (list, tuple)):
            for kf in keyframes:
                if isinstance(kf, dict):
                    ref = _normalize_media_ref(kf.get("path"))
                    if ref is not None:
                        referenced.add(ref)

    # Protect companion first/last frame PNGs generated for uploaded videos.
    for ref in list(referenced):
        name = ref.name
        if name.startswith("video_") and not name.endswith(("_first.png", "_last.png")):
            for suffix in ("_first.png", "_last.png"):
                try:
                    referenced.add(ref.with_name(f"{ref.stem}{suffix}").resolve())
                except Exception:
                    continue

    return referenced, True


def _license_sidecar_path(output_path: Path) -> Path:
    return output_path.with_name(f"{output_path.name}.license.json")


def write_license_sidecar(item: dict[str, Any]) -> Path | None:
    """Write a provenance/license JSON sidecar next to an output inside OUTPUTS_DIR."""
    raw_path = (item.get("output_path") or "").strip()
    if not raw_path:
        return None
    try:
        outputs_root = OUTPUTS_DIR.resolve()
        p = Path(raw_path).expanduser().resolve()
        if outputs_root not in p.parents or not p.is_file():
            return None
        model_id = str(item.get("model") or "")
        entry = get_model_entry(model_id) if model_id else None
        payload = {
            "id": item.get("id"),
            "file": p.name,
            "model": model_id,
            "repo_id": (entry or {}).get("repo_id") or model_id,
            "license": (entry or {}).get("license") or item.get("license") or "Unknown",
            "commercial_ok": bool((entry or {}).get("commercial_ok", False)),
            "prompt": item.get("prompt") or "",
            "seed": item.get("seed"),
            "width": item.get("width"),
            "height": item.get("height"),
            "created_at": item.get("created_at"),
            "generator": "AI Media Studio",
            "version": APP_VERSION,
        }
        sidecar = _license_sidecar_path(p)
        atomic_write_json(sidecar, payload)
        return sidecar
    except Exception:
        return None


def enforce_commercial_only(model_id: str) -> None:
    """Block non-commercial models when config['commercial_only'] is enabled."""
    if not load_config().get("commercial_only", False):
        return
    if not model_id:
        return
    entry = get_model_entry(model_id)
    if entry and not entry.get("commercial_ok", False):
        lic = entry.get("license") or "non-commercial"
        raise ValueError(
            f"Commercial-Only Mode is active: '{model_id}' ({lic}) is not cleared for commercial use."
        )


def _check_blank_image(path: Path) -> bool:
    """Detect all-black / NaN-collapsed PNG outputs cheaply."""
    if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"} or not path.is_file():
        return False
    try:
        from PIL import Image, ImageStat

        with Image.open(path) as im:
            gray = im.convert("L")
            gray.thumbnail((64, 64))
            stat = ImageStat.Stat(gray)
            return float(stat.stddev[0]) < 1.5
    except Exception:
        return False


def _is_oom_error(text: str) -> bool:
    low = (text or "").lower()
    return any(
        tok in low
        for tok in ("out of memory", "kiogpu", "insufficient memory", "allocation failed", "command buffer execution failed")
    )


def _inject_low_ram_flags(cmd: list[str]) -> list[str]:
    out = list(cmd)
    if "--low-ram" not in out:
        out.append("--low-ram")
    if "--mlx-cache-limit-gb" in out:
        idx = out.index("--mlx-cache-limit-gb")
        if idx + 1 < len(out):
            out[idx + 1] = "2"
    return out


def _encode_mp4_with_videotoolbox_fallback(
    ffmpeg_bin: str,
    input_args: list[str],
    out_mp4: Path,
    *,
    vf: str | None = None,
    audio_args: list[str] | None = None,
    extra_args: list[str] | None = None,
    timeout: int = 120,
) -> str:
    """Encode MP4 using Apple Silicon VideoToolbox hardware first, falling back to libx264."""
    base = [ffmpeg_bin, "-y", *input_args]
    if vf:
        base += ["-vf", vf]
    vt_cmd = [
        *base,
        "-c:v", "h264_videotoolbox",
        "-b:v", "8M",
        "-allow_sw", "1",
        "-pix_fmt", "yuv420p",
        *(audio_args or []),
        *(extra_args or []),
        str(out_mp4),
    ]
    res = subprocess.run(vt_cmd, capture_output=True, text=True, timeout=timeout)
    if res.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 0:
        return "h264_videotoolbox"
    sw_cmd = [
        *base,
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-crf", "18",
        *(audio_args or []),
        *(extra_args or []),
        str(out_mp4),
    ]
    subprocess.run(sw_cmd, capture_output=True, text=True, timeout=timeout, check=True)
    return "libx264"


def _trash_index_path() -> Path:
    return TRASH_DIR / "index.json"


def _load_trash_index() -> list[dict[str, Any]]:
    tp = _trash_index_path()
    if not tp.is_file():
        return []
    try:
        data = json.loads(tp.read_text(encoding="utf-8"))
        return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
    except Exception:
        return []


def _resolve_trash_file(raw_path: str) -> Path | None:
    """Resolve a trash entry path only if it stays strictly inside TRASH_DIR."""
    raw_path = (raw_path or "").strip()
    if not raw_path:
        return None
    try:
        raw_p = Path(raw_path).expanduser()
        if raw_p.is_symlink():
            return None
        tp = raw_p.resolve()
        trash_root = TRASH_DIR.resolve()
        if tp == _trash_index_path().resolve():
            return None
    except Exception:
        return None
    if trash_root not in tp.parents:
        return None
    return tp


def _prune_old_trash(items: list[dict[str, Any]], max_age_days: int = 30) -> list[dict[str, Any]]:
    cutoff = time.time() - max_age_days * 86400
    kept: list[dict[str, Any]] = []
    for entry in items:
        raw_ts = entry.get("deleted_ts")
        if raw_ts is None:
            ts = time.time()
        else:
            try:
                ts = float(raw_ts)
            except (TypeError, ValueError):
                kept.append(entry)
                continue
            if not math.isfinite(ts):
                kept.append(entry)
                continue
        if ts < cutoff:
            tp = _resolve_trash_file(str(entry.get("trash_path") or ""))
            if tp is not None and tp.is_file():
                try:
                    tp.unlink(missing_ok=True)
                except OSError:
                    pass
        else:
            kept.append(entry)
    return kept


def save_history_item(item: dict[str, Any]) -> dict[str, Any]:
    """Prepend a completed output record into outputs/history.json + SQLite FTS5 + Spotlight."""
    _attach_file_size(item)
    raw_path = (item.get("output_path") or "").strip()
    if raw_path:
        p = Path(raw_path)
        if _check_blank_image(p):
            item["blank_warning"] = True
        comment_parts = [str(item.get("prompt") or "").strip()[:400]]
        if item.get("model"):
            comment_parts.append(f"model:{item['model']}")
        if item.get("seed") is not None:
            comment_parts.append(f"seed:{item['seed']}")
        write_spotlight_comment(p, " | ".join(part for part in comment_parts if part))

    with _HISTORY_LOCK:
        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        items = load_history()
        items = [x for x in items if x.get("id") != item.get("id")]
        items.insert(0, item)
        items = items[:200]
        atomic_write_json(HISTORY_PATH, items)
    write_license_sidecar(item)
    try:
        studio_db.upsert_asset(item)
        if item.get("render_time_sec") and item.get("model"):
            studio_db.record_render_stat(
                str(item["model"]),
                str(item.get("media_type") or "image"),
                float(item["render_time_sec"]),
            )
    except Exception:
        pass
    return item


def toggle_history_favorite(history_id: str, favorite: bool | None = None) -> dict[str, Any]:
    """Toggle or set favorite flag on a saved history item."""
    with _HISTORY_LOCK:
        items = load_history()
        target = next((x for x in items if x.get("id") == history_id), None)
        if not target:
            raise ValueError(f"History item not found: {history_id}")
        new_val = (not bool(target.get("favorite"))) if favorite is None else bool(favorite)
        target["favorite"] = new_val
        atomic_write_json(HISTORY_PATH, items)
    try:
        studio_db.upsert_asset(target)
    except Exception:
        pass
    return dict(target)


def set_history_rating(history_id: str, rating: int) -> dict[str, Any]:
    """Set 0..5 star rating on a saved history item."""
    clamped = max(0, min(5, int(rating)))
    with _HISTORY_LOCK:
        items = load_history()
        target = next((x for x in items if x.get("id") == history_id), None)
        if not target:
            raise ValueError(f"History item not found: {history_id}")
        target["rating"] = clamped
        atomic_write_json(HISTORY_PATH, items)
    try:
        studio_db.upsert_asset(target)
    except Exception:
        pass
    return dict(target)


def clone_history_item(history_id: str) -> dict[str, Any]:
    """Duplicate a creation instantaneously via APFS copy-on-write clonefile(2)."""
    target = get_history_item(history_id)
    if not target:
        raise ValueError(f"History item not found: {history_id}")
    raw = (target.get("output_path") or "").strip()
    if not raw:
        raise ValueError("Item has no output file to clone.")
    src = Path(raw).expanduser().resolve()
    outputs_root = OUTPUTS_DIR.resolve()
    if outputs_root not in src.parents or not src.is_file():
        raise ValueError("Source file is missing or outside outputs/.")
    new_id = uuid.uuid4().hex[:10]
    safe_stem = sanitize_filename(src.stem, fallback="copy")
    dst = OUTPUTS_DIR / f"{safe_stem}_clone_{new_id[:6]}{src.suffix}"
    used_cow = apfs_clone_file(src, dst)
    cloned = dict(target)
    cloned["id"] = new_id
    cloned["output_path"] = str(dst)
    cloned["output_url"] = f"/outputs/{dst.name}"
    cloned["created_at"] = datetime.now(timezone.utc).isoformat()
    cloned["cloned_from"] = history_id
    cloned["apfs_cow"] = used_cow
    save_history_item(cloned)
    return cloned


def list_trash_items() -> list[dict[str, Any]]:
    with _HISTORY_LOCK:
        loaded = _load_trash_index()
        kept = _prune_old_trash(loaded)
        if len(kept) != len(loaded):
            atomic_write_json(_trash_index_path(), kept)
        return kept


def restore_history_item(history_id: str) -> dict[str, Any]:
    """Restore a soft-deleted creation from outputs/.trash back into history."""
    with _HISTORY_LOCK:
        trash = _load_trash_index()
        entry = next((x for x in trash if x.get("id") == history_id), None)
        if not entry:
            raise ValueError(f"Trash item not found: {history_id}")
        item = dict(entry.get("item") or {})
        trash_path = _resolve_trash_file(str(entry.get("trash_path") or ""))
        raw_orig = str(item.get("output_path") or "").strip()
        if trash_path is None or not trash_path.is_file() or not raw_orig:
            remaining_trash = [x for x in trash if x.get("id") != history_id]
            atomic_write_json(_trash_index_path(), remaining_trash)
            raise ValueError(f"Trash file missing: {history_id}")
        raw_orig_p = Path(raw_orig).expanduser()
        outputs_root = OUTPUTS_DIR.resolve()
        protected = {
            HISTORY_PATH.resolve(),
            (outputs_root / "studio_server.log").resolve(),
        }
        try:
            orig_resolved = raw_orig_p.resolve()
        except Exception:
            orig_resolved = None
        invalid_target = (
            orig_resolved is None
            or raw_orig_p.is_symlink()
            or raw_orig_p.is_dir()
            or orig_resolved in protected
            or outputs_root not in orig_resolved.parents
            or TRASH_DIR.resolve() in orig_resolved.parents
            or THUMBS_DIR.resolve() in orig_resolved.parents
        )
        if invalid_target:
            remaining_trash = [x for x in trash if x.get("id") != history_id]
            atomic_write_json(_trash_index_path(), remaining_trash)
            raise ValueError(f"Invalid restore target: {history_id}")
        orig_path = raw_orig_p
        orig_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(trash_path), str(orig_path))
        remaining_trash = [x for x in trash if x.get("id") != history_id]
        atomic_write_json(_trash_index_path(), remaining_trash)
    save_history_item(item)
    return item


def build_history_export_zip(ids: list[str], include_license_sidecar: bool = True) -> tuple[bytes, str]:
    """Bundle selected OUTPUTS_DIR creations (plus license sidecars) into a ZIP buffer."""
    wanted = {str(i).strip() for i in (ids or []) if str(i).strip()}
    if not wanted:
        raise ValueError("Select at least one creation to export.")
    items = [x for x in load_history() if x.get("id") in wanted]
    outputs_root = OUTPUTS_DIR.resolve()
    buf = io.BytesIO()
    added = 0
    used_names: set[str] = set()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_STORED) as zf:
        for item in items:
            raw = (item.get("output_path") or "").strip()
            if not raw:
                continue
            p = Path(raw).expanduser().resolve()
            if outputs_root not in p.parents or not p.is_file():
                continue
            arc_name = p.name
            if arc_name in used_names:
                arc_name = f"{p.stem}_{item.get('id', added)}{p.suffix}"
            used_names.add(arc_name)
            zf.write(p, arcname=arc_name)
            added += 1
            if include_license_sidecar:
                sidecar = _license_sidecar_path(p)
                if not sidecar.is_file():
                    write_license_sidecar(item)
                if sidecar.is_file():
                    zf.write(sidecar, arcname=f"{arc_name}.license.json")
    if added == 0:
        raise ValueError("No valid output files found for the selected items.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return buf.getvalue(), f"ai-media-studio-export-{stamp}.zip"


def delete_history_item(history_id: str) -> dict[str, Any]:
    """Remove a history record and safely unlink its media file inside outputs/."""
    with _HISTORY_LOCK:
        items = load_history()
        target = next((x for x in items if x.get("id") == history_id), None)
        if not target:
            raise ValueError(f"History item not found: {history_id}")
        remaining = [x for x in items if x.get("id") != history_id]
        atomic_write_json(HISTORY_PATH, remaining)

    deleted_file: str | None = None
    bytes_freed = 0
    raw_path = (target.get("output_path") or "").strip()
    if raw_path:
        outputs_root = OUTPUTS_DIR.resolve()
        p = Path(raw_path).expanduser().resolve()
        protected = {
            HISTORY_PATH.resolve(),
            (OUTPUTS_DIR / "studio_server.log").resolve(),
        }
        still_referenced = any(
            (x.get("output_path") or "").strip()
            and Path(x["output_path"]).expanduser().resolve() == p
            for x in remaining
        )
        if (
            outputs_root in p.parents
            and THUMBS_DIR.resolve() not in p.parents
            and TRASH_DIR.resolve() not in p.parents
            and p not in protected
            and p.is_file()
            and not still_referenced
        ):
            bytes_freed = p.stat().st_size
            TRASH_DIR.mkdir(parents=True, exist_ok=True)
            trash_dest = TRASH_DIR / f"{history_id}_{sanitize_filename(p.name)}"
            shutil.move(str(p), str(trash_dest))
            _license_sidecar_path(p).unlink(missing_ok=True)
            with _HISTORY_LOCK:
                trash_idx = _prune_old_trash(_load_trash_index())
                trash_idx.insert(
                    0,
                    {
                        "id": history_id,
                        "trash_path": str(trash_dest),
                        "deleted_ts": time.time(),
                        "item": target,
                    },
                )
                kept_paths = {
                    _resolve_trash_file(str(e.get("trash_path") or "")) for e in trash_idx[:100]
                }
                for dropped in trash_idx[100:]:
                    dropped_path = _resolve_trash_file(str(dropped.get("trash_path") or ""))
                    if (
                        dropped_path is not None
                        and dropped_path.is_file()
                        and dropped_path not in kept_paths
                    ):
                        try:
                            dropped_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                atomic_write_json(_trash_index_path(), trash_idx[:100])
            deleted_file = str(p)
            if THUMBS_DIR.is_dir():
                for ext in ("jpg", "webp"):
                    for tfile in THUMBS_DIR.glob(f"{glob.escape(p.stem)}_*.{ext}"):
                        tfile.unlink(missing_ok=True)
    try:
        studio_db.delete_asset(history_id)
    except Exception:
        pass

    return {
        "deleted": True,
        "id": history_id,
        "restorable": bool(deleted_file),
        "deleted_file": deleted_file,
        "bytes_freed": bytes_freed,
    }


def get_history_item(history_id: str) -> dict[str, Any] | None:
    for item in load_history():
        if item.get("id") == history_id:
            return item
    return None


def _resolve_model_arg(model_id: str) -> tuple[str, dict[str, Any] | None]:
    entry = get_model_entry(model_id)
    if entry and entry.get("local_path") and entry.get("downloaded"):
        # Pass repo_id when in HF cache so mlxgen metadata/routes recognize it, or local path if in models/
        lp = Path(entry["local_path"])
        if "/.cache/huggingface/hub/" in str(lp):
            return entry["repo_id"], entry
        return str(lp), entry
    return model_id, entry


def _resolve_lora_arg(lora_id: str) -> tuple[str, dict[str, Any] | None]:
    entry = get_model_entry(lora_id)
    if entry:
        if entry.get("lora_file_path"):
            return entry["lora_file_path"], entry
        if entry.get("local_path"):
            return entry["local_path"], entry
        if entry.get("filename"):
            return f"{entry['repo_id']}:{entry['filename']}", entry
        return entry["repo_id"], entry
    return lora_id, None


def _wan_lora_args(lora_id: str, lora_scale: float, model_arg: str) -> list[str]:
    """Build --lora-* args; Wan A14B needs one file per noise expert plus roles."""
    lora_arg, lora_entry = _resolve_lora_arg(lora_id)
    scale = str(round(float(lora_scale), 3))
    if "a14b" not in model_arg.lower():
        return ["--lora-paths", lora_arg, "--lora-scales", scale, "--lora-target-roles", "transformer"]

    lora_dir = Path(lora_entry["local_path"]) if lora_entry and lora_entry.get("local_path") else None
    files = sorted(lora_dir.glob("*.safetensors")) if lora_dir and lora_dir.is_dir() else []

    def pick(markers: tuple[str, ...]) -> str | None:
        for f in files:
            if any(m in f.name.lower() for m in markers):
                return str(f)
        return None

    high, low = pick(("-h-", "_h-", "-high", "_high")), pick(("-l-", "_l-", "-low", "_low"))
    if high and low:
        return [
            "--lora-paths", high, low,
            "--lora-scales", scale, scale,
            "--lora-target-roles", "high_noise_transformer", "low_noise_transformer",
        ]
    # shortcut: single-file A14B LoRA is assumed high-noise; add a role field to the catalog if that is wrong
    return ["--lora-paths", lora_arg, "--lora-scales", scale, "--lora-target-roles", "high_noise_transformer"]


def _parse_eta_seconds(eta_str: str | None) -> float | None:
    """Parse tqdm ETA strings like '01:23' or '1:02:05' into seconds."""
    if not eta_str:
        return None
    val = eta_str.strip()
    if not val or "?" in val or val == "--":
        return None
    parts = val.split(":")
    try:
        if len(parts) == 2:
            return float(int(parts[0]) * 60 + int(parts[1]))
        if len(parts) == 3:
            return float(int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2]))
    except ValueError:
        return None
    return None


def _format_step_rate(rate_str: str | None) -> str:
    """Normalize tqdm step rate strings (e.g. '6.50s/it' or '1.80it/s') to 'X.Xs/step'."""
    if not rate_str:
        return ""
    s = rate_str.strip()
    m_sit = re.search(r"([\d.]+)\s*s/it", s)
    if m_sit:
        return f"{float(m_sit.group(1)):.1f}s/step"
    m_its = re.search(r"([\d.]+)\s*it/s", s)
    if m_its:
        its = float(m_its.group(1))
        if its > 0:
            return f"{1.0 / its:.1f}s/step"
    return s


class _ProgressTracker:
    """Parse mlxgen --json-events, ltx-2-mlx phases/tqdm, and HF download progress."""

    _RE_TQDM_STEP = re.compile(
        r"(?:Denoising|Stage\s*[12][^:\r\n]*)(?:\s*\(([^)]+)\))?:\s*(\d+)%\|[^|]*\|\s*(\d+)/(\d+)"
        r"(?:\s*\[([^<\]]+)<([^,\]]+)(?:,\s*([^\]]+))?\])?"
    )
    _RE_TQDM_BYTES = re.compile(
        r"(\d+)%\|[^|]*\|\s*([\d.]+\s*(?:[kKMGT]i?B?|[bB]))\s*/\s*([\d.]+\s*(?:[kKMGT]i?B?|[bB]))"
        r"(?:\s*\[([^<\]]+)<([^,\]]+)(?:,\s*([^\]]+))?\])?"
    )
    _RE_SETUP_STEP = re.compile(r"^\[(\d+)/(\d+)\]\s*(.+)$")
    _RE_TQDM_COUNT = re.compile(
        r"(?:([^:\r\n]{2,40}):\s*)?(\d+)%\|[^|]*\|\s*(\d+)\s*/\s*(\d+)"
        r"(?:\s*\[([^<\]]+)<([^,\]]+)(?:,\s*([^\]]+))?\])?"
    )
    _RE_TQDM_FILES = re.compile(
        r"Fetching\s+\d+\s+files:\s*(\d+)%\|[^|]*\|\s*(\d+)/(\d+)"
        r"(?:\s*\[([^<\]]+)<([^,\]]+)(?:,\s*([^\]]+))?\])?"
    )
    _RE_TQDM_GENERIC = re.compile(r"^(?:([^:\r\n]{2,40}):\s*)?(\d+)%\|[^|]*\|")

    def __init__(
        self,
        *,
        kind: str = "image",
        two_stage: bool = False,
        started_at: float | None = None,
        progress_range: tuple[int, int] | None = None,
    ) -> None:
        self.kind = kind
        self.two_stage = two_stage
        self.started_at = started_at or time.time()
        self.progress_range = progress_range
        self.denoise_start_ts: float | None = None
        self.stage = 1
        self.last_emit_ts = 0.0
        self.last_key: tuple[Any, ...] | None = None

    def _scale_pct(self, pct: int | float) -> int:
        clamped = max(0, min(100, int(round(pct))))
        if not self.progress_range:
            return clamped
        lo, hi = self.progress_range
        return max(lo, min(hi, round(lo + (hi - lo) * (clamped / 100.0))))

    def is_noisy_bar_line(self, line: str) -> bool:
        segment = line.rsplit("\r", 1)[-1].strip()
        if segment.startswith("{"):
            return False
        return bool(
            "%|" in segment
            and (
                self._RE_TQDM_BYTES.search(segment)
                or self._RE_TQDM_COUNT.search(segment)
                or self._RE_TQDM_STEP.search(segment)
                or self._RE_TQDM_GENERIC.search(segment)
            )
        )

    def parse_line(self, line: str, *, now: float | None = None) -> dict[str, Any] | None:
        ts = now if now is not None else time.time()
        segment = line.rsplit("\r", 1)[-1].strip()
        if not segment:
            return None

        # 1. mlxgen --json-events JSONL
        if segment.startswith("{"):
            try:
                data = json.loads(segment)
            except Exception:
                data = None
            if isinstance(data, dict) and data.get("type") == "runtime":
                return self._parse_mlxgen_json(data, ts)
            if isinstance(data, dict) and data.get("type") == "enhance_progress":
                pct = self._scale_pct(int(data.get("pct") or 0))
                phase = str(data.get("phase") or "Enhancing…")
                return {
                    "progress": pct,
                    "phase": phase,
                    "rate": "",
                    "eta_sec": None,
                    "step": None,
                    "total_steps": None,
                }

        # 2. ltx-2-mlx tqdm step bar
        m_step = self._RE_TQDM_STEP.search(segment)
        if m_step:
            desc_opt, _pct_s, curr_s, total_s, _el_s, eta_s, rate_s = m_step.groups()
            curr = int(curr_s)
            total = max(1, int(total_s))
            if self.denoise_start_ts is None:
                self.denoise_start_ts = self.started_at if curr > 0 else ts
            eta_sec = _parse_eta_seconds(eta_s)
            rate = _format_step_rate(rate_s)
            if not rate and curr > 0:
                sec_per_step = max(0.05, (ts - self.denoise_start_ts) / curr)
                rate = f"{sec_per_step:.1f}s/step"
                if eta_sec is None:
                    eta_sec = round(max(0.0, (total - curr) * sec_per_step), 1)

            desc_low = (desc_opt or segment).lower()
            is_stage2 = self.stage == 2 or "stage 2" in desc_low or "refine" in desc_low or "upscal" in desc_low
            if is_stage2:
                self.stage = 2
                pct = round(70 + 20 * min(1.0, curr / total))
                phase = f"Stage 2 Refine · Step {curr} / {total}"
            else:
                span = 50 if self.two_stage else 70
                pct = round(20 + span * min(1.0, curr / total))
                prefix = "Stage 1" if self.two_stage else "Denoising"
                phase = f"{prefix} · Step {curr} / {total}"
            return self._dedup(
                {"progress": pct, "phase": phase, "rate": rate or "--", "eta_sec": eta_sec, "step": curr, "total_steps": total},
                ts,
                force=(curr == total),
            )

        # 0. setup.sh / update_app.sh step markers
        if self.kind in ("setup", "update", "download"):
            m_setup = self._RE_SETUP_STEP.match(segment)
            if m_setup:
                curr_i = int(m_setup.group(1))
                tot_i = max(1, int(m_setup.group(2)))
                raw_pct = max(0, min(98, int(((curr_i - 0.5) / tot_i) * 100)))
                pct = self._scale_pct(raw_pct)
                return self._dedup(
                    {
                        "progress": pct,
                        "phase": m_setup.group(3).strip(),
                        "rate": "--",
                        "eta_sec": None,
                        "step": curr_i,
                        "total_steps": tot_i,
                    },
                    ts,
                    force=True,
                )

        # 3a. Hugging Face / mlxgen download byte bar
        m_bytes = self._RE_TQDM_BYTES.search(segment)
        if m_bytes:
            pct_s, curr_sz, tot_sz, _el_s, eta_s, rate_s = m_bytes.groups()
            raw_pct = max(0, min(100, int(pct_s)))
            pct = self._scale_pct(raw_pct)
            eta_sec = _parse_eta_seconds(eta_s)
            rate = (rate_s or "--").strip()
            transferred = f"{curr_sz.strip()} / {tot_sz.strip()}"
            return self._dedup(
                {
                    "progress": pct,
                    "phase": f"Downloading · {transferred}",
                    "rate": rate,
                    "speed": rate,
                    "transferred": transferred,
                    "eta_sec": eta_sec,
                    "step": None,
                    "total_steps": None,
                },
                ts,
                force=(raw_pct == 100),
            )

        # 3b. Non-byte tqdm item/step counter (e.g. SeedVR2 1/1 [04:42<00:00, 282.23s/it])
        m_count = self._RE_TQDM_COUNT.search(segment)
        if m_count:
            desc_opt, pct_s, curr_s, tot_s, _el_s, eta_s, rate_s = m_count.groups()
            curr = int(curr_s)
            total = max(1, int(tot_s))
            raw_pct = max(0, min(100, int(pct_s)))
            pct = self._scale_pct(raw_pct) if self.progress_range else min(90, raw_pct)
            rate = _format_step_rate(rate_s) or (rate_s or "--").strip()
            eta_sec = _parse_eta_seconds(eta_s)
            desc_clean = (desc_opt or "").strip()
            if self.kind == "enhance":
                if desc_clean:
                    phase = f"{desc_clean} · Step {curr} / {total}" if curr < total else f"{desc_clean} · Decoding VAE…"
                else:
                    phase = (
                        "SeedVR2 Super-Resolution · Decoding VAE…"
                        if curr >= total
                        else f"SeedVR2 Super-Resolution · Step {curr} / {total}"
                    )
            else:
                label = desc_clean or "Working"
                phase = f"{label} · {curr} / {total}"
            return self._dedup(
                {
                    "progress": pct,
                    "phase": phase,
                    "rate": rate,
                    "eta_sec": eta_sec,
                    "step": curr,
                    "total_steps": total,
                },
                ts,
                force=(curr >= total),
            )

        # 3b. Hugging Face Fetching X files bar
        m_files = self._RE_TQDM_FILES.search(segment)
        if m_files:
            pct_s, curr_f, tot_f, _el_s, eta_s, rate_s = m_files.groups()
            pct = max(0, min(100, int(pct_s)))
            return self._dedup(
                {
                    "progress": pct,
                    "phase": f"Fetching files · {curr_f} / {tot_f}",
                    "rate": (rate_s or "--").strip(),
                    "eta_sec": _parse_eta_seconds(eta_s),
                    "step": int(curr_f),
                    "total_steps": int(tot_f),
                },
                ts,
                force=(pct == 100),
            )

        # 2b. ltx-2-mlx phase headers
        low = segment.lower()
        if "loading text encoder" in low:
            return self._dedup({"progress": 10, "phase": "Loading text encoder", "rate": "--", "eta_sec": None, "step": None, "total_steps": None}, ts, force=True)
        if "encoding prompt" in low:
            self.denoise_start_ts = ts
            return self._dedup({"progress": 15, "phase": "Encoding prompt", "rate": "--", "eta_sec": None, "step": None, "total_steps": None}, ts, force=True)
        if "loading transformer" in low:
            return self._dedup({"progress": 20, "phase": "Loading transformer", "rate": "--", "eta_sec": None, "step": None, "total_steps": None}, ts, force=True)
        if "stage 2" in low or "upscal" in low:
            self.stage = 2
            return self._dedup({"progress": 70, "phase": "Stage 2 Refine", "rate": "--", "eta_sec": None, "step": None, "total_steps": None}, ts, force=True)
        if "loading decoders" in low or "decoding video" in low:
            label = "Decoding 48kHz Audio + MP4" if "audio" in low else "Decoding video"
            return self._dedup({"progress": 90, "phase": label, "rate": "--", "eta_sec": None, "step": None, "total_steps": None}, ts, force=True)
        if "saving" in low or "muxing" in low:
            label = "Decoding 48kHz Audio + MP4" if "audio" in low else "Saving output"
            return self._dedup({"progress": 95, "phase": label, "rate": "--", "eta_sec": None, "step": None, "total_steps": None}, ts, force=True)

        # 4. Generic fallback tqdm percentage
        m_gen = self._RE_TQDM_GENERIC.search(segment)
        if m_gen:
            desc, pct_s = m_gen.groups()
            pct = self._scale_pct(int(pct_s))
            label = (desc or "").strip() or ("Downloading…" if self.kind == "download" else "Working…")
            return self._dedup({"progress": pct, "phase": label, "rate": "--", "eta_sec": None, "step": None, "total_steps": None}, ts)

        return None

    def _parse_mlxgen_json(self, data: dict[str, Any], ts: float) -> dict[str, Any] | None:
        phase = str(data.get("phase") or "")
        p_low = phase.lower()
        if "fail" in p_low or "error" in p_low:
            return None

        cmd = str(data.get("command") or "").lower()
        step = data.get("step")
        total_steps = data.get("total_steps")
        raw_prog = data.get("progress")

        if step is not None and total_steps:
            step_i = int(step)
            total_i = max(1, int(total_steps))
            if self.denoise_start_ts is None:
                self.denoise_start_ts = ts if step_i == 0 else self.started_at
            action = "Upscaling" if "upscale" in cmd else "Denoising"
            if step_i > 0:
                sec_per_step = max(0.05, (ts - self.denoise_start_ts) / step_i)
                eta_sec: float | None = round(max(0.0, (total_i - step_i) * sec_per_step), 1)
                rate = f"{sec_per_step:.1f}s/step"
            else:
                eta_sec = None
                rate = "--"
            pct = self._scale_pct(round(15 + 77 * min(1.0, step_i / total_i)))
            return self._dedup(
                {
                    "progress": pct,
                    "phase": f"{action} · Step {step_i} / {total_i}",
                    "rate": rate,
                    "eta_sec": eta_sec,
                    "step": step_i,
                    "total_steps": total_i,
                },
                ts,
                force=(step_i == total_i),
            )

        if "load" in p_low or "prepare" in p_low:
            return self._dedup({"progress": self._scale_pct(10), "phase": "Loading model weights", "rate": "--", "eta_sec": None, "step": None, "total_steps": None}, ts, force=True)
        if "encod" in p_low or "prompt" in p_low:
            self.denoise_start_ts = ts
            return self._dedup({"progress": self._scale_pct(15), "phase": "Encoding prompt", "rate": "--", "eta_sec": None, "step": None, "total_steps": None}, ts, force=True)
        if "decod" in p_low or "vae" in p_low or "sav" in p_low:
            return self._dedup({"progress": self._scale_pct(95), "phase": "Decoding VAE & saving", "rate": "--", "eta_sec": 2.0, "step": None, "total_steps": None}, ts, force=True)
        if "complet" in p_low or "done" in p_low:
            if self.progress_range:
                return self._dedup({"progress": self._scale_pct(100), "phase": "Neural pass complete · preparing master…", "rate": "", "eta_sec": None, "step": None, "total_steps": None}, ts, force=True)
            return self._dedup({"progress": 100, "phase": "Complete · 0 GB idle RAM", "rate": "", "eta_sec": 0.0, "step": None, "total_steps": None}, ts, force=True)

        if raw_prog is not None:
            pct = self._scale_pct(round(max(5, min(98, float(raw_prog) * 100))))
            return self._dedup({"progress": pct, "phase": phase or "Working…", "rate": "--", "eta_sec": None, "step": None, "total_steps": None}, ts)
        return None

    def _dedup(self, payload: dict[str, Any], ts: float, *, force: bool = False) -> dict[str, Any] | None:
        key = (payload.get("progress"), payload.get("phase"), payload.get("rate"))
        if not force and key == self.last_key and (ts - self.last_emit_ts) < 0.25:
            return None
        self.last_key = key
        self.last_emit_ts = ts
        return payload


class JobManager:
    """Tracks the active render/download subprocess plus a thread-safe FIFO render queue."""

    MAX_QUEUE = 20
    MAX_COMPLETED_JOBS = 100

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._active_job_id: str | None = None
        self._active_proc: subprocess.Popen[str] | None = None
        self._queue: list[tuple[str, Any]] = []
        self._subscribers: dict[str, list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]]] = {}

    @staticmethod
    def _terminate_proc(proc: subprocess.Popen[str]) -> None:
        if proc.poll() is not None:
            return
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGTERM)
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(pgid, signal.SIGKILL)
                proc.wait(timeout=2)
        except ProcessLookupError:
            pass
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def _emit(self, job_id: str, event_type: str, payload: dict[str, Any]) -> None:
        event: dict[str, Any] = {"type": event_type, "job_id": job_id, "ts": time.time(), **payload}
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                if job.get("status") == "killed" and event_type in ("done", "error"):
                    return
                seq = int(job.get("_seq") or 0) + 1
                job["_seq"] = seq
                event["seq"] = seq
                ev_buf = job.setdefault("events", [])
                ev_buf.append(event)
                if len(ev_buf) > 200:
                    job["events"] = ev_buf[-200:]
                if event_type == "log" and "line" in payload:
                    job["logs"].append(payload["line"])
                    if len(job["logs"]) > 400:
                        job["logs"] = job["logs"][-400:]
                elif event_type == "progress":
                    if "progress" in payload and payload["progress"] is not None:
                        job["progress"] = max(0, min(100, int(payload["progress"])))
                    if "phase" in payload and payload["phase"] is not None:
                        job["phase"] = str(payload["phase"])
                    if "rate" in payload and payload["rate"] is not None:
                        job["rate"] = str(payload["rate"])
                    if "eta_sec" in payload:
                        job["eta_sec"] = payload["eta_sec"]
                    if "step" in payload:
                        job["step"] = payload["step"]
                    if "total_steps" in payload:
                        job["total_steps"] = payload["total_steps"]
                elif event_type in ("done", "error", "killed"):
                    job["status"] = event_type
                    job["finished_at"] = time.time()
                    if "result" in payload:
                        job["result"] = payload["result"]
                    if "error" in payload:
                        job["error"] = payload["error"]
                    self._prune_completed_jobs_locked()

            subs = list(self._subscribers.get(job_id, []))

        for loop, q in subs:
            try:
                loop.call_soon_threadsafe(q.put_nowait, event)
            except Exception:
                pass

    def _prune_completed_jobs_locked(self) -> None:
        """Retain active/queued jobs plus at most MAX_COMPLETED_JOBS terminal records."""
        completed = [
            (jid, j)
            for jid, j in self._jobs.items()
            if j.get("status") in ("done", "error", "killed") and jid != self._active_job_id
        ]
        if len(completed) <= self.MAX_COMPLETED_JOBS:
            return
        completed.sort(key=lambda pair: float(pair[1].get("finished_at") or pair[1].get("started_at") or 0.0))
        to_remove = completed[: len(completed) - self.MAX_COMPLETED_JOBS]
        for jid, _ in to_remove:
            self._jobs.pop(jid, None)
            if not self._subscribers.get(jid):
                self._subscribers.pop(jid, None)

    def subscribe(self, job_id: str, last_event_id: int = 0) -> asyncio.Queue[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                q.put_nowait(
                    {
                        "type": "error",
                        "job_id": job_id,
                        "error": "Job not found",
                    }
                )
                return q
            terminal_enqueued = False
            if last_event_id > 0 and job.get("events"):
                for ev in job["events"]:
                    if int(ev.get("seq") or 0) > last_event_id:
                        q.put_nowait(ev)
                        if ev.get("type") in ("done", "error", "killed"):
                            terminal_enqueued = True
            else:
                for line in job["logs"][-100:]:
                    q.put_nowait({"type": "log", "job_id": job_id, "line": line})
                if job["status"] in ("running", "queued"):
                    q.put_nowait(
                        {
                            "type": "progress",
                            "job_id": job_id,
                            "progress": job.get("progress", 0),
                            "phase": job.get("phase") or job.get("summary") or "Working…",
                            "rate": job.get("rate", ""),
                            "eta_sec": job.get("eta_sec"),
                            "step": job.get("step"),
                            "total_steps": job.get("total_steps"),
                            "started_at": job.get("started_at"),
                        }
                    )
                elif job["status"] in ("done", "error", "killed"):
                    terminal_enqueued = True
                    q.put_nowait(
                        {
                            "type": job["status"],
                            "job_id": job_id,
                            "result": job.get("result"),
                            "error": job.get("error"),
                        }
                    )
            if job.get("status") in ("done", "error", "killed") and not terminal_enqueued:
                q.put_nowait(
                    {
                        "type": job["status"],
                        "job_id": job_id,
                        "seq": job.get("_seq"),
                        "result": job.get("result"),
                        "error": job.get("error"),
                    }
                )
            if job.get("status") not in ("done", "error", "killed"):
                self._subscribers.setdefault(job_id, []).append((loop, q))
        return q

    def unsubscribe(self, job_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        with self._lock:
            subs = self._subscribers.get(job_id, [])
            remaining = [(lp, qq) for (lp, qq) in subs if qq is not q]
            if remaining:
                self._subscribers[job_id] = remaining
            else:
                self._subscribers.pop(job_id, None)

    def get_active_job(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._active_job_id:
                return None
            j = self._jobs.get(self._active_job_id)
            if not j or j.get("status") != "running":
                return None
            return {
                "id": j["id"],
                "kind": j["kind"],
                "status": j["status"],
                "progress": j.get("progress", 0),
                "phase": j.get("phase") or j.get("summary") or "",
                "rate": j.get("rate", ""),
                "eta_sec": j.get("eta_sec"),
                "step": j.get("step"),
                "total_steps": j.get("total_steps"),
                "started_at": j["started_at"],
                "summary": j.get("summary", ""),
            }

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            j = self._jobs.get(job_id)
            if not j:
                return None
            out = dict(j)
            out["logs"] = list(j.get("logs", []))
            return out

    def get_queue(self) -> list[dict[str, Any]]:
        with self._lock:
            out: list[dict[str, Any]] = []
            for idx, (jid, _) in enumerate(self._queue, start=1):
                j = self._jobs.get(jid)
                if j and j.get("status") == "queued":
                    out.append(
                        {
                            "id": j["id"],
                            "kind": j["kind"],
                            "summary": j.get("summary", ""),
                            "position": idx,
                            "phase": j.get("phase") or f"Queued (#{idx})…",
                        }
                    )
            return out

    def _renumber_queue_locked(self) -> None:
        for idx, (jid, _) in enumerate(self._queue, start=1):
            j = self._jobs.get(jid)
            if j and j.get("status") == "queued":
                j["phase"] = f"Queued (#{idx})…"

    def _pop_next_queued_locked(self) -> tuple[str, Any] | None:
        while self._queue:
            next_id, next_fn = self._queue.pop(0)
            j = self._jobs.get(next_id)
            if j and j.get("status") == "queued":
                j["status"] = "running"
                j["started_at"] = time.time()
                j["phase"] = "Starting local MLX job…"
                self._active_job_id = next_id
                self._renumber_queue_locked()
                return next_id, next_fn
        return None

    def _launch_worker(self, job_id: str, fn: Any) -> None:
        def _worker() -> None:
            next_item: tuple[str, Any] | None = None
            try:
                fn(job_id)
            except Exception as exc:
                with self._lock:
                    job = self._jobs.get(job_id)
                    already_killed = bool(job and job.get("status") == "killed")
                if not already_killed:
                    self._emit(job_id, "error", {"error": str(exc)})
            finally:
                with self._lock:
                    if self._active_job_id == job_id:
                        self._active_proc = None
                        self._active_job_id = None
                    if self._active_job_id is None:
                        next_item = self._pop_next_queued_locked()
                if next_item is not None:
                    next_id, next_fn = next_item
                    self._emit(next_id, "progress", {"progress": 0, "phase": "Starting local MLX job…", "rate": ""})
                    self._launch_worker(next_id, next_fn)

        t = threading.Thread(target=_worker, daemon=True, name=f"studio-job-{job_id}")
        t.start()

    def cancel_queued_job(self, job_id: str) -> bool:
        with self._lock:
            before = len(self._queue)
            self._queue = [(jid, fn) for (jid, fn) in self._queue if jid != job_id]
            removed = len(self._queue) < before
            if removed:
                j = self._jobs.get(job_id)
                if j and j.get("status") == "queued":
                    j["status"] = "killed"
                    j["finished_at"] = time.time()
                    j["error"] = "Cancelled from queue"
                self._renumber_queue_locked()
        if removed:
            self._emit(job_id, "killed", {"error": "Cancelled from queue"})
        return removed

    def clear_queue(self) -> int:
        cancelled_ids: list[str] = []
        with self._lock:
            for jid, _ in self._queue:
                j = self._jobs.get(jid)
                if j and j.get("status") == "queued":
                    j["status"] = "killed"
                    j["finished_at"] = time.time()
                    j["error"] = "Cleared from queue"
                    cancelled_ids.append(jid)
            self._queue.clear()
        for jid in cancelled_ids:
            self._emit(jid, "killed", {"error": "Cleared from queue"})
        return len(cancelled_ids)

    def kill_active_job(self, clear_queue: bool = False) -> dict[str, Any]:
        """Panic Flush: terminate active subprocess group immediately and free unified RAM."""
        cleared_count = self.clear_queue() if clear_queue else 0
        ram_before = get_memory_telemetry()
        killed_id: str | None = None
        should_emit = False
        with self._lock:
            proc = self._active_proc
            killed_id = self._active_job_id
            if killed_id:
                job = self._jobs.get(killed_id)
                should_emit = bool(job and job.get("status") != "killed")
                if job is not None and should_emit:
                    job["status"] = "killed"
                    job["finished_at"] = time.time()
                    job["error"] = "Killed by user (Panic Flush)"
            if proc is not None:
                self._active_proc = None

        if proc is not None:
            self._terminate_proc(proc)
        if killed_id and should_emit:
            self._emit(killed_id, "killed", {"error": "Killed by user (Panic Flush)"})
        time.sleep(0.3)
        ram_after = get_memory_telemetry()
        return {
            "killed": bool(killed_id),
            "job_id": killed_id,
            "cleared_queue": cleared_count,
            "ram_before_gb": ram_before["used_gb"],
            "ram_after_gb": ram_after["used_gb"],
            "available_gb": ram_after["available_gb"],
        }

    def _subprocess_env(self, allow_network: bool = False) -> dict[str, str]:
        env = os.environ.copy()
        venv_bin = str(STUDIO_HOME / ".venv" / "bin")
        cur_path = env.get("PATH", "")
        if venv_bin not in cur_path.split(os.pathsep):
            env["PATH"] = f"{venv_bin}{os.pathsep}{cur_path}" if cur_path else venv_bin
        # Always disable telemetry in every subprocess
        env["HF_HUB_DISABLE_TELEMETRY"] = "1"
        env["DO_NOT_TRACK"] = "1"
        env["ANONYMIZED_TELEMETRY"] = "False"
        env["DISABLE_TELEMETRY"] = "1"
        env["PYTORCH_NO_TELEMETRY"] = "1"
        env["GRADIO_ANALYTICS_ENABLED"] = "False"
        if not allow_network:
            # Inference jobs are unconditionally offline, even if Offline Lock is toggled off
            env["HF_HUB_OFFLINE"] = "1"
            env["TRANSFORMERS_OFFLINE"] = "1"
        else:
            env.pop("HF_HUB_OFFLINE", None)
            env.pop("TRANSFORMERS_OFFLINE", None)
            env["HF_XET_HIGH_PERFORMANCE"] = "1"
            env["HF_HUB_DISABLE_PROGRESS_BARS"] = "0"
        hf_home = get_effective_hf_home()
        if hf_home is not None:
            env["HF_HOME"] = str(hf_home)
        try:
            METAL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            env["MTL_SHADER_CACHE_PATH"] = str(METAL_CACHE_DIR)
        except OSError:
            pass
        env["MLX_METAL_FAST_SYNCH"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["TQDM_MININTERVAL"] = "0.25"
        return env

    def _run_subprocess(
        self,
        job_id: str,
        cmd: list[str],
        *,
        allow_network: bool = False,
        cwd: Path | None = None,
        post_hook: Any = None,
        emit_done: bool = True,
        two_stage: bool = False,
        progress_range: tuple[int, int] | None = None,
    ) -> dict[str, Any]:
        env = self._subprocess_env(allow_network=allow_network)
        self._emit(job_id, "log", {"line": f"$ {' '.join(cmd)}"})

        with self._lock:
            job = self._jobs.get(job_id)
            if (job and job.get("status") == "killed") or self._active_job_id != job_id:
                raise RuntimeError("Job was killed by user.")
            job_rec = dict(job) if job else {}
        tracker = _ProgressTracker(
            kind=str(job_rec.get("kind") or "image"),
            two_stage=two_stage,
            started_at=job_rec.get("started_at"),
            progress_range=progress_range,
        )

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=False,
            bufsize=0,
            start_new_session=True,
            cwd=str(cwd) if cwd else None,
            env=env,
        )
        with self._lock:
            job = self._jobs.get(job_id)
            aborted = (self._active_job_id != job_id) or bool(job and job.get("status") == "killed")
            if not aborted:
                self._active_proc = proc
        if aborted:
            if proc.stdout is not None:
                proc.stdout.close()
            self._terminate_proc(proc)
            raise RuntimeError("Job was killed by user.")

        assert proc.stdout is not None
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        pending = ""

        def _handle_line(raw_seg: str) -> None:
            line = raw_seg.strip("\r\n")
            if not line:
                return
            prog_update = tracker.parse_line(line)
            if prog_update is not None:
                prog_update["started_at"] = tracker.started_at
                self._emit(job_id, "progress", prog_update)
            if not tracker.is_noisy_bar_line(line):
                self._emit(job_id, "log", {"line": line})

        try:
            fd = proc.stdout.fileno()
            while True:
                chunk = os.read(fd, 4096)
                if not chunk:
                    break
                text_chunk = decoder.decode(chunk, final=False)
                if not text_chunk:
                    continue
                pending += text_chunk
                while True:
                    idx_r = pending.find("\r")
                    idx_n = pending.find("\n")
                    if idx_r == -1 and idx_n == -1:
                        break
                    if idx_r == -1:
                        split_at = idx_n
                    elif idx_n == -1:
                        split_at = idx_r
                    else:
                        split_at = min(idx_r, idx_n)
                    seg = pending[:split_at]
                    pending = pending[split_at + 1 :]
                    _handle_line(seg)
            tail_decoded = decoder.decode(b"", final=True)
            if tail_decoded:
                pending += tail_decoded
            if pending:
                _handle_line(pending)
        finally:
            proc.stdout.close()

        rc = proc.wait()
        with self._lock:
            if self._active_proc is proc:
                self._active_proc = None
            job = self._jobs.get(job_id)
            was_killed = bool(job and job.get("status") == "killed")
            tail = "\n".join((job or {}).get("logs", [])[-15:])

        if was_killed:
            raise RuntimeError("Job was killed by user.")
        if rc != 0:
            raise RuntimeError(f"Subprocess exited with code {rc}.\n{tail}")

        result = post_hook() if post_hook else {"ok": True}

        if emit_done:
            self._emit(
                job_id,
                "progress",
                {"progress": 100, "phase": "Complete · 0 GB idle RAM", "rate": "", "eta_sec": 0, "started_at": tracker.started_at},
            )
            self._emit(job_id, "done", {"result": result})
        return result

    def start_job(
        self,
        kind: str,
        summary: str,
        fn: Any,
        *,
        allow_queue: bool = True,
    ) -> str:
        """Start an isolated background job or enqueue it FIFO if another job is active."""
        queued = False
        with self._lock:
            # Keep bookkeeping bounded across long uptimes: drop the oldest finished jobs only.
            finished = [jid for jid, j in self._jobs.items() if j.get("status") in ("done", "error", "killed")]
            for old_id in finished[:-40]:
                self._jobs.pop(old_id, None)
            job_id = uuid.uuid4().hex[:12]
            busy = self._active_job_id is not None
            if busy:
                if not allow_queue:
                    active = self._jobs.get(self._active_job_id or "", {})
                    raise RuntimeError(
                        f"Another job is currently active ({active.get('kind')}: {active.get('summary')}). "
                        "Wait for completion or click Stop."
                    )
                if len(self._queue) >= self.MAX_QUEUE:
                    raise RuntimeError(f"Render queue is full (max {self.MAX_QUEUE} jobs).")
                pos = len(self._queue) + 1
                self._jobs[job_id] = {
                    "id": job_id,
                    "kind": kind,
                    "summary": summary,
                    "status": "queued",
                    "progress": 0,
                    "phase": f"Queued (#{pos})…",
                    "rate": "",
                    "eta_sec": None,
                    "step": None,
                    "total_steps": None,
                    "started_at": None,
                    "finished_at": None,
                    "logs": [],
                    "result": None,
                    "error": None,
                }
                self._queue.append((job_id, fn))
                queued = True
            else:
                self._jobs[job_id] = {
                    "id": job_id,
                    "kind": kind,
                    "summary": summary,
                    "status": "running",
                    "progress": 0,
                    "phase": "Starting local MLX job…",
                    "rate": "",
                    "eta_sec": None,
                    "step": None,
                    "total_steps": None,
                    "started_at": time.time(),
                    "finished_at": None,
                    "logs": [],
                    "result": None,
                    "error": None,
                }
                self._active_job_id = job_id

        if not queued:
            self._launch_worker(job_id, fn)
        return job_id

    def wait_for_job(self, job_id: str, timeout: float = 1800.0) -> dict[str, Any]:
        """Block until a job finishes (used by MCP tools and test scripts)."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            j = self.get_job(job_id)
            if not j:
                raise RuntimeError(f"Unknown job: {job_id}")
            if j["status"] == "done":
                return j["result"] or {}
            if j["status"] in ("error", "killed"):
                raise RuntimeError(j.get("error") or f"Job {j['status']}")
            time.sleep(0.25)
        raise TimeoutError(f"Job {job_id} timed out after {timeout}s")


JOB_MANAGER = JobManager()


def _ensure_model_available(model_id: str) -> dict[str, Any] | None:
    cfg = load_config()
    entry = get_model_entry(model_id)
    if cfg.get("offline_lock", True) and entry and not entry.get("downloaded"):
        raise RuntimeError(
            f"Offline Lock is active and '{model_id}' is not downloaded yet. "
            "Click 'Download Now' for this model first."
        )
    if entry and entry.get("role") == "text_encoder":
        raise RuntimeError(
            f"'{model_id}' is an auxiliary text encoder, not a runnable image/video checkpoint."
        )
    return entry


def _find_ffmpeg_bin() -> str:
    return find_ffmpeg_bin()


def build_image_job_args(
    *,
    prompt: str,
    model: str = "AbstractFramework/z-image-turbo-8bit",
    lora: str = "",
    lora_scale: float = 0.8,
    draft_preview: bool = True,
    width: int = 0,
    height: int = 0,
    steps: int = 0,
    seed: int = -1,
    input_image: str = "",
    reference_images: list[str] | None = None,
    image_strength: float = 0.75,
    i2i_mode: str = "auto",
    quantize: int | None = None,
    negative_prompt: str = "",
    parent_id: str | None = None,
    use_seedvr2_hq: bool = False,
    real_camera_finish: bool = False,
    guidance: float = 0.0,
    mlx_low_ram: bool | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """Build exact verified mlxgen CLI command for T2I / I2I."""
    cfg = load_config()
    entry = _ensure_model_available(model)
    model_arg, _ = _resolve_model_arg(model)
    resolved_seed = _resolve_seed(seed)

    if width <= 0 or height <= 0:
        w, h = (512, 512) if draft_preview else (1024, 1024)
    else:
        w, h = _snap_div32(width), _snap_div32(height)

    if steps <= 0:
        if entry:
            steps = entry.get("default_steps_draft", 4) if draft_preview else entry.get("default_steps_hq", 9)
        else:
            steps = 4 if draft_preview else 12

    refs = [str(Path(p).expanduser().resolve()) for p in (reference_images or []) if str(p).strip()]
    if input_image or refs:
        steps = max(steps, 8)

    _allowed_i2i_modes = {"auto", "edit-reference", "latent", "multi-reference"}
    req_mode = (i2i_mode or "auto").strip().lower()
    if req_mode not in _allowed_i2i_modes:
        req_mode = "auto"

    _model_low = f"{model} {model_arg}".lower()
    use_mflux_flux1 = bool(entry and entry.get("family") == "flux")
    is_edit_model = "edit" in model.lower() or "edit" in model_arg.lower()
    is_flux2_family = bool(
        not use_mflux_flux1
        and (
            (entry and entry.get("family") == "flux2")
            or any(tok in _model_low for tok in ("flux2", "flux.2", "klein"))
        )
    )
    _is_base_flux2 = bool(
        is_flux2_family
        and any(tok in _model_low for tok in ("-base-", "base-9b", "base_"))
    )
    _is_qwen_edit = bool(is_edit_model and "qwen" in _model_low)
    if refs and _is_base_flux2:
        steps = max(steps, 20)

    effective_quantize: int | None
    if quantize is not None:
        q_int = int(quantize)
        effective_quantize = q_int if q_int > 0 else None
    elif entry and entry.get("quantize"):
        effective_quantize = int(entry["quantize"])
    else:
        effective_quantize = None

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    item_id = uuid.uuid4().hex[:10]
    mode_tag = "draft" if draft_preview else "hq"
    out_path = OUTPUTS_DIR / f"img_{mode_tag}_{item_id}_s{resolved_seed}.png"

    cmd = (
        [str(MFLUX_GENERATE_BIN)]
        if use_mflux_flux1
        else [str(MLXGEN_BIN), "generate"]
    ) + [
        "--model",
        model_arg,
        "--prompt",
        prompt,
        "--width",
        str(w),
        "--height",
        str(h),
        "--steps",
        str(steps),
        "--seed",
        str(resolved_seed),
        "--output",
        str(out_path),
        "--json-events",
    ]

    if entry and entry.get("base_model"):
        cmd.extend(["--base-model", str(entry["base_model"])])
    if effective_quantize is not None:
        cmd.extend(["--quantize", str(effective_quantize)])

    # Per-request override: i2i posterior-sampled VAE encode crashes with tiled encoding.
    low_ram = cfg.get("mlx_low_ram", True) if mlx_low_ram is None else mlx_low_ram
    if low_ram:
        cmd.append("--low-ram")
    cache_gb = int(cfg.get("mlx_cache_limit_gb", 4))
    if cache_gb > 0:
        cmd.extend(["--mlx-cache-limit-gb", str(cache_gb)])

    if (
        not use_mflux_flux1
        and entry
        and (entry.get("custom") or entry.get("unfiltered"))
        and entry.get("family")
        in {
            "qwen",
            "flux2",
            "flux3",
            "fibo",
            "z-image",
            "ernie-image",
            "wan",
            "bonsai",
        }
    ):
        cmd.extend(["--family", entry["family"]])

    strength_val: float | None = None
    effective_i2i_mode: str | None = None
    if refs:
        if is_flux2_family:
            if len(refs) >= 2:
                effective_i2i_mode = "multi-reference"
                cmd.extend(["--i2i-mode", "multi-reference", "--images", *refs])
            elif req_mode == "latent":
                effective_i2i_mode = "latent"
                strength_val = round(max(0.05, min(1.0, float(image_strength))), 3)
                cmd.extend(["--i2i-mode", "latent", "--image", refs[0], "--image-strength", str(strength_val)])
            elif req_mode == "edit-reference":
                effective_i2i_mode = "edit-reference"
                cmd.extend(["--i2i-mode", "edit-reference", "--image", refs[0]])
            else:
                # Current mlxgen generate --model <model> --image <path> flow
                effective_i2i_mode = "auto"
                cmd.extend(["--image", refs[0]])
        elif is_edit_model:
            if len(refs) >= 2:
                effective_i2i_mode = "multi-reference"
                cmd.extend(["--i2i-mode", "multi-reference", "--images", *refs])
            else:
                effective_i2i_mode = "edit-reference"
                cmd.extend(["--image", refs[0]])
            # Requested strength stays in meta; instruction-edit routes do not accept --image-strength.
            strength_val = round(max(0.05, min(1.0, float(image_strength))), 3)
        else:
            effective_i2i_mode = "latent"
            img_flag = "--image-path" if use_mflux_flux1 else "--image"
            cmd.extend([img_flag, refs[0]])
            strength_val = round(max(0.05, min(1.0, float(image_strength))), 3)
            cmd.extend(["--image-strength", str(strength_val)])
    elif input_image:
        resolved_input = str(Path(input_image).expanduser().resolve())
        if is_flux2_family and req_mode == "edit-reference":
            effective_i2i_mode = "edit-reference"
            cmd.extend(["--i2i-mode", "edit-reference", "--image", resolved_input])
        elif is_flux2_family and req_mode == "latent":
            effective_i2i_mode = "latent"
            strength_val = round(max(0.05, min(1.0, float(image_strength))), 3)
            cmd.extend(["--i2i-mode", "latent", "--image", resolved_input, "--image-strength", str(strength_val)])
        else:
            img_flag = "--image-path" if use_mflux_flux1 else "--image"
            cmd.extend([img_flag, resolved_input])
            if not is_edit_model:
                effective_i2i_mode = "latent"
                strength_val = round(max(0.05, min(1.0, float(image_strength))), 3)
                cmd.extend(["--image-strength", str(strength_val)])
            else:
                effective_i2i_mode = "edit-reference"

    if lora.strip():
        lora_arg, _ = _resolve_lora_arg(lora.strip())
        cmd.extend(["--lora-paths", lora_arg, "--lora-scales", str(round(float(lora_scale), 3))])

    # 0 = tool default; 2.0-2.5 kills waxy skin on FLUX.
    # Distilled FLUX.2 must never receive --guidance > 1.0 (mlxgen rejects it).
    effective_guidance = float(guidance or 0.0)
    if effective_guidance <= 0 and entry and entry.get("default_guidance"):
        effective_guidance = float(entry["default_guidance"])
    if refs and _is_base_flux2 and effective_guidance <= 0:
        effective_guidance = 3.5
    if _is_qwen_edit and effective_guidance <= 0:
        effective_guidance = 4.0
    if is_flux2_family and not _is_base_flux2 and effective_guidance > 1.0:
        effective_guidance = 1.0
    if effective_guidance > 0:
        cmd.extend(["--guidance", str(round(effective_guidance, 2))])

    clean_neg = (negative_prompt or "").strip()
    if clean_neg and (
        (_is_base_flux2 and effective_guidance > 1.0)
        or is_edit_model
        or not is_flux2_family
    ):
        cmd.extend(["--negative-prompt", clean_neg])

    meta = {
        "id": item_id,
        "media_type": "image",
        "mode": "scene_beat" if refs else ("i2i" if input_image else "t2i"),
        "prompt": prompt,
        "model": model,
        "lora": lora.strip() or None,
        "lora_scale": float(lora_scale) if lora.strip() else None,
        "draft_preview": bool(draft_preview),
        "width": w,
        "height": h,
        "steps": steps,
        "seed": resolved_seed,
        "input_image": input_image or (refs[0] if refs else None),
        "reference_images": refs or None,
        "i2i_mode": effective_i2i_mode,
        "image_strength": strength_val,
        "guidance": effective_guidance if effective_guidance > 0 else None,
        "quantize": effective_quantize,
        "negative_prompt": clean_neg or None,
        "mlx_low_ram": mlx_low_ram,
        "output_path": str(out_path),
        "output_url": f"/outputs/{out_path.name}",
        "parent_id": parent_id,
        "use_seedvr2_hq": bool(use_seedvr2_hq),
        "real_camera_finish": bool(real_camera_finish),
    }
    return cmd, meta


def build_video_job_args(
    *,
    prompt: str,
    model: str = "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4",
    lora: str = "",
    lora_scale: float = 0.8,
    sync_audio: bool = True,
    draft_preview: bool = True,
    width: int = 0,
    height: int = 0,
    duration_sec: float = 2.0,
    frames: int = 0,
    seed: int = -1,
    image_path: str = "",
    end_image_path: str = "",
    keyframes: list[dict[str, Any]] | None = None,
    segments: list[str] | None = None,
    strength: float = 0.85,
    parent_id: str | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """Build exact verified CLI command for LTX-2.3/2.5 (with sync audio) or Wan 2.2."""
    cfg = load_config()
    entry = _ensure_model_available(model)
    model_arg, _ = _resolve_model_arg(model)
    resolved_seed = _resolve_seed(seed)
    fps = 24

    # Uncensored-by-default LoRA for models that only have an unfiltered adapter
    # (e.g. Wan 2.2 I2V A14B + its General NSFW LoRA). Explicit lora always wins.
    if not lora.strip() and entry and entry.get("default_lora"):
        lora = str(entry["default_lora"])
        lora_scale = float(entry.get("default_lora_scale", lora_scale) or lora_scale)

    if frames <= 0:
        raw_frames = 49 if draft_preview else max(49, round(float(duration_sec) * fps) + 1)
    else:
        raw_frames = int(frames)
    snapped_frames = _snap_ltx_frames(raw_frames)

    clean_kfs = [kf for kf in (keyframes or []) if isinstance(kf, dict) and str(kf.get("path") or "").strip()]
    clean_segs = [str(s).strip() for s in (segments or []) if str(s).strip()]

    if width <= 0 or height <= 0:
        ref_for_dims = image_path or (str(clean_kfs[0]["path"]) if clean_kfs else "")
        if ref_for_dims:
            iw, ih = _read_image_dims(ref_for_dims)
            w, h = _aspect_video_dims(iw, ih, draft_preview)
        else:
            w, h = (512, 288) if draft_preview else (1280, 704)
    else:
        w, h = _snap_div32(width), _snap_div32(height)

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    item_id = uuid.uuid4().hex[:10]
    mode_tag = "draft" if draft_preview else "hq"
    out_path = OUTPUTS_DIR / f"vid_{mode_tag}_{item_id}_s{resolved_seed}.mp4"

    default_engine = "ltx-2-mlx" if "ltx" in model.lower() else "mlx-gen"
    engine = (entry.get("engine") if entry else None) or default_engine
    if engine not in VALID_VIDEO_ENGINES:
        raise ValueError(f"Unsupported video engine '{engine}' for model '{model}'.")

    if engine == "ltx-2-mlx":
        cmd = [
            str(LTX_BIN),
            "generate",
            "--model",
            model_arg,
            "--prompt",
            prompt,
            "--output",
            str(out_path),
            "-W",
            str(w),
            "-H",
            str(h),
            "--frames",
            str(snapped_frames),
            "--frame-rate",
            str(fps),
            "--seed",
            str(resolved_seed),
        ]
        # Packs like 10eros ship only the distilled (DMD-baked) transformer, so the
        # dev-transformer --two-stages-hq pipeline is unavailable even for HQ renders.
        distilled_only = bool(entry and (entry.get("distilled_only") or "10eros" in model.lower()))
        if draft_preview or distilled_only:
            cmd.append("--distilled")
        else:
            cmd.append("--two-stages-hq")
        if cfg.get("ltx_low_ram", True):
            cmd.append("--low-ram")
        if not sync_audio:
            cmd.append("--no-audio")
        # Offline lock can't resolve a HF repo id without refs/main; point the CLI
        # at the cached Gemma text-encoder snapshot directly when present.
        from .catalog import _hf_cache_dir_for_repo

        gemma_snaps = _hf_cache_dir_for_repo("mlx-community/gemma-3-12b-it-4bit") / "snapshots"
        if gemma_snaps.is_dir():
            local_snaps = sorted(
                (p for p in gemma_snaps.iterdir() if p.is_dir()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if local_snaps:
                cmd.extend(["--gemma", str(local_snaps[0])])
        if clean_kfs:
            for kf in clean_kfs:
                kf_path = str(Path(str(kf["path"])).expanduser().resolve())
                kf_frame = str(kf.get("frame", "0"))
                kf_strength = str(round(max(0.1, min(1.0, float(kf.get("strength", strength)))), 3))
                kf_binding = str(kf.get("binding", "guide"))
                if kf_binding not in {"auto", "replace", "guide"}:
                    kf_binding = "guide"
                cmd.extend(["--image", kf_path, kf_frame, kf_strength, kf_binding])
        else:
            if image_path:
                img_resolved = str(Path(image_path).expanduser().resolve())
                cmd.extend(["--image", img_resolved, "0", str(round(float(strength), 3)), "auto"])
            if end_image_path:
                end_resolved = str(Path(end_image_path).expanduser().resolve())
                cmd.extend(["--image", end_resolved, "last", str(round(float(strength), 3)), "guide"])
        for seg in clean_segs:
            cmd.extend(["--segment", seg])
        if lora.strip():
            lora_arg, _ = _resolve_lora_arg(lora.strip())
            cmd.extend(["--lora", lora_arg, str(round(float(lora_scale), 3))])
        actual_audio = bool(sync_audio)
    else:
        # mlx-gen Wan 2.2 route
        steps = (entry.get("default_steps_draft", 10) if draft_preview else entry.get("default_steps_hq", 25)) if entry else (10 if draft_preview else 25)
        cmd = [
            str(MLXGEN_BIN),
            "generate",
            "--model",
            model_arg,
            "--prompt",
            prompt,
            "--width",
            str(w),
            "--height",
            str(h),
            "--frames",
            str(snapped_frames),
            "--fps",
            str(fps),
            "--steps",
            str(steps),
            "--seed",
            str(resolved_seed),
            "--output",
            str(out_path),
            "--json-events",
        ]
        if cfg.get("mlx_low_ram", True):
            cmd.append("--low-ram")
        cache_gb = int(cfg.get("mlx_cache_limit_gb", 4))
        if cache_gb > 0:
            cmd.extend(["--mlx-cache-limit-gb", str(cache_gb)])
        if image_path:
            cmd.extend(["--image-path", str(Path(image_path).expanduser().resolve())])
        elif clean_kfs:
            cmd.extend(["--image-path", str(Path(str(clean_kfs[0]["path"])).expanduser().resolve())])
        if lora.strip():
            cmd.extend(_wan_lora_args(lora.strip(), float(lora_scale), model_arg))
        actual_audio = False

    meta = {
        "id": item_id,
        "media_type": "video",
        "mode": "scene" if clean_kfs else ("i2v" if image_path else "t2v"),
        "engine": engine,
        "prompt": prompt,
        "model": model,
        "lora": lora.strip() or None,
        "lora_scale": float(lora_scale) if lora.strip() else None,
        "sync_audio": actual_audio,
        "draft_preview": bool(draft_preview),
        "width": w,
        "height": h,
        "frames": snapped_frames,
        "fps": fps,
        "seed": resolved_seed,
        "input_image": image_path or (str(clean_kfs[0]["path"]) if clean_kfs else None),
        "end_image": end_image_path or None,
        "keyframes": clean_kfs or None,
        "segments": clean_segs or None,
        "strength": float(strength) if (image_path or end_image_path or clean_kfs) else None,
        "output_path": str(out_path),
        "output_url": f"/outputs/{out_path.name}",
        "parent_id": parent_id,
    }
    return cmd, meta


def start_image_job(**kwargs: Any) -> str:
    enforce_commercial_only(str(kwargs.get("model") or "AbstractFramework/z-image-turbo-8bit"))
    if not (MLXGEN_BIN.is_file() and os.access(MLXGEN_BIN, os.X_OK)):
        raise RuntimeError("mlx-gen runtime is not installed yet. Click Install Engine in Easy Mode or System.")
    _preflight_disk_space(1.5, "image generation")
    cmd, meta = build_image_job_args(**kwargs)
    use_seedvr2 = meta.pop("use_seedvr2_hq", False)
    entry = get_model_entry(meta["model"])
    est_ram = int((entry or {}).get("est_ram_gb") or 12)
    hw_fit = (entry or {}).get("hw_fit", "fits")
    required_gb = float(est_ram + 4)

    def _run(job_id: str) -> None:
        render_started = time.monotonic()
        offload_res: dict[str, Any] = {"offloaded": False}
        if load_config().get("auto_offload_omlx", True):
            offload_res = offload_omlx_if_needed(required_gb=required_gb, force=(hw_fit == "heavy"))
            JOB_MANAGER._emit(job_id, "log", {"line": f"[AUTO-RAM] {offload_res['reason']} (free: {offload_res.get('available_gb', '--')} GB)"})
            if offload_res.get("offloaded"):
                JOB_MANAGER._emit(job_id, "progress", {"progress": 8, "phase": "Auto-Offload LLM…", "rate": "--"})

        def _after() -> dict[str, Any]:
            out_file = Path(meta["output_path"])
            if not out_file.exists():
                raise RuntimeError(f"Expected output image not created: {out_file}")
            # Optional SeedVR2 2x upscale when promoting to HQ and SeedVR2 is cached locally
            if use_seedvr2 and not meta["draft_preview"]:
                seedvr2_entry = get_model_entry("AbstractFramework/seedvr2-3b-8bit")
                if seedvr2_entry and seedvr2_entry.get("downloaded"):
                    upscaled_path = out_file.with_name(f"{out_file.stem}_seedvr2x.png")
                    up_cmd = [
                        str(MLXGEN_BIN),
                        "upscale",
                        "--model",
                        "AbstractFramework/seedvr2-3b-8bit",
                        "--image-path",
                        str(out_file),
                        "--resolution",
                        "2x",
                        "--low-ram",
                        "--mlx-cache-limit-gb",
                        str(int(load_config().get("mlx_cache_limit_gb", 4))),
                        "--output",
                        str(upscaled_path),
                        "--json-events",
                    ]
                    JOB_MANAGER._run_subprocess(job_id, up_cmd, allow_network=False, emit_done=False)
                    if upscaled_path.exists():
                        from PIL import Image

                        try:
                            with Image.open(upscaled_path) as up_im:
                                meta["width"], meta["height"] = up_im.size
                        except Exception:
                            pass
                        meta["output_path"] = str(upscaled_path)
                        meta["output_url"] = f"/outputs/{upscaled_path.name}"
                        meta["upscaled_with"] = "AbstractFramework/seedvr2-3b-8bit"

            if meta.get("real_camera_finish"):
                try:
                    from .photo_finish import apply_real_camera_finish

                    apply_real_camera_finish(Path(meta["output_path"]), strength=1.0)
                    JOB_MANAGER._emit(job_id, "log", {"line": "[PHOTO-FINISH] Applied True Camera 35mm optical finish."})
                except Exception as exc:
                    JOB_MANAGER._emit(job_id, "log", {"line": f"[PHOTO-FINISH] Skipped: {exc}"})

            # Record the actual PNG size: requested dims have lied before
            # (640x352 requested, 480x480 delivered).
            try:
                from PIL import Image as _PILImage

                with _PILImage.open(Path(meta["output_path"])) as _im:
                    meta["actual_width"], meta["actual_height"] = _im.size
                    meta["width"], meta["height"] = _im.size
            except Exception:
                pass
            elapsed_sec = round(max(0.0, time.monotonic() - render_started), 2)
            meta["render_time_sec"] = elapsed_sec
            meta["render_time_min"] = round(elapsed_sec / 60.0, 2)
            meta["machine"] = get_machine_info()
            meta["created_at"] = datetime.now(timezone.utc).isoformat()
            save_history_item(meta)
            return meta

        try:
            two_stage = bool(not meta["draft_preview"] and meta.get("engine") == "ltx-2-mlx")
            try:
                JOB_MANAGER._run_subprocess(job_id, cmd, allow_network=False, post_hook=_after, two_stage=two_stage)
            except RuntimeError as exc:
                if _is_oom_error(str(exc)):
                    JOB_MANAGER._emit(job_id, "log", {"line": "[OOM-LADDER] Retrying image with --low-ram & reduced MLX cache…"})
                    meta["oom_recovered"] = True
                    JOB_MANAGER._run_subprocess(job_id, _inject_low_ram_flags(cmd), allow_network=False, post_hook=_after, two_stage=two_stage)
                else:
                    raise
        finally:
            if offload_res.get("offloaded") or offload_res.get("needs_restore"):
                JOB_MANAGER._emit(job_id, "log", {"line": "[AUTO-RAM] Restoring local oMLX LLM in background…"})
                schedule_omlx_restore(offload_res.get("method"))

    label = f"{'Draft' if meta['draft_preview'] else 'HQ'} Image ({meta['model']})"
    return JOB_MANAGER.start_job("image", label, _run)


def start_video_job(**kwargs: Any) -> str:
    cmd, meta = build_video_job_args(**kwargs)
    enforce_commercial_only(str(meta.get("model") or ""))
    engine = meta.get("engine") or "ltx-2-mlx"
    if engine == "ltx-2-mlx" and not (LTX_BIN.is_file() and os.access(LTX_BIN, os.X_OK)):
        raise RuntimeError("ltx-2-mlx runtime is not installed yet. Click Install Engine in Easy Mode or System.")
    if engine == "mlx-gen" and not (MLXGEN_BIN.is_file() and os.access(MLXGEN_BIN, os.X_OK)):
        raise RuntimeError("mlx-gen runtime is not installed yet. Click Install Engine in Easy Mode or System.")
    _preflight_disk_space(2.5, "video generation")
    entry = get_model_entry(meta["model"])
    est_ram = int((entry or {}).get("est_ram_gb") or 16)
    hw_fit = (entry or {}).get("hw_fit", "fits")
    required_gb = float(est_ram + (8 if not meta["draft_preview"] else 6))

    def _run(job_id: str) -> None:
        render_started = time.monotonic()
        offload_res: dict[str, Any] = {"offloaded": False}
        if load_config().get("auto_offload_omlx", True):
            offload_res = offload_omlx_if_needed(required_gb=required_gb, force=(hw_fit == "heavy" or not meta["draft_preview"]))
            JOB_MANAGER._emit(job_id, "log", {"line": f"[AUTO-RAM] {offload_res['reason']} (free: {offload_res.get('available_gb', '--')} GB)"})
            if offload_res.get("offloaded"):
                JOB_MANAGER._emit(job_id, "progress", {"progress": 8, "phase": "Auto-Offload LLM…", "rate": "--"})

        def _after() -> dict[str, Any]:
            out_file = Path(meta["output_path"])
            if not out_file.exists():
                raise RuntimeError(f"Expected output video not created: {out_file}")
            elapsed_sec = round(max(0.0, time.monotonic() - render_started), 2)
            meta["render_time_sec"] = elapsed_sec
            meta["render_time_min"] = round(elapsed_sec / 60.0, 2)
            meta["machine"] = get_machine_info()
            meta["created_at"] = datetime.now(timezone.utc).isoformat()
            save_history_item(meta)
            return meta

        try:
            two_stage = bool(not meta["draft_preview"] and meta.get("engine") == "ltx-2-mlx")
            try:
                JOB_MANAGER._run_subprocess(job_id, cmd, allow_network=False, post_hook=_after, two_stage=two_stage)
            except RuntimeError as exc:
                if _is_oom_error(str(exc)):
                    JOB_MANAGER._emit(job_id, "log", {"line": "[OOM-LADDER] Retrying video with --low-ram & reduced MLX cache…"})
                    meta["oom_recovered"] = True
                    JOB_MANAGER._run_subprocess(job_id, _inject_low_ram_flags(cmd), allow_network=False, post_hook=_after, two_stage=two_stage)
                else:
                    raise
        finally:
            if offload_res.get("offloaded") or offload_res.get("needs_restore"):
                JOB_MANAGER._emit(job_id, "log", {"line": "[AUTO-RAM] Restoring local oMLX LLM in background…"})
                schedule_omlx_restore(offload_res.get("method"))

    label = f"{'Draft' if meta['draft_preview'] else 'HQ'} {meta['mode'].upper()} ({meta['model']})"
    return JOB_MANAGER.start_job("video", label, _run)


def start_promote_hq_job(history_id: str, use_seedvr2: bool = True) -> str:
    """Lock exact seed & prompt from a completed draft and re-run at full HQ."""
    item = get_history_item(history_id)
    if not item:
        raise ValueError(f"History item not found: {history_id}")

    if item["media_type"] == "image":
        orig_w = int(item.get("width") or 512)
        orig_h = int(item.get("height") or 512)
        scale_up = max(1.0, 1024.0 / float(max(orig_w, orig_h, 1)))
        hq_w = _snap_div32(int(round(orig_w * scale_up)), minimum=512)
        hq_h = _snap_div32(int(round(orig_h * scale_up)), minimum=512)
        return start_image_job(
            prompt=item["prompt"],
            model=item["model"],
            lora=item.get("lora") or "",
            lora_scale=float(item.get("lora_scale") or 0.8),
            draft_preview=False,
            width=hq_w,
            height=hq_h,
            seed=int(item["seed"]),
            input_image=item.get("input_image") or "",
            image_strength=float(item.get("image_strength") or 0.75),
            parent_id=item["id"],
            use_seedvr2_hq=use_seedvr2,
            guidance=float(item.get("guidance") or 0.0),
            mlx_low_ram=item.get("mlx_low_ram"),
        )
    # Preserve the draft's aspect ratio and frame count (duration) when promoting video,
    # matching the same aspect helper used for I2V drafts (caps square drafts at 704x704).
    orig_w = int(item.get("width") or 512)
    orig_h = int(item.get("height") or 288)
    hq_w, hq_h = _aspect_video_dims(orig_w, orig_h, draft_preview=False)
    draft_frames = int(item.get("frames") or 49)
    return start_video_job(
        prompt=item["prompt"],
        model=item["model"],
        lora=item.get("lora") or "",
        lora_scale=float(item.get("lora_scale") or 0.8),
        sync_audio=bool(item.get("sync_audio", True)),
        draft_preview=False,
        width=hq_w,
        height=hq_h,
        frames=_snap_ltx_frames(draft_frames),
        seed=int(item["seed"]),
        image_path=item.get("input_image") or "",
        end_image_path=item.get("end_image") or "",
        keyframes=item.get("keyframes") or None,
        segments=item.get("segments") or None,
        strength=float(item.get("strength") or 0.85),
        parent_id=item["id"],
    )


def start_scene_cuts_job(
    *,
    prompt: str,
    model: str = "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4",
    keyframes: list[dict[str, Any]],
    segments: list[str] | None = None,
    sync_audio: bool = True,
    draft_preview: bool = True,
    width: int = 0,
    height: int = 0,
    frames_per_cut: int = 0,
    seed: int = -1,
) -> str:
    """Render pairwise I2V shot cuts and stitch them offline via bundled ffmpeg."""
    enforce_commercial_only(model)
    clean_kfs = [kf for kf in keyframes if isinstance(kf, dict) and str(kf.get("path") or "").strip()]
    if len(clean_kfs) < 2:
        raise ValueError("Scene cuts require at least 2 keyframe images.")
    clean_segs = [str(s).strip() for s in (segments or [])]
    cut_frames = _snap_ltx_frames(frames_per_cut if frames_per_cut > 0 else (49 if draft_preview else 73))
    base_seed = _resolve_seed(seed)
    num_cuts = len(clean_kfs) - 1
    entry = get_model_entry(model)
    est_ram = int((entry or {}).get("est_ram_gb") or 16)
    required_gb = float(est_ram + (8 if not draft_preview else 6))

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    item_id = uuid.uuid4().hex[:10]
    mode_tag = "draft" if draft_preview else "hq"
    final_path = OUTPUTS_DIR / f"vid_{mode_tag}_{item_id}_s{base_seed}.mp4"
    tmp_dir = OUTPUTS_DIR / f".tmp_scene_{item_id}"

    def _run(job_id: str) -> None:
        render_started = time.monotonic()
        offload_res: dict[str, Any] = {"offloaded": False}
        cut_paths: list[Path] = []
        list_file = tmp_dir / "cuts.txt"
        try:
            tmp_dir.mkdir(parents=True, exist_ok=True)
            if load_config().get("auto_offload_omlx", True):
                offload_res = offload_omlx_if_needed(required_gb=required_gb, force=(not draft_preview))
                JOB_MANAGER._emit(job_id, "log", {"line": f"[AUTO-RAM] {offload_res['reason']} (free: {offload_res.get('available_gb', '--')} GB)"})

            final_meta: dict[str, Any] = {}
            for i in range(num_cuts):
                seg_prompt = (clean_segs[i] if i < len(clean_segs) and clean_segs[i] else "") or prompt or "Smooth cinematic motion"
                cmd, cut_meta = build_video_job_args(
                    prompt=seg_prompt,
                    model=model,
                    sync_audio=sync_audio,
                    draft_preview=draft_preview,
                    width=width,
                    height=height,
                    frames=cut_frames,
                    seed=base_seed + i,
                    image_path=str(clean_kfs[i]["path"]),
                    end_image_path=str(clean_kfs[i + 1]["path"]),
                    strength=float(clean_kfs[i].get("strength", 0.85)),
                )
                cut_path = Path(cut_meta["output_path"])
                cut_paths.append(cut_path)
                p_start = int(5 + (i / num_cuts) * 85)
                p_end = int(5 + ((i + 1) / num_cuts) * 85)
                JOB_MANAGER._emit(job_id, "log", {"line": f"[SCENE CUT {i + 1}/{num_cuts}] {seg_prompt}"})
                JOB_MANAGER._run_subprocess(
                    job_id,
                    cmd,
                    allow_network=False,
                    emit_done=False,
                    progress_range=(p_start, p_end),
                )
                if not cut_path.exists():
                    raise RuntimeError(f"Expected scene cut not created: {cut_path}")
                if not final_meta:
                    final_meta = dict(cut_meta)

            ffmpeg_bin = _find_ffmpeg_bin()
            list_lines = [f"file '{str(p.resolve()).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for p in cut_paths]
            list_file.write_text("\n".join(list_lines) + "\n", encoding="utf-8")
            JOB_MANAGER._emit(job_id, "progress", {"progress": 93, "phase": "Stitching scene cuts (ffmpeg)…", "rate": ""})
            concat_cmd = [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(final_path)]
            res = subprocess.run(concat_cmd, capture_output=True, text=True, timeout=120)
            if res.returncode != 0 or not final_path.is_file():
                _encode_mp4_with_videotoolbox_fallback(
                    ffmpeg_bin,
                    ["-f", "concat", "-safe", "0", "-i", str(list_file)],
                    final_path,
                    audio_args=["-c:a", "aac"],
                    timeout=180,
                )

            elapsed_sec = round(max(0.0, time.monotonic() - render_started), 2)
            meta = {
                "id": item_id,
                "media_type": "video",
                "mode": "scene_cuts",
                "engine": final_meta.get("engine", "ltx-2-mlx"),
                "prompt": prompt or " | ".join(s for s in clean_segs if s),
                "model": model,
                "sync_audio": bool(final_meta.get("sync_audio", sync_audio)),
                "draft_preview": bool(draft_preview),
                "width": final_meta.get("width", 512),
                "height": final_meta.get("height", 288),
                "frames": cut_frames * num_cuts,
                "fps": 24,
                "seed": base_seed,
                "keyframes": clean_kfs,
                "segments": [s for s in clean_segs if s],
                "output_path": str(final_path),
                "output_url": f"/outputs/{final_path.name}",
                "render_time_sec": elapsed_sec,
                "render_time_min": round(elapsed_sec / 60.0, 2),
                "machine": get_machine_info(),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            save_history_item(meta)
            JOB_MANAGER._emit(job_id, "progress", {"progress": 100, "phase": "Complete · 0 GB idle RAM", "rate": "", "eta_sec": 0})
            JOB_MANAGER._emit(job_id, "done", {"result": meta})
        finally:
            for p in cut_paths:
                p.unlink(missing_ok=True)
            list_file.unlink(missing_ok=True)
            try:
                tmp_dir.rmdir()
            except OSError:
                pass
            if offload_res.get("offloaded") or offload_res.get("needs_restore"):
                JOB_MANAGER._emit(job_id, "log", {"line": "[AUTO-RAM] Restoring local oMLX LLM in background…"})
                schedule_omlx_restore(offload_res.get("method"))

    label = f"Scene Cuts ({num_cuts} shots · {model})"
    return JOB_MANAGER.start_job("video", label, _run)


def _gemma_cached_for_ltx23() -> bool:
    from .catalog import _hf_cache_dir_for_repo

    gemma_snaps = _hf_cache_dir_for_repo("mlx-community/gemma-3-12b-it-4bit") / "snapshots"
    return gemma_snaps.is_dir() and any(p.is_dir() for p in gemma_snaps.iterdir())


def check_disk_space_for_download(repo_id: str, include_engine: bool = True) -> dict[str, Any]:
    """Check free disk space before downloading a model (and any missing engine)."""
    entry = get_model_entry(repo_id)
    engine = (entry.get("engine") if entry else None) or "hf"
    role = (entry.get("role") if entry else None) or "checkpoint"
    family = (entry.get("family") if entry else "") or ""

    model_gb = _estimate_disk_gb(entry) if entry else 4.0
    required_gb = float(model_gb)
    if family == "ltx-2.3" and role == "checkpoint" and not _gemma_cached_for_ltx23():
        required_gb += 7.5

    missing_engine: str | None = None
    if include_engine:
        setup_key = _ENGINE_TO_SETUP_KEY.get(engine)
        if setup_key:
            runtimes = get_runtimes_status()
            rt = runtimes.get(setup_key) or {}
            if not rt.get("installed"):
                missing_engine = setup_key
                required_gb += float(rt.get("est_disk_gb") or 1.5)

    required_gb += 1.0  # safety headroom
    disk = get_disk_space_info(HF_HUB_CACHE)
    free_gb = float(disk["free_gb"])
    return {
        "ok": free_gb >= required_gb,
        "required_gb": round(required_gb, 1),
        "free_gb": round(free_gb, 1),
        "missing_engine": missing_engine,
        "path": disk["path"],
    }


def start_engine_install_job(engine: str) -> str:
    """Install one or all optional local MLX engines via setup.sh --only."""
    eng = (engine or "").strip().lower()
    if eng not in _VALID_INSTALL_ENGINES:
        raise ValueError(f"Unknown engine '{engine}'. Valid options: mlxgen, ltx, sharp, room360, all.")

    runtimes = get_runtimes_status()
    if eng == "all":
        needed = [k for k in ("mlxgen", "ltx", "sharp", "room360") if not (runtimes.get(k) or {}).get("installed")]
    else:
        needed = [eng] if not (runtimes.get(eng) or {}).get("installed") else []
    required_gb = round(sum(float((runtimes.get(k) or {}).get("est_disk_gb") or 1.5) for k in needed) + 0.5, 1)
    disk = get_disk_space_info(STUDIO_HOME)
    free_gb = float(disk["free_gb"])
    if free_gb < required_gb:
        raise InsufficientDiskSpaceError(
            f"Not enough free disk space to install {eng}: need ~{required_gb:.1f} GB, only {free_gb:.1f} GB free.",
            required_gb=required_gb,
            free_gb=free_gb,
        )

    setup_script = STUDIO_HOME / "setup.sh"
    if not setup_script.is_file():
        raise RuntimeError(f"Missing setup script: {setup_script}")
    cmd = ["/bin/bash", str(setup_script), "--only", eng]

    def _run(job_id: str) -> None:
        JOB_MANAGER._run_subprocess(
            job_id,
            cmd,
            allow_network=True,
            cwd=STUDIO_HOME,
            post_hook=get_runtimes_status,
            emit_done=True,
            progress_range=(5, 99),
        )

    label = "Install All MLX Engines" if eng == "all" else f"Install Engine ({eng})"
    return JOB_MANAGER.start_job("setup", label, _run, allow_queue=False)


def start_download_job(repo_id: str) -> str:
    """Explicitly download a Hugging Face model or LoRA into local cache (and missing engine)."""
    entry = get_model_entry(repo_id)
    actual_repo = entry["repo_id"] if entry else repo_id
    engine = (entry.get("engine") if entry else None) or "hf"
    if engine not in VALID_CATALOG_ENGINES:
        raise ValueError(f"Unknown model engine '{engine}' for '{actual_repo}'.")
    role = entry.get("role") if entry else "checkpoint"
    family = (entry.get("family") if entry else "") or ""

    disk_check = check_disk_space_for_download(repo_id, include_engine=True)
    if not disk_check["ok"]:
        raise InsufficientDiskSpaceError(
            f"Not enough free disk space for {actual_repo}: need ~{disk_check['required_gb']:.1f} GB "
            f"(including headroom), only {disk_check['free_gb']:.1f} GB free.",
            required_gb=disk_check["required_gb"],
            free_gb=disk_check["free_gb"],
        )

    missing_engine = disk_check["missing_engine"]

    def _build_download_cmd() -> list[str]:
        if actual_repo == "darknight9121/FLUX.2-klein-base-9B-bucket-uncensored":
            py_code = (
                "from huggingface_hub import snapshot_download; "
                f"path = snapshot_download(repo_id={actual_repo!r}, "
                "ignore_patterns=['flux-2-klein-base-9b.safetensors', '*.jpg']); "
                "print('Downloaded snapshot to:', path)"
            )
            return [str(STUDIO_PYTHON), "-c", py_code]
        if family == "ltx-2.3" and role == "checkpoint":
            need_gemma = not _gemma_cached_for_ltx23()
            gemma_snippet = (
                "; print('Also downloading Gemma 3 12B text encoder for offline LTX-2.3...'); "
                "gpath = snapshot_download(repo_id='mlx-community/gemma-3-12b-it-4bit'); "
                "print('Downloaded Gemma snapshot to:', gpath)"
                if need_gemma
                else ""
            )
            py_code = (
                "from huggingface_hub import snapshot_download; "
                f"path = snapshot_download(repo_id={actual_repo!r}); "
                "print('Downloaded snapshot to:', path)"
                + gemma_snippet
            )
            return [str(STUDIO_PYTHON), "-c", py_code]
        if engine == "mlx-gen" and role in ("checkpoint", "upscaler"):
            return [str(MLXGEN_BIN), "download", "--model", actual_repo]
        py_code = (
            "from huggingface_hub import snapshot_download; "
            f"path = snapshot_download(repo_id={actual_repo!r}); "
            "print('Downloaded snapshot to:', path)"
        )
        return [str(STUDIO_PYTHON), "-c", py_code]

    def _run(job_id: str) -> None:
        dl_range = (2, 99)
        if missing_engine:
            setup_script = STUDIO_HOME / "setup.sh"
            JOB_MANAGER._emit(
                job_id,
                "progress",
                {"progress": 2, "phase": f"Installing {missing_engine} engine…", "rate": "--", "eta_sec": None},
            )
            JOB_MANAGER._run_subprocess(
                job_id,
                ["/bin/bash", str(setup_script), "--only", missing_engine],
                allow_network=True,
                cwd=STUDIO_HOME,
                emit_done=False,
                progress_range=(2, 30),
            )
            dl_range = (30, 99)

        cmd = _build_download_cmd()

        def _after() -> dict[str, Any]:
            refreshed = scan_hf_cache()
            match = next((m for m in refreshed if m["repo_id"] == actual_repo), None)
            return {
                "repo_id": actual_repo,
                "downloaded": bool(match and match["downloaded"]),
                "disk_size_human": match["disk_size_human"] if match else "Unknown",
                "local_path": match["local_path"] if match else None,
            }

        JOB_MANAGER._run_subprocess(
            job_id,
            cmd,
            allow_network=True,
            post_hook=_after,
            progress_range=dl_range,
        )

    return JOB_MANAGER.start_job("download", f"Download {actual_repo}", _run)


def _aspect_preserved_neural_size(src_w: int, src_h: int, scale: int) -> tuple[int, int]:
    """Compute a /32-aligned canvas up to 1536px long edge for fast, OOM-safe neural detail."""
    mult = min(max(1, int(scale)), 2)
    tw = max(512, src_w * mult)
    th = max(512, src_h * mult)
    long_edge = max(tw, th)
    if long_edge > 1536:
        ratio = 1536.0 / float(long_edge)
        tw = int(round(tw * ratio))
        th = int(round(th * ratio))
    return _snap_div32(tw, minimum=512), _snap_div32(th, minimum=512)


def _compute_seedvr2_plan(
    src_w: int,
    src_h: int,
    scale: int,
    max_neural_long_edge: int = 2560,
    max_final_long_edge: int = 4096,
) -> tuple[str, int, int, int, int]:
    """Plan OOM-safe SeedVR2 neural pass dims and final optical master dims."""
    fin_w = max(32, src_w * scale)
    fin_h = max(32, src_h * scale)
    fin_long = max(fin_w, fin_h)
    if fin_long > max_final_long_edge:
        ratio = max_final_long_edge / float(fin_long)
        fin_w = max(32, int(round(fin_w * ratio)))
        fin_h = max(32, int(round(fin_h * ratio)))

    seed_w = max(32, src_w * scale)
    seed_h = max(32, src_h * scale)
    seed_long = max(seed_w, seed_h)
    if seed_long <= max_neural_long_edge:
        return f"{scale}x", seed_w, seed_h, fin_w, fin_h

    ratio = max_neural_long_edge / float(seed_long)
    seed_w = max(256, int(round(seed_w * ratio)))
    seed_h = max(256, int(round(seed_h * ratio)))
    seed_short = max(256, (min(seed_w, seed_h) // 16) * 16)
    return str(seed_short), seed_w, seed_h, fin_w, fin_h


def start_enhance_job(
    *,
    input_image: str,
    mode: str = "ultra",
    scale: int = 2,
    preset: str = "ultra_10000x",
    detail_boost: float = 0.75,
    denoise_strength: float = 0.35,
    color_boost: float = 0.65,
    ai_strength: float = 0.28,
    prompt: str = "",
    use_qwen_vision: bool = True,
    seed: int = -1,
) -> str:
    """Enhance a photo using multi-stage AI + optical mastering in isolated subprocesses."""
    src_path = Path(input_image).expanduser().resolve()
    if not src_path.is_file():
        raise ValueError(f"Source image not found: {src_path}")

    mode_clean = (mode or "ultra").strip().lower()
    if mode_clean not in {"ultra", "neural", "seedvr2", "optical"}:
        raise ValueError(f"Unsupported enhance mode: {mode}")

    scale_int = int(scale)
    if scale_int not in {1, 2, 4}:
        raise ValueError("Enhance scale must be 1, 2, or 4")

    seedvr2_entry = get_model_entry("AbstractFramework/seedvr2-3b-8bit")
    seedvr2_cached = bool(seedvr2_entry and seedvr2_entry.get("downloaded"))
    zimage_entry = get_model_entry("AbstractFramework/z-image-turbo-8bit")
    zimage_cached = bool(zimage_entry and zimage_entry.get("downloaded"))

    if mode_clean == "seedvr2" and not seedvr2_cached:
        raise ValueError(
            "SeedVR2 3B is not downloaded yet. Click Download SeedVR2 3B or choose 10,000× Ultra / Neural Re-Detail."
        )
    if mode_clean == "neural" and not zimage_cached:
        raise ValueError("Z-Image Turbo (8-bit) is not cached locally for Neural Re-Detail.")

    outputs_root = OUTPUTS_DIR.resolve()
    source_url: str | None = None
    try:
        rel_src = src_path.relative_to(outputs_root)
        source_url = f"/outputs/{rel_src.as_posix()}"
    except ValueError:
        source_url = None

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    item_id = uuid.uuid4().hex[:10]
    resolved_seed = _resolve_seed(seed)
    out_path = OUTPUTS_DIR / f"enh_{mode_clean}_{scale_int}x_{item_id}_s{resolved_seed}.png"
    tmp_neural = OUTPUTS_DIR / f".tmp_neural_{item_id}.png"
    tmp_metrics = OUTPUTS_DIR / f".tmp_metrics_{item_id}.json"

    if mode_clean == "seedvr2" or (mode_clean == "ultra" and seedvr2_cached):
        neural_engine = "seedvr2"
    elif mode_clean in {"ultra", "neural"} and zimage_cached:
        neural_engine = "zimage"
    else:
        neural_engine = "none"

    if neural_engine in {"seedvr2", "zimage"} and not (MLXGEN_BIN.is_file() and os.access(MLXGEN_BIN, os.X_OK)):
        raise RuntimeError(
            "mlx-gen runtime is not installed yet. Install the engine in Easy Mode or System, or choose Quick Crisp Fix (optical)."
        )

    def _run(job_id: str) -> None:
        render_started = time.monotonic()
        offload_res: dict[str, Any] = {"offloaded": False}
        vision_prompt = (prompt or "").strip()
        diagnosis_text = ""

        try:
            # Stage 1: Local vision LLM photo diagnosis (while oMLX is still online)
            if neural_engine == "zimage" and use_qwen_vision and not vision_prompt:
                JOB_MANAGER._emit(
                    job_id,
                    "progress",
                    {"progress": 6, "phase": "Stage 1/3 · Local vision LLM inspecting photo…", "rate": "--"},
                )
                diag = diagnose_photo_local(src_path, preset)
                vision_prompt = str(diag.get("enhancement_prompt") or "").strip()
                diagnosis_text = str(diag.get("diagnosis") or "").strip()
                if diagnosis_text:
                    JOB_MANAGER._emit(job_id, "log", {"line": f"[QWEN-VISION] {diagnosis_text}"})

            if not vision_prompt and neural_engine == "zimage":
                vision_prompt = (
                    "Ultra-sharp high-resolution photograph faithfully preserving the exact subject, "
                    "composition, lighting, and natural colors, with crisp fine surface textures, "
                    "clean edges, and natural photographic depth."
                )

            cfg = load_config()
            cache_gb = int(cfg.get("mlx_cache_limit_gb", 4))

            # Stage 2: Neural Super-Resolution or Re-Detail MLX subprocess
            if neural_engine != "none":
                est_ram = 10 if neural_engine == "seedvr2" else 12
                if cfg.get("auto_offload_omlx", True):
                    offload_res = offload_omlx_if_needed(required_gb=float(est_ram + 6), force=False)
                    JOB_MANAGER._emit(
                        job_id,
                        "log",
                        {"line": f"[AUTO-RAM] {offload_res['reason']} (free: {offload_res.get('available_gb', '--')} GB)"},
                    )
                    if offload_res.get("offloaded"):
                        JOB_MANAGER._emit(job_id, "progress", {"progress": 10, "phase": "Auto-Offload LLM…", "rate": "--"})

                if neural_engine == "seedvr2":
                    from PIL import Image, ImageOps

                    with Image.open(src_path) as im:
                        im_rgb = ImageOps.exif_transpose(im)
                        sw, sh = im_rgb.size
                    res_arg, seed_w, seed_h, final_w, final_h = _compute_seedvr2_plan(sw, sh, scale_int)
                    JOB_MANAGER._emit(
                        job_id,
                        "log",
                        {
                            "line": (
                                f"[SEEDVR2] Source {sw}×{sh} → SeedVR2 pass {seed_w}×{seed_h} "
                                f"(--resolution {res_arg}) → Master {final_w}×{final_h}"
                            )
                        },
                    )
                    JOB_MANAGER._emit(
                        job_id,
                        "progress",
                        {"progress": 15, "phase": f"Stage 2/3 · SeedVR2 3B neural pass ({seed_w}×{seed_h})…", "rate": "--"},
                    )
                    seed_cmd = [
                        str(MLXGEN_BIN),
                        "upscale",
                        "--model",
                        "AbstractFramework/seedvr2-3b-8bit",
                        "--image-path",
                        str(src_path),
                        "--resolution",
                        res_arg,
                        "--color-correction",
                        "wavelet",
                        "--vae-tiling",
                        "--output",
                        str(tmp_neural),
                        "--json-events",
                    ]
                    if cfg.get("mlx_low_ram", True):
                        seed_cmd.append("--low-ram")
                    if cache_gb > 0:
                        seed_cmd.extend(["--mlx-cache-limit-gb", str(cache_gb)])
                    JOB_MANAGER._run_subprocess(
                        job_id,
                        seed_cmd,
                        allow_network=False,
                        emit_done=False,
                        progress_range=(15, 75),
                    )
                else:
                    from PIL import Image, ImageOps

                    with Image.open(src_path) as im:
                        im_rgb = ImageOps.exif_transpose(im)
                        sw, sh = im_rgb.size
                    nw, nh = _aspect_preserved_neural_size(sw, sh, scale_int)
                    strength_clamped = round(max(0.10, min(0.55, float(ai_strength))), 3)
                    z_arg, _ = _resolve_model_arg("AbstractFramework/z-image-turbo-8bit")
                    JOB_MANAGER._emit(
                        job_id,
                        "progress",
                        {"progress": 15, "phase": f"Stage 2/3 · Z-Image Turbo neural re-detail ({nw}×{nh})…", "rate": "--"},
                    )
                    z_cmd = [
                        str(MLXGEN_BIN),
                        "generate",
                        "--model",
                        z_arg,
                        "--prompt",
                        vision_prompt,
                        "--width",
                        str(nw),
                        "--height",
                        str(nh),
                        "--steps",
                        "9",
                        "--seed",
                        str(resolved_seed),
                        "--image",
                        str(src_path),
                        "--image-strength",
                        str(strength_clamped),
                        "--output",
                        str(tmp_neural),
                        "--json-events",
                    ]
                    if cfg.get("mlx_low_ram", True):
                        z_cmd.append("--low-ram")
                    if cache_gb > 0:
                        z_cmd.extend(["--mlx-cache-limit-gb", str(cache_gb)])
                    JOB_MANAGER._run_subprocess(
                        job_id,
                        z_cmd,
                        allow_network=False,
                        emit_done=False,
                        progress_range=(15, 75),
                    )

            # Stage 3: Optical Pro Mastering & Neural Identity/Color Fusion
            JOB_MANAGER._emit(
                job_id,
                "progress",
                {"progress": 76 if neural_engine != "none" else 10, "phase": "Stage 3/3 · Pro optical mastering & fusion…", "rate": "--"},
            )
            opt_cmd = [
                str(MLXGEN_PYTHON),
                str(STUDIO_HOME / "studio_core" / "photo_enhance.py"),
                "--input",
                str(src_path),
                "--output",
                str(out_path),
                "--scale",
                str(scale_int),
                "--preset",
                preset,
                "--detail",
                str(round(float(detail_boost), 3)),
                "--denoise",
                str(round(float(denoise_strength), 3)),
                "--color",
                str(round(float(color_boost), 3)),
                "--metrics-json",
                str(tmp_metrics),
            ]
            neural_applied = tmp_neural.exists()
            if neural_applied:
                neural_blend = 0.88 if neural_engine == "seedvr2" else round(0.45 + 0.55 * min(1.0, float(ai_strength) / 0.45), 3)
                opt_cmd.extend([
                    "--neural-image",
                    str(tmp_neural),
                    "--neural-mode",
                    neural_engine,
                    "--neural-blend",
                    str(neural_blend),
                ])
            elif neural_engine != "none":
                JOB_MANAGER._emit(
                    job_id,
                    "log",
                    {"line": "[NEURAL] Stage 2 produced no output file; continuing with optical-only mastering (no neural blend applied)."},
                )
            def _finalize_enhance() -> dict[str, Any]:
                if not out_path.exists():
                    raise RuntimeError(f"Expected enhanced photo not created: {out_path}")

                metrics: dict[str, Any] = {}
                if tmp_metrics.exists():
                    try:
                        metrics = json.loads(tmp_metrics.read_text(encoding="utf-8"))
                    except Exception:
                        metrics = {}

                if not metrics:
                    from PIL import Image

                    with Image.open(src_path) as sim, Image.open(out_path) as oim:
                        metrics = {
                            "src_w": sim.width,
                            "src_h": sim.height,
                            "out_w": oim.width,
                            "out_h": oim.height,
                        }

                if neural_applied and neural_engine == "seedvr2":
                    model_label = "10,000× Ultra (SeedVR2 3B + Optical Master)" if mode_clean == "ultra" else "SeedVR2 3B Super-Res + Optical"
                elif neural_applied and neural_engine == "zimage":
                    model_label = "10,000× Ultra (Z-Image Turbo MLX + Optical Master)" if mode_clean == "ultra" else "Neural Re-Detail (Z-Image Turbo MLX)"
                else:
                    model_label = "Optical Pro Master (OpenCV LAB)"

                elapsed_sec = round(max(0.0, time.monotonic() - render_started), 2)
                meta = {
                    "id": item_id,
                    "media_type": "image",
                    "mode": "enhance",
                    "enhance_mode": mode_clean,
                    "enhance_preset": preset,
                    "enhance_scale": scale_int,
                    "neural_engine": neural_engine if neural_applied else "none",
                    "prompt": vision_prompt or f"Photo Enhance ({mode_clean}, {scale_int}×, {preset})",
                    "diagnosis": diagnosis_text or None,
                    "model": model_label,
                    "draft_preview": False,
                    "source_image": str(src_path),
                    "source_url": source_url,
                    "source_width": int(metrics.get("src_w") or 0),
                    "source_height": int(metrics.get("src_h") or 0),
                    "width": int(metrics.get("out_w") or 0),
                    "height": int(metrics.get("out_h") or 0),
                    "sharpness_before": metrics.get("sharpness_before"),
                    "sharpness_after": metrics.get("sharpness_after"),
                    "sharpness_gain_pct": metrics.get("sharpness_gain_pct"),
                    "seed": resolved_seed,
                    "output_path": str(out_path),
                    "output_url": f"/outputs/{out_path.name}",
                    "render_time_sec": elapsed_sec,
                    "render_time_min": round(elapsed_sec / 60.0, 2),
                    "machine": get_machine_info(),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
                save_history_item(meta)
                return meta

            JOB_MANAGER._run_subprocess(
                job_id,
                opt_cmd,
                allow_network=False,
                post_hook=_finalize_enhance,
                emit_done=True,
                progress_range=(76, 99) if neural_engine != "none" else (10, 99),
            )
        finally:
            tmp_neural.unlink(missing_ok=True)
            tmp_metrics.unlink(missing_ok=True)
            if offload_res.get("offloaded") or offload_res.get("needs_restore"):
                JOB_MANAGER._emit(job_id, "log", {"line": "[AUTO-RAM] Restoring local oMLX LLM in background…"})
                schedule_omlx_restore(offload_res.get("method"))

    summary = f"Enhance {scale_int}× ({mode_clean})"
    return JOB_MANAGER.start_job("enhance", summary, _run)


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for name in files:
                fp = Path(root) / name
                try:
                    total += fp.stat().st_size
                except OSError:
                    continue
    except OSError:
        return total
    return total


def _fmt_bytes_human(num_bytes: int) -> str:
    val = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{val:.1f} TB"


def get_storage_summary() -> dict[str, Any]:
    """Return local disk usage breakdown across outputs, thumbs, uploads, HF cache, and engines."""
    thumbs_b = _dir_size_bytes(THUMBS_DIR)
    uploads_b = _dir_size_bytes(UPLOADS_DIR)
    outputs_total_b = _dir_size_bytes(OUTPUTS_DIR)
    outputs_media_b = max(0, outputs_total_b - thumbs_b - uploads_b)
    hf_cache_b = _dir_size_bytes(HF_HUB_CACHE)
    engines_b = _dir_size_bytes(STUDIO_HOME / "engines")
    return {
        "outputs_bytes": outputs_media_b,
        "outputs_human": _fmt_bytes_human(outputs_media_b),
        "thumbs_bytes": thumbs_b,
        "thumbs_human": _fmt_bytes_human(thumbs_b),
        "uploads_bytes": uploads_b,
        "uploads_human": _fmt_bytes_human(uploads_b),
        "hf_cache_bytes": hf_cache_b,
        "hf_cache_human": _fmt_bytes_human(hf_cache_b),
        "engines_bytes": engines_b,
        "engines_human": _fmt_bytes_human(engines_b),
        "outputs_dir": str(OUTPUTS_DIR),
        "hf_cache_dir": str(HF_HUB_CACHE),
        "disk": get_disk_space_info(OUTPUTS_DIR),
    }


def reclaim_storage(targets: list[str]) -> dict[str, Any]:
    """Safely clear disposable caches (thumbs, unreferenced uploads) when idle."""
    if JOB_MANAGER.get_active_job():
        raise RuntimeError("Stop the active render or download before reclaiming cache space.")
    valid_targets = {"thumbs", "uploads"}
    requested = [str(t).strip().lower() for t in (targets or []) if str(t).strip()]
    if not requested:
        raise ValueError("Specify at least one target: thumbs, uploads.")
    for t in requested:
        if t not in valid_targets:
            raise ValueError(f"Unknown reclaim target '{t}'. Allowed: thumbs, uploads.")

    freed = 0
    warnings: list[str] = []
    if "thumbs" in requested and THUMBS_DIR.is_dir():
        for ext in ("jpg", "webp"):
            for f in THUMBS_DIR.glob(f"*.{ext}"):
                try:
                    freed += f.stat().st_size
                    f.unlink(missing_ok=True)
                except OSError:
                    continue

    if "uploads" in requested and UPLOADS_DIR.is_dir():
        referenced, ok = collect_referenced_upload_paths()
        if not ok:
            warnings.append(
                "Upload history could not be trusted (corrupt history.json or trash index), "
                "so uploads were NOT scanned and nothing was deleted. Fix or reset history, then retry."
            )
        if ok:
            uploads_root = UPLOADS_DIR.resolve()
            managed_prefixes = ("upload_", "room_", "video_", "splat_")
            for f in UPLOADS_DIR.iterdir():
                try:
                    if not f.name.startswith(managed_prefixes):
                        continue
                    if f.is_symlink() or not f.is_file():
                        continue
                    rp = f.resolve()
                    if uploads_root not in rp.parents:
                        continue
                    if rp in referenced:
                        continue
                    size = f.stat().st_size
                    f.unlink(missing_ok=True)
                    freed += size
                except OSError:
                    continue

    try:
        studio_db.optimize_db()
    except Exception:
        pass
    return {
        "bytes_freed": freed,
        "mb_freed": round(freed / (1024 * 1024), 2),
        "warnings": warnings,
        "summary": get_storage_summary(),
    }


def get_app_versions() -> dict[str, Any]:
    """Read local studio, mlx-gen, and ltx-2-mlx versions without network calls."""
    cfg = load_config()
    studio_commit = ""
    if (STUDIO_HOME / ".git").exists():
        try:
            r = subprocess.run(
                ["git", "-C", str(STUDIO_HOME), "rev-parse", "--short", "HEAD"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if r.returncode == 0:
                studio_commit = r.stdout.strip()
        except Exception:
            pass

    mlx_gen_ver = "unknown"
    try:
        r = subprocess.run(
            [str(MLXGEN_PYTHON), "-c", "import importlib.metadata as m; print(m.version('mlx-gen'))"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if r.returncode == 0 and r.stdout.strip():
            mlx_gen_ver = r.stdout.strip()
    except Exception:
        pass

    ltx_ver = "unknown"
    ltx_toml = STUDIO_HOME / "engines" / "ltx-2-mlx" / "pyproject.toml"
    if ltx_toml.is_file():
        m = re.search(r'^version\s*=\s*"([^"]+)"', ltx_toml.read_text(encoding="utf-8", errors="ignore"), re.M)
        if m:
            ltx_ver = m.group(1)

    return {
        "studio_version": APP_VERSION,
        "studio_commit": studio_commit,
        "mlx_gen": mlx_gen_ver,
        "ltx_2_mlx": ltx_ver,
        "offline_lock": bool(cfg.get("offline_lock", True)),
    }


def start_app_update_job() -> str:
    """Run macos_app/update_app.sh as an isolated streaming job (network allowed)."""
    updater = STUDIO_HOME / "macos_app" / "update_app.sh"
    if not updater.is_file():
        updater = STUDIO_HOME / "setup.sh"
    cmd = ["/bin/bash", str(updater)]

    def _run(job_id: str) -> None:
        JOB_MANAGER._run_subprocess(
            job_id,
            cmd,
            allow_network=True,
            post_hook=get_app_versions,
            emit_done=True,
            progress_range=(5, 99),
        )

    return JOB_MANAGER.start_job("update", "Update App & MLX Engines", _run, allow_queue=False)


def _resolve_sharp_checkpoint() -> Path | None:
    """Locate cached apple/Sharp .pt checkpoint offline."""
    from .catalog import _hf_cache_dir_for_repo
    from .config import MODELS_DIR

    snaps_dir = _hf_cache_dir_for_repo("apple/Sharp") / "snapshots"
    if snaps_dir.is_dir():
        for snap in sorted((p for p in snaps_dir.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True):
            pts = sorted(snap.glob("sharp_*.pt")) or sorted(snap.glob("*.pt"))
            if pts:
                return pts[0]
    for cand_dir in (MODELS_DIR / "Sharp", MODELS_DIR / "apple--Sharp"):
        if cand_dir.is_dir():
            pts = sorted(cand_dir.glob("sharp_*.pt")) or sorted(cand_dir.glob("*.pt"))
            if pts:
                return pts[0]
    return None


_PLY_HEADER_SCAN_LIMIT = 1 << 20  # 1 MiB hard cap; real 3DGS headers are ~1.5 KB


def _parse_ply_vertex_count(ply_path: Path) -> int:
    """Return the PLY vertex count, or 0 when absent/unreadable (fail-soft).

    Audit 2026-12-28 (Cycle 014): the previous fixed 4096-byte window silently
    returned 0 for headers larger than 4 KB (many-property 3DGS exports), so
    history could record gaussian_count 0 for a valid splat. Scan line-by-line
    until ``end_header`` (or the vertex element) with a 1 MiB cap instead,
    keeping the same 0-on-failure contract.
    """
    try:
        with ply_path.open("rb") as fh:
            magic = fh.readline(16)
            if magic.rstrip(b"\r\n") != b"ply":
                return 0
            scanned = len(magic)
            count = 0
            while scanned < _PLY_HEADER_SCAN_LIMIT:
                line = fh.readline(min(_PLY_HEADER_SCAN_LIMIT - scanned, 4096))
                if not line:
                    break  # EOF before end_header
                scanned += len(line)
                stripped = line.strip()
                if stripped == b"end_header":
                    break
                m = re.match(rb"^element\s+vertex\s+(\d+)", stripped)
                if m:
                    count = int(m.group(1))
                    break
            return count
    except Exception:
        return 0


def start_world_3d_job(input_image: str, device: str = "mps") -> str:
    """Run Apple SHARP 3D Gaussian Splatting offline on a single input photo."""
    enforce_commercial_only("apple/Sharp")
    if not SHARP_PYTHON.is_file():
        raise RuntimeError("ml-sharp runtime is not installed yet. Run System -> Update App & Engines or setup.sh.")
    if not SHARP_SCRIPT.is_file():
        raise RuntimeError(f"Missing SHARP runner script: {SHARP_SCRIPT}")
    ckpt = _resolve_sharp_checkpoint()
    if ckpt is None:
        raise RuntimeError("Apple SHARP 3D model is not downloaded yet (~2.8 GB). Click Download in the 3D or Models tab.")

    src_path = Path(input_image).expanduser().resolve()
    if not src_path.is_file():
        raise ValueError(f"Input image not found: {src_path}")

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    item_id = uuid.uuid4().hex[:10]
    out_ply = OUTPUTS_DIR / f"world_{item_id}.ply"
    source_url = None
    outputs_root = OUTPUTS_DIR.resolve()
    if outputs_root in src_path.parents:
        source_url = f"/outputs/{src_path.relative_to(outputs_root).as_posix()}"

    cmd = [
        str(SHARP_PYTHON),
        str(SHARP_SCRIPT),
        "-i",
        str(src_path),
        "-o",
        str(out_ply),
        "-c",
        str(ckpt),
        "--device",
        device if device in ("mps", "cpu", "default") else "mps",
    ]

    def _run(job_id: str) -> None:
        render_started = time.monotonic()

        def _after() -> dict[str, Any]:
            if not out_ply.is_file():
                raise RuntimeError(f"Expected 3D splat not created: {out_ply}")
            gauss_count = _parse_ply_vertex_count(out_ply)
            width, height = 0, 0
            try:
                from PIL import Image

                with Image.open(src_path) as im:
                    width, height = im.size
            except Exception:
                pass
            elapsed_sec = round(max(0.0, time.monotonic() - render_started), 2)
            meta = {
                "id": item_id,
                "media_type": "world_3d",
                "mode": "3dgs",
                "engine": "ml-sharp",
                "prompt": f"3D Environment from {src_path.name}",
                "model": "apple/Sharp",
                "draft_preview": False,
                "width": width,
                "height": height,
                "gaussian_count": gauss_count,
                "source_image": str(src_path),
                "source_url": source_url,
                "output_path": str(out_ply),
                "output_url": f"/outputs/{out_ply.name}",
                "ply_url": f"/outputs/{out_ply.name}",
                "render_time_sec": elapsed_sec,
                "render_time_min": round(elapsed_sec / 60.0, 2),
                "machine": get_machine_info(),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            save_history_item(meta)
            return meta

        JOB_MANAGER._run_subprocess(
            job_id,
            cmd,
            allow_network=False,
            post_hook=_after,
            emit_done=True,
            progress_range=(8, 99),
        )

    return JOB_MANAGER.start_job("world_3d", f"3D World ({src_path.name})", _run)


def import_splat_file(src_path: Path, display_name: str = "") -> dict[str, Any]:
    """Import an external .ply (binary LE/BE or ASCII) or .spz Gaussian Splat into OUTPUTS_DIR."""
    from .splat_post import read_ply_gaussians, render_splat_preview_png, validate_splat_file, write_ply_gaussians

    info = validate_splat_file(src_path)
    ext = ".spz" if info["format"] == "spz" else ".ply"
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    item_id = uuid.uuid4().hex[:10]
    out_file = OUTPUTS_DIR / f"world_{item_id}{ext}"

    ply_data: dict[str, Any] | None = None
    if info["format"] == "ply" and info.get("ply_encoding") != "binary_little_endian":
        # Normalize ASCII / big-endian PLY to binary_little_endian for WebGL2 SplatViewer
        ply_data = read_ply_gaussians(src_path)
        write_ply_gaussians(out_file, ply_data)
    else:
        shutil.copy2(src_path, out_file)

    preview_path = OUTPUTS_DIR / f"world_{item_id}_preview.png"
    source_image: str | None = None
    source_url: str | None = None
    try:
        render_splat_preview_png(ply_data if ply_data is not None else out_file, preview_path)
        if preview_path.is_file():
            source_image = str(preview_path)
            source_url = f"/outputs/{preview_path.name}"
    except Exception:
        pass

    label = sanitize_filename(display_name or src_path.stem) or "Imported 3D Splat"
    meta: dict[str, Any] = {
        "id": item_id,
        "media_type": "world_3d",
        "mode": "3dgs_import",
        "engine": "import",
        "prompt": f"Imported 3D Splat ({label})",
        "model": info["format"].upper(),
        "draft_preview": False,
        "width": 0,
        "height": 0,
        "gaussian_count": int(info["gaussian_count"]),
        "sh_degree": int(info.get("sh_degree", 0)),
        "room_mode": "walk" if int(info["gaussian_count"]) >= 250000 else "orbit",
        "source_image": source_image,
        "source_url": source_url,
        "output_path": str(out_file),
        "output_url": f"/outputs/{out_file.name}",
        "file_size_bytes": out_file.stat().st_size,
        "render_time_sec": 0.0,
        "render_time_min": 0.0,
        "machine": get_machine_info(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if ext == ".ply":
        meta["ply_url"] = f"/outputs/{out_file.name}"
    else:
        meta["spz_url"] = f"/outputs/{out_file.name}"
    save_history_item(meta)
    return meta


def _validate_world_splat_source(ply_path: Path) -> Path:
    raw = Path(ply_path).expanduser()
    if raw.is_symlink():
        raise ValueError("Symlink splat paths are not allowed.")
    src = raw.resolve()
    outputs_root = OUTPUTS_DIR.resolve()
    if outputs_root not in src.parents:
        raise ValueError("Splat file must stay inside the studio outputs directory.")
    for forbidden in (TRASH_DIR.resolve(), THUMBS_DIR.resolve()):
        if src == forbidden or forbidden in src.parents:
            raise ValueError("Splat file cannot be inside trash or thumbs.")
    models_root = MODELS_DIR.resolve()
    if src == models_root or models_root in src.parents:
        raise ValueError("Splat file cannot be inside the models directory.")
    if src.is_symlink():
        raise ValueError("Symlink splat paths are not allowed.")
    return src


def convert_splat_to_spz(ply_path: Path) -> dict[str, Any]:
    """Convert an existing studio .ply Gaussian Splat to compressed .spz."""
    from .splat_post import encode_spz

    src = _validate_world_splat_source(ply_path)
    if not src.is_file() or src.suffix.lower() != ".ply":
        raise ValueError("Only studio .ply files can be converted to .spz.")
    outputs_root = OUTPUTS_DIR.resolve()
    out_spz = src.with_suffix(".spz")
    if out_spz.exists() or out_spz.is_symlink():
        short_id = uuid.uuid4().hex[:8]
        out_spz = src.with_name(f"{src.stem}_{short_id}.spz")
        while out_spz.exists() or out_spz.is_symlink():
            short_id = uuid.uuid4().hex[:8]
            out_spz = src.with_name(f"{src.stem}_{short_id}.spz")
    tmp_spz = src.parent / f".tmp_spz_{uuid.uuid4().hex[:8]}.spz"
    try:
        stats = encode_spz(src, tmp_spz)
        os.replace(tmp_spz, out_spz)
    except Exception:
        try:
            tmp_spz.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    rel = out_spz.relative_to(outputs_root).as_posix()
    stats["spz_path"] = str(out_spz)
    stats["spz_url"] = f"/outputs/{rel}"
    return stats


def clean_splat_file(ply_path: Path, *, level_floor: bool = True, prune_floaters: bool = True) -> dict[str, Any]:
    """Level floor plane and prune floating artifacts on a studio .ply or .spz splat."""
    from .splat_post import condition_room_splat, decode_spz, encode_spz

    src = _validate_world_splat_source(ply_path)
    ext = src.suffix.lower()
    if not src.is_file() or ext not in {".ply", ".spz"}:
        raise ValueError("Floor leveling & floater cleanup requires a .ply or .spz file.")

    outputs_root = OUTPUTS_DIR.resolve()
    short_id = uuid.uuid4().hex[:8]
    out_ply = src.with_name(f"{src.stem}_clean_{short_id}.ply")
    out_meta = out_ply.with_suffix(".meta.json")
    out_spz = out_ply.with_suffix(".spz")
    parent = src.parent
    tmp_out_ply = parent / f".tmp_clean_{short_id}.ply"
    tmp_out_meta = tmp_out_ply.with_suffix(".meta.json")
    tmp_spz = parent / f".tmp_clean_{short_id}.spz"
    created: list[Path] = []
    try:
        with tempfile.TemporaryDirectory() as td:
            if ext == ".spz":
                src_work = Path(td) / "decoded.ply"
                decode_spz(src, src_work)
            else:
                src_work = src
            meta = condition_room_splat(
                src_work,
                tmp_out_ply,
                level_floor=level_floor,
                prune_floaters=prune_floaters,
            )
        spz_stats: dict[str, Any] | None = None
        if ext == ".spz" or src.with_suffix(".spz").is_file():
            spz_stats = encode_spz(tmp_out_ply, tmp_spz)
        os.replace(tmp_out_ply, out_ply)
        created.append(out_ply)
        os.replace(tmp_out_meta, out_meta)
        created.append(out_meta)
        if spz_stats is not None:
            os.replace(tmp_spz, out_spz)
            created.append(out_spz)
            meta["compression_ratio"] = spz_stats.get("compression_ratio")
        if ext == ".spz":
            meta["output_url"] = f"/outputs/{out_spz.relative_to(outputs_root).as_posix()}"
            meta["spz_url"] = meta["output_url"]
            meta["ply_url"] = f"/outputs/{out_ply.relative_to(outputs_root).as_posix()}"
            meta["meta_url"] = f"/outputs/{out_meta.relative_to(outputs_root).as_posix()}"
            return meta
        meta["output_url"] = f"/outputs/{out_ply.relative_to(outputs_root).as_posix()}"
        meta["meta_url"] = f"/outputs/{out_meta.relative_to(outputs_root).as_posix()}"
        if spz_stats is not None:
            meta["spz_url"] = f"/outputs/{out_spz.relative_to(outputs_root).as_posix()}"
        return meta
    except Exception:
        for p in (tmp_out_ply, tmp_out_meta, tmp_spz, *created):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def start_room360_job(
    *,
    video_path: str | None = None,
    photo_paths: list[str] | None = None,
    quality: str = "balanced",
    room_name: str = "",
) -> str:
    """Reconstruct a full 360° walkable room from a walkthrough video or photo set via SfM + Metal Brush."""
    from .room360 import (
        build_sfm_script,
        check_room360_runtime,
        extract_sharp_keyframes,
        prepare_photo_set,
    )
    from .splat_post import condition_room_splat, encode_spz

    rt = check_room360_runtime(STUDIO_HOME)
    if not rt["installed"]:
        raise RuntimeError(
            f"360° Room Engine not installed ({rt['detail']}). "
            "Click 'Install 360° Engine' in the 3D tab or run ./setup.sh --only room360."
        )
    if not video_path and not photo_paths:
        raise ValueError("Provide either a room walkthrough video or 6+ room photos.")
    _preflight_disk_space(4.0, "360° Room")

    qual_steps = {"fast": 6000, "balanced": 12000, "ultra": 20000}.get((quality or "balanced").lower(), 12000)
    target_frames = {"fast": 42, "balanced": 64, "ultra": 96}.get((quality or "balanced").lower(), 64)

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    item_id = uuid.uuid4().hex[:10]
    work_dir = STUDIO_HOME / "tmp_room360" / item_id
    out_ply = OUTPUTS_DIR / f"room360_{item_id}.ply"
    out_spz = OUTPUTS_DIR / f"room360_{item_id}.spz"
    label_name = (room_name or "").strip() or (Path(video_path).stem if video_path else "360 Room")

    def _run(job_id: str) -> None:
        render_started = time.monotonic()
        try:
            images_dir = work_dir / "images"
            JOB_MANAGER._emit(job_id, "progress", {"progress": 5, "phase": "Preparing room views…", "rate": "--"})
            if video_path:
                views = extract_sharp_keyframes(
                    Path(video_path),
                    images_dir,
                    target_frames=target_frames,
                    ffmpeg_bin=find_ffmpeg_bin(),
                    log_cb=lambda msg: JOB_MANAGER._emit(job_id, "log", {"line": msg}),
                )
            else:
                views = prepare_photo_set([Path(p) for p in (photo_paths or [])], images_dir)
                JOB_MANAGER._emit(job_id, "progress", {"progress": 12, "phase": f"Prepared {len(views)} room photos.", "rate": "--"})

            # Save representative cover thumbnail from first sharp view
            cover_path = OUTPUTS_DIR / f"room360_{item_id}_cover.jpg"
            shutil.copy2(views[0], cover_path)

            # Stage 1: SfM camera pose & sparse point cloud
            JOB_MANAGER._emit(job_id, "progress", {"progress": 16, "phase": "Solving 360° camera poses (SfM)…", "rate": "--"})
            if rt["sfm_python"]:
                sfm_cmd = [str(rt["sfm_python"]), "-c", build_sfm_script(), str(work_dir)]
            else:
                sfm_cmd = [
                    str(rt["colmap_path"]),
                    "automatic_reconstructor",
                    "--workspace_path",
                    str(work_dir),
                    "--image_path",
                    str(images_dir),
                    "--dense",
                    "0",
                ]
            JOB_MANAGER._run_subprocess(
                job_id,
                sfm_cmd,
                allow_network=False,
                emit_done=False,
                progress_range=(16, 40),
            )

            # Stage 2: Native Apple Metal 3DGS training via Brush
            JOB_MANAGER._emit(
                job_id,
                "progress",
                {"progress": 42, "phase": f"Training 360° Gaussian Splat on Apple Metal ({qual_steps} steps)…", "rate": "--"},
            )
            brush_out_dir = work_dir / "brush_out"
            brush_out_dir.mkdir(parents=True, exist_ok=True)
            brush_cmd = [
                str(rt["brush_path"]),
                str(work_dir),
                "--total-steps",
                str(qual_steps),
                "--export-every",
                str(qual_steps),
                "--sh-degree",
                "3",
                "--export-path",
                str(brush_out_dir),
                "--export-name",
                "room.ply",
            ]
            JOB_MANAGER._run_subprocess(
                job_id,
                brush_cmd,
                allow_network=False,
                emit_done=False,
                progress_range=(42, 88),
            )

            trained_ply = brush_out_dir / "room.ply"
            if not trained_ply.is_file():
                cands = sorted(brush_out_dir.glob("*.ply"), key=lambda p: p.stat().st_mtime, reverse=True)
                if cands:
                    trained_ply = cands[0]
            if not trained_ply.is_file():
                raise RuntimeError("Brush finished without producing a .ply output.")

            # Stage 3: Auto floor leveling, floater pruning & .spz compression
            JOB_MANAGER._emit(
                job_id,
                "progress",
                {"progress": 91, "phase": "Leveling floor, pruning floaters & compressing .SPZ…", "rate": "--"},
            )
            cond = condition_room_splat(trained_ply, out_ply, level_floor=True, prune_floaters=True, room_mode="walk")
            spz_stats = encode_spz(out_ply, out_spz)

            elapsed_sec = round(max(0.0, time.monotonic() - render_started), 2)
            meta = {
                "id": item_id,
                "media_type": "world_3d",
                "mode": "room_360",
                "engine": "brush-metal",
                "prompt": f"360° Room · {label_name}",
                "model": f"Brush Metal ({qual_steps // 1000}K)",
                "draft_preview": False,
                "width": 1600,
                "height": 900,
                "gaussian_count": int(cond.get("point_count") or _parse_ply_vertex_count(out_ply)),
                "sh_degree": int(cond.get("sh_degree", 3)),
                "room_mode": "walk",
                "source_image": str(cover_path),
                "source_url": f"/outputs/{cover_path.name}",
                "output_path": str(out_spz),
                "output_url": f"/outputs/{out_spz.name}",
                "ply_url": f"/outputs/{out_ply.name}",
                "spz_url": f"/outputs/{out_spz.name}",
                "meta_url": f"/outputs/{out_ply.with_suffix('.meta.json').name}",
                "compression_ratio": spz_stats.get("compression_ratio"),
                "render_time_sec": elapsed_sec,
                "render_time_min": round(elapsed_sec / 60.0, 2),
                "machine": get_machine_info(),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            save_history_item(meta)
            JOB_MANAGER._emit(job_id, "progress", {"progress": 100, "phase": "Complete", "rate": "", "eta_sec": 0})
            JOB_MANAGER._emit(job_id, "done", {"result": meta})
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    return JOB_MANAGER.start_job("world_3d", f"360° Room ({label_name})", _run)


def start_panorama_room_job(
    *,
    image_path: str,
    room_name: str = "",
    face_size: int = 512,
    quality: str = "balanced",
) -> str:
    """Synthesize an enclosed 360° room from a single equirectangular panorama."""
    from .room360 import build_panorama_room, check_room360_runtime

    _rt = check_room360_runtime(STUDIO_HOME)
    if not _rt["installed"]:
        raise RuntimeError(
            f"360° Room Engine not installed ({_rt['detail']}). Run ./setup.sh --only room360."
        )
    _preflight_disk_space(3.0, "Panorama Room")

    label_name = (room_name or "").strip() or f"Panorama Room ({Path(image_path).stem})"

    def _run(job_id: str) -> None:
        render_started = time.monotonic()
        meta = build_panorama_room(
            image_path,
            room_name=label_name,
            face_size=face_size,
            quality=quality,
            studio_home=STUDIO_HOME,
            outputs_dir=OUTPUTS_DIR,
            run_subprocess_cb=lambda cmd, prange: JOB_MANAGER._run_subprocess(
                job_id,
                cmd,
                allow_network=False,
                emit_done=False,
                progress_range=prange,
            ),
            progress_cb=lambda msg, pct: JOB_MANAGER._emit(
                job_id, "progress", {"progress": int(pct), "phase": msg, "rate": "--"}
            ),
        )
        elapsed_sec = round(max(0.0, time.monotonic() - render_started), 2)
        meta["render_time_sec"] = elapsed_sec
        meta["render_time_min"] = round(elapsed_sec / 60.0, 2)
        save_history_item(meta)
        JOB_MANAGER._emit(job_id, "progress", {"progress": 100, "phase": "Complete", "rate": "", "eta_sec": 0})
        JOB_MANAGER._emit(job_id, "done", {"result": meta})

    return JOB_MANAGER.start_job("world_3d", f"Panorama Room ({label_name})", _run)


def start_video_extend_job(
    *,
    video_path: str,
    prompt: str = "Continue the scene smoothly with natural motion",
    model: str = "MLXBits/ltx-2.3-10eros-v1.3-dmd-mlx-q4",
    sync_audio: bool = True,
    draft_preview: bool = True,
    extend_sec: float = 2.0,
    seed: int = -1,
) -> str:
    """Extend an uploaded video clip by extracting its final frame, running I2V, and stitching via ffmpeg."""
    enforce_commercial_only(model)
    src = Path(video_path).expanduser().resolve()
    if not src.is_file():
        raise ValueError(f"Source video not found: {src}")

    entry = _ensure_model_available(model)
    engine = (entry.get("engine") if entry else None) or ("ltx-2-mlx" if "ltx" in model.lower() else "mlx-gen")
    if engine == "ltx-2-mlx" and not (LTX_BIN.is_file() and os.access(LTX_BIN, os.X_OK)):
        raise RuntimeError("ltx-2-mlx runtime is not installed yet. Click Install Engine in Easy Mode or System.")
    if engine == "mlx-gen" and not (MLXGEN_BIN.is_file() and os.access(MLXGEN_BIN, os.X_OK)):
        raise RuntimeError("mlx-gen runtime is not installed yet. Click Install Engine in Easy Mode or System.")

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    item_id = uuid.uuid4().hex[:10]
    tmp_dir = OUTPUTS_DIR / f".tmp_extend_{item_id}"
    last_frame_path = tmp_dir / "last_frame.png"
    norm_src_path = tmp_dir / "src_norm.mp4"
    norm_ext_path = tmp_dir / "ext_norm.mp4"
    list_file = tmp_dir / "concat.txt"
    mode_tag = "draft" if draft_preview else "hq"
    resolved_seed = _resolve_seed(seed)
    final_path = OUTPUTS_DIR / f"vid_ext_{mode_tag}_{item_id}_s{resolved_seed}.mp4"
    ext_frames = _snap_ltx_frames(max(25, round(max(1.0, min(8.0, float(extend_sec))) * 24) + 1))

    est_ram = int((entry or {}).get("est_ram_gb") or 16)
    required_gb = float(est_ram + (8 if not draft_preview else 6))

    def _run(job_id: str) -> None:
        render_started = time.monotonic()
        offload_res: dict[str, Any] = {"offloaded": False}
        ext_raw_path: Path | None = None
        try:
            tmp_dir.mkdir(parents=True, exist_ok=True)
            ffmpeg_bin = _find_ffmpeg_bin()
            JOB_MANAGER._emit(job_id, "progress", {"progress": 4, "phase": "Extracting final frame from video…", "rate": "--"})

            # Extract crisp final frame for seamless continuation
            r_last = subprocess.run(
                [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-sseof", "-0.15", "-i", str(src), "-update", "1", "-q:v", "2", str(last_frame_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if r_last.returncode != 0 or not last_frame_path.is_file():
                subprocess.run(
                    [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-frames:v", "1", str(last_frame_path)],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=True,
                )

            cmd, ext_meta = build_video_job_args(
                prompt=(prompt or "Continue the scene smoothly with natural motion").strip(),
                model=model,
                sync_audio=sync_audio,
                draft_preview=draft_preview,
                frames=ext_frames,
                seed=resolved_seed,
                image_path=str(last_frame_path),
                strength=0.9,
            )
            ext_raw_path = Path(ext_meta["output_path"])
            target_w = int(ext_meta["width"])
            target_h = int(ext_meta["height"])
            target_fps = int(ext_meta["fps"] or 24)
            actual_audio = bool(ext_meta.get("sync_audio"))

            if load_config().get("auto_offload_omlx", True):
                offload_res = offload_omlx_if_needed(required_gb=required_gb, force=(not draft_preview))
                JOB_MANAGER._emit(job_id, "log", {"line": f"[AUTO-RAM] {offload_res['reason']} (free: {offload_res.get('available_gb', '--')} GB)"})

            JOB_MANAGER._run_subprocess(
                job_id,
                cmd,
                allow_network=False,
                emit_done=False,
                progress_range=(10, 88),
            )
            if not ext_raw_path.is_file():
                raise RuntimeError(f"Expected continuation clip not created: {ext_raw_path}")

            JOB_MANAGER._emit(job_id, "progress", {"progress": 90, "phase": "Stitching original + extended clip…", "rate": "--"})

            # Check whether source and continuation have audio streams
            def _has_audio(p: Path) -> bool:
                pr = subprocess.run([ffmpeg_bin, "-hide_banner", "-i", str(p)], capture_output=True, text=True, timeout=15)
                return "Audio:" in (pr.stderr or "")

            src_audio = _has_audio(src)
            ext_audio = _has_audio(ext_raw_path)
            want_audio = src_audio or ext_audio

            def _normalize_clip(in_p: Path, out_p: Path, has_a: bool) -> None:
                vf = f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2,fps={target_fps},setsar=1"
                if want_audio and has_a:
                    _encode_mp4_with_videotoolbox_fallback(
                        ffmpeg_bin,
                        ["-i", str(in_p)],
                        out_p,
                        vf=vf,
                        audio_args=["-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k"],
                        timeout=120,
                    )
                elif want_audio and not has_a:
                    _encode_mp4_with_videotoolbox_fallback(
                        ffmpeg_bin,
                        ["-i", str(in_p), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"],
                        out_p,
                        vf=vf,
                        audio_args=["-c:a", "aac", "-ar", "48000", "-ac", "2", "-shortest"],
                        extra_args=["-map", "0:v:0", "-map", "1:a:0"],
                        timeout=120,
                    )
                else:
                    _encode_mp4_with_videotoolbox_fallback(
                        ffmpeg_bin,
                        ["-i", str(in_p)],
                        out_p,
                        vf=vf,
                        audio_args=["-an"],
                        timeout=120,
                    )

            _normalize_clip(src, norm_src_path, src_audio)
            _normalize_clip(ext_raw_path, norm_ext_path, ext_audio)

            def _esc(p: Path) -> str:
                return str(p.resolve()).replace("'", "'\\''")

            list_file.write_text(f"file '{_esc(norm_src_path)}'\nfile '{_esc(norm_ext_path)}'\n", encoding="utf-8")
            rc_cat = subprocess.run(
                [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", "-movflags", "+faststart", str(final_path)],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if rc_cat.returncode != 0 or not final_path.is_file():
                _encode_mp4_with_videotoolbox_fallback(
                    ffmpeg_bin,
                    ["-f", "concat", "-safe", "0", "-i", str(list_file)],
                    final_path,
                    audio_args=["-c:a", "aac"] if want_audio else ["-an"],
                    extra_args=["-movflags", "+faststart"],
                    timeout=180,
                )

            elapsed_sec = round(max(0.0, time.monotonic() - render_started), 2)
            meta = {
                "id": item_id,
                "media_type": "video",
                "mode": "video_extend",
                "engine": ext_meta.get("engine", engine),
                "prompt": (prompt or "Extended video").strip(),
                "model": model,
                "sync_audio": want_audio or actual_audio,
                "draft_preview": bool(draft_preview),
                "width": target_w,
                "height": target_h,
                "frames": ext_frames,
                "fps": target_fps,
                "seed": resolved_seed,
                "source_video": str(src),
                "output_path": str(final_path),
                "output_url": f"/outputs/{final_path.name}",
                "render_time_sec": elapsed_sec,
                "render_time_min": round(elapsed_sec / 60.0, 2),
                "machine": get_machine_info(),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            save_history_item(meta)
            JOB_MANAGER._emit(job_id, "progress", {"progress": 100, "phase": "Complete · Video extended", "rate": "", "eta_sec": 0})
            JOB_MANAGER._emit(job_id, "done", {"result": meta})
        finally:
            if ext_raw_path is not None:
                ext_raw_path.unlink(missing_ok=True)
            shutil.rmtree(tmp_dir, ignore_errors=True)
            if offload_res.get("offloaded") or offload_res.get("needs_restore"):
                JOB_MANAGER._emit(job_id, "log", {"line": "[AUTO-RAM] Restoring local oMLX LLM in background…"})
                schedule_omlx_restore(offload_res.get("method"))

    label = f"Extend Video ({src.name})"
    return JOB_MANAGER.start_job("video", label, _run)


def _decode_flythrough_frame(data_url: str, index: int, *, remaining_total_bytes: int) -> bytes:
    if not isinstance(data_url, str):
        raise ValueError(f"Frame {index} must be a data URL string.")
    match = _FLYTHROUGH_DATA_URL_RE.match(data_url)
    if not match:
        raise ValueError(
            f"Frame {index} must start with data:image/(jpeg|jpg|png|webp);base64,"
        )
    b64 = data_url[match.end():]
    if not b64:
        raise ValueError(f"Frame {index} contains no image data.")
    max_frame_encoded = ((MAX_FLYTHROUGH_FRAME_BYTES + 2) // 3) * 4
    if len(b64) > max_frame_encoded:
        raise FlythroughPayloadTooLargeError(f"Frame {index} exceeds the 4 MB decoded frame limit.")
    max_total_encoded = ((max(0, remaining_total_bytes) + 2) // 3) * 4
    if len(b64) > max_total_encoded:
        raise FlythroughPayloadTooLargeError("Fly-through frames exceed the 128 MB total decoded limit.")
    try:
        raw = base64.b64decode(b64, validate=True)
    except Exception as exc:
        raise ValueError(f"Frame {index} contains invalid base64 data.") from exc
    if not raw:
        raise ValueError(f"Frame {index} decoded to empty bytes.")
    if len(raw) > MAX_FLYTHROUGH_FRAME_BYTES:
        raise FlythroughPayloadTooLargeError(f"Frame {index} exceeds the 4 MB decoded frame limit.")
    if len(raw) > remaining_total_bytes:
        raise FlythroughPayloadTooLargeError("Fly-through frames exceed the 128 MB total decoded limit.")
    return raw


def export_world_flythrough_mp4(
    frames_data_urls: list[str],
    *,
    fps: int = 24,
    prompt: str = "",
    source_world_id: str | None = None,
) -> dict[str, Any]:
    """Encode captured WebGL2 3D camera trajectory frames into an H.264 MP4 offline."""
    if len(frames_data_urls) < 6:
        raise ValueError("Need at least 6 frames to export a fly-through video.")
    if len(frames_data_urls) > 180:
        raise ValueError("Frame count exceeds 180-frame limit.")
    fps_used = max(12, min(60, int(fps)))

    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    item_id = uuid.uuid4().hex[:10]
    tmp_dir = OUTPUTS_DIR / f".tmp_3dfly_{item_id}"
    out_mp4 = OUTPUTS_DIR / f"vid_3d_{item_id}.mp4"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    width, height = 0, 0
    total_decoded = 0
    try:
        for i, data_url in enumerate(frames_data_urls):
            raw = _decode_flythrough_frame(
                data_url,
                i,
                remaining_total_bytes=MAX_FLYTHROUGH_TOTAL_BYTES - total_decoded,
            )
            total_decoded += len(raw)
            fp = tmp_dir / f"frame_{i:04d}.jpg"
            fp.write_bytes(raw)
            if i == 0:
                try:
                    from PIL import Image

                    with Image.open(fp) as im:
                        width, height = im.size
                except Exception:
                    pass

        ffmpeg_bin = _find_ffmpeg_bin()
        encoder = _encode_mp4_with_videotoolbox_fallback(
            ffmpeg_bin,
            ["-framerate", str(fps_used), "-i", str(tmp_dir / "frame_%04d.jpg")],
            out_mp4,
            vf="scale=trunc(iw/2)*2:trunc(ih/2)*2",
            extra_args=["-movflags", "+faststart"],
            timeout=120,
        )
        elapsed_sec = round(max(0.0, time.monotonic() - t0), 2)
        meta = {
            "id": item_id,
            "media_type": "video",
            "mode": "3d_flythrough",
            "engine": "ml-sharp",
            "prompt": (prompt or "3D Gaussian Splat Fly-Through").strip(),
            "model": "apple/Sharp",
            "sync_audio": False,
            "draft_preview": False,
            "width": width,
            "height": height,
            "frames": len(frames_data_urls),
            "fps": fps_used,
            "seed": 0,
            "parent_id": source_world_id,
            "output_path": str(out_mp4),
            "output_url": f"/outputs/{out_mp4.name}",
            "render_time_sec": elapsed_sec,
            "render_time_min": round(elapsed_sec / 60.0, 2),
            "machine": get_machine_info(),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        save_history_item(meta)
        return meta
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
