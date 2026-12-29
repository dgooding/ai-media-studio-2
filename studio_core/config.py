"""Configuration, paths, and Apple Silicon unified memory telemetry."""

from __future__ import annotations

import ctypes
import fcntl
import functools
import json
import os
import platform
import plistlib
import re
import shutil
import socket
import subprocess
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any

import psutil

STUDIO_HOME = Path(os.environ.get("AI_MEDIA_STUDIO_HOME", Path(__file__).resolve().parent.parent))
# Single source of truth for the app version. macos_app/build_app.sh and
# build_dmg.sh mirror this in their VERSION defaults — bump all three together.
APP_VERSION = "1.6.0"
MODELS_DIR = STUDIO_HOME / "models"
OUTPUTS_DIR = STUDIO_HOME / "outputs"
UPLOADS_DIR = OUTPUTS_DIR / "uploads"
THUMBS_DIR = OUTPUTS_DIR / ".thumbs"
TRASH_DIR = OUTPUTS_DIR / ".trash"
METAL_CACHE_DIR = STUDIO_HOME / ".cache" / "metal"
WEB_DIR = STUDIO_HOME / "web"

CONFIG_PATH = STUDIO_HOME / "config.json"
MODELS_JSON_PATH = STUDIO_HOME / "models.json"
CUSTOM_PRESETS_PATH = STUDIO_HOME / "custom_presets.json"
HISTORY_PATH = OUTPUTS_DIR / "history.json"

STUDIO_PYTHON = STUDIO_HOME / ".venv" / "bin" / "python"
HF_BIN = STUDIO_HOME / ".venv" / "bin" / "hf"
MLXGEN_BIN = STUDIO_HOME / ".venv-mlxgen" / "bin" / "mlxgen"
MFLUX_GENERATE_BIN = STUDIO_HOME / ".venv-mlxgen" / "bin" / "mflux-generate"
MLXGEN_PYTHON = STUDIO_HOME / ".venv-mlxgen" / "bin" / "python"
LTX_BIN = STUDIO_HOME / "engines" / "ltx-2-mlx" / ".venv" / "bin" / "ltx-2-mlx"
SHARP_PYTHON = STUDIO_HOME / "engines" / "ml-sharp" / ".venv" / "bin" / "python"
SHARP_SCRIPT = STUDIO_HOME / "studio_core" / "sharp_predict.py"
OMLX_BIN = Path(shutil.which("omlx") or (Path.home() / ".local" / "bin" / "omlx"))

HF_HUB_CACHE = Path.home() / ".cache" / "huggingface" / "hub"
HF_TOKEN_FILE = Path.home() / ".cache" / "huggingface" / "token"


@functools.lru_cache(maxsize=1)
def detect_system_memory_gb() -> int:
    """Detect total physical unified memory in GB via sysctl or psutil (cached; RAM is fixed)."""
    sysctl_bin = shutil.which("sysctl") or "/usr/sbin/sysctl"
    try:
        out = subprocess.check_output([sysctl_bin, "-n", "hw.memsize"], text=True, timeout=2).strip()
        return max(1, round(int(out) / (1024**3)))
    except Exception:
        return max(1, round(psutil.virtual_memory().total / (1024**3)))


def _sysctl_str(key: str) -> str:
    sysctl_bin = shutil.which("sysctl") or "/usr/sbin/sysctl"
    try:
        return subprocess.check_output([sysctl_bin, "-n", key], text=True, timeout=2).strip()
    except Exception:
        return ""


@functools.lru_cache(maxsize=1)
def get_machine_info() -> dict[str, Any]:
    """Return cached Apple Silicon host hardware & OS details."""
    chip = _sysctl_str("machdep.cpu.brand_string") or platform.processor() or "Apple Silicon"
    hw_model = _sysctl_str("hw.model")
    ram_gb = detect_system_memory_gb()
    cpu_cores = os.cpu_count() or 0
    try:
        perf_cores = int(_sysctl_str("hw.perflevel0.physicalcpu") or 0)
    except ValueError:
        perf_cores = 0
    try:
        eff_cores = int(_sysctl_str("hw.perflevel1.physicalcpu") or 0)
    except ValueError:
        eff_cores = 0
    chip_low = chip.lower()
    if "ultra" in chip_low:
        gpu_tier = "Ultra"
    elif "max" in chip_low:
        gpu_tier = "Max"
    elif "pro" in chip_low:
        gpu_tier = "Pro"
    else:
        gpu_tier = "Base"
    arch = platform.machine()
    macos_version = platform.mac_ver()[0] or ""

    parts = [chip, f"{ram_gb} GB Unified RAM"]
    if macos_version:
        os_str = f"macOS {macos_version}"
        if hw_model:
            os_str += f" ({hw_model})"
        parts.append(os_str)
    elif hw_model:
        parts.append(hw_model)

    return {
        "chip": chip,
        "gpu_tier": gpu_tier,
        "hw_model": hw_model,
        "ram_gb": ram_gb,
        "cpu_cores": cpu_cores,
        "perf_cores": perf_cores,
        "eff_cores": eff_cores,
        "arch": arch,
        "macos_version": macos_version,
        "summary": " · ".join(parts),
    }


_FORBIDDEN_DIR_PREFIXES = (
    "/System",
    "/usr",
    "/bin",
    "/sbin",
    "/etc",
    "/private/etc",
    "/Library/System",
)


def validate_user_dir(raw: str) -> str:
    """Validate an optional user-configured directory (empty string resets to default)."""
    val = (raw or "").strip()
    if not val:
        return ""
    p = Path(val).expanduser()
    if not p.is_absolute():
        raise ValueError("Directory path must be absolute (e.g. /Volumes/SSD/AI-Outputs).")
    resolved = str(p.resolve(strict=False))
    for prefix in _FORBIDDEN_DIR_PREFIXES:
        if resolved == prefix or resolved.startswith(prefix + "/"):
            raise ValueError(f"System directory '{prefix}' is not allowed.")
    return resolved


def _read_raw_config_paths() -> dict[str, str]:
    try:
        if CONFIG_PATH.exists():
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {
                    "outputs_dir": str(data.get("outputs_dir") or "").strip(),
                    "hf_home": str(data.get("hf_home") or "").strip(),
                }
    except Exception:
        pass
    return {"outputs_dir": "", "hf_home": ""}


_CFG_PATH_OVERRIDES = _read_raw_config_paths()
_ENV_OUTPUTS = os.environ.get("AI_MEDIA_STUDIO_OUTPUTS", "").strip() or _CFG_PATH_OVERRIDES["outputs_dir"]
if _ENV_OUTPUTS:
    try:
        _validated_out = validate_user_dir(_ENV_OUTPUTS)
        if _validated_out:
            OUTPUTS_DIR = Path(_validated_out)
            UPLOADS_DIR = OUTPUTS_DIR / "uploads"
            THUMBS_DIR = OUTPUTS_DIR / ".thumbs"
            HISTORY_PATH = OUTPUTS_DIR / "history.json"
    except ValueError:
        pass

_ENV_HF_HOME = os.environ.get("HF_HOME", "").strip() or _CFG_PATH_OVERRIDES["hf_home"]
if _ENV_HF_HOME:
    try:
        _validated_hf = validate_user_dir(_ENV_HF_HOME)
        if _validated_hf:
            HF_HUB_CACHE = Path(_validated_hf) / "hub"
            HF_TOKEN_FILE = Path(_validated_hf) / "token"
    except ValueError:
        pass


def get_effective_hf_home() -> Path | None:
    """Return configured external HF_HOME path if valid, else None."""
    raw = os.environ.get("HF_HOME", "").strip() or str(load_config().get("hf_home") or "").strip()
    if not raw:
        return None
    try:
        validated = validate_user_dir(raw)
        return Path(validated) if validated else None
    except ValueError:
        return None


def default_config() -> dict[str, Any]:
    """Return optimal defaults tuned for 64GB Apple Silicon alongside a small oMLX LLM."""
    total_gb = detect_system_memory_gb()
    # Small uncensored VLM (~6 GB resident) stays loaded next to image/video renders;
    # only much larger oMLX models (e.g. 35B/95B) get force-offloaded.
    low_ram_default = total_gb <= 64
    return {
        "total_ram_gb": total_gb,
        "offline_lock": True,
        "omlx_base_url": "http://127.0.0.1:8000/v1",
        "omlx_model": "Huihui-Qwen3.5-9B-abliterated-mlx-4bit",
        "small_llm_max_gb": 12.0,
        "auto_offload_omlx": True,
        "omlx_admin_token": "",
        "ltx_default_quant": "q8",
        "ltx_fallback_quant": "q4",
        "ltx_low_ram": low_ram_default,
        "mlx_low_ram": True,
        "mlx_cache_limit_gb": 4 if total_gb <= 64 else 8,
        "commercial_only": False,
        "outputs_dir": "",
        "hf_home": "",
        "host": "127.0.0.1",
        "port": 7860,
    }


def load_config() -> dict[str, Any]:
    """Load config.json, creating it with hardware-tuned defaults only on fresh install.

    Corrupt, unreadable, non-dict, or symlinked config files are never overwritten
    here (read-only fallback to defaults) so user settings and tokens survive.
    """
    defaults = default_config()
    if CONFIG_PATH.is_symlink():
        return defaults
    if not CONFIG_PATH.exists():
        try:
            save_config(defaults)
        except OSError:
            pass
        return defaults
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return defaults
    if not isinstance(data, dict):
        return defaults
    cleaned = {k: v for k, v in data.items() if v is not None}
    merged = {**defaults, **cleaned}
    merged["total_ram_gb"] = defaults["total_ram_gb"]
    return merged


def atomic_write_json(path: Path, data: Any, *, mode: int | None = None) -> None:
    """Atomically write JSON with flock + unique tmp file + fsync + optional chmod."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(f".{path.name}.lock")
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    payload = json.dumps(data, indent=2) + "\n"
    with lock_path.open("a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            with tmp_path.open("w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            if mode is not None:
                os.chmod(tmp_path, mode)
            os.replace(tmp_path, path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def _backup_corrupt_config() -> Path | None:
    """Copy corrupt config.json raw bytes to a unique 0600 sibling backup before overwrite."""
    if CONFIG_PATH.is_symlink() or not CONFIG_PATH.is_file():
        return None
    try:
        raw = CONFIG_PATH.read_bytes()
    except OSError:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass
    else:
        if isinstance(data, dict):
            return None
    ts = time.strftime("%Y%m%d-%H%M%S")
    for _ in range(16):
        backup = CONFIG_PATH.with_name(f"{CONFIG_PATH.name}.corrupt.{ts}.{uuid.uuid4().hex[:8]}.bak")
        try:
            fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        except OSError:
            return None
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(raw)
                fh.flush()
                os.fsync(fh.fileno())
        except OSError:
            backup.unlink(missing_ok=True)
            return None
        return backup
    return None


def save_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Persist config.json atomically with owner-only permissions (0600)."""
    _backup_corrupt_config()
    atomic_write_json(CONFIG_PATH, cfg, mode=0o600)
    return cfg


def load_custom_presets() -> list[dict[str, Any]]:
    """Load user-saved Easy Mode looks from custom_presets.json."""
    if not CUSTOM_PRESETS_PATH.exists():
        return []
    try:
        data = json.loads(CUSTOM_PRESETS_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        return [
            p for p in data
            if isinstance(p, dict) and p.get("id") and p.get("name") and p.get("style_prompt")
        ]
    except Exception:
        return []


def add_custom_preset(name: str, style_prompt: str) -> dict[str, Any]:
    """Validate and save a custom Easy Mode look."""
    clean_name = (name or "").strip()[:48]
    clean_style = (style_prompt or "").strip()[:400]
    if not clean_name:
        raise ValueError("Preset name is required.")
    if not clean_style:
        raise ValueError("Style prompt is required.")
    presets = load_custom_presets()
    item = {
        "id": f"look_{uuid.uuid4().hex[:8]}",
        "name": clean_name,
        "style_prompt": clean_style,
    }
    presets.append(item)
    presets = presets[-30:]
    atomic_write_json(CUSTOM_PRESETS_PATH, presets)
    return item


def delete_custom_preset(preset_id: str) -> bool:
    """Remove a custom Easy Mode look by id."""
    presets = load_custom_presets()
    remaining = [p for p in presets if p.get("id") != preset_id]
    if len(remaining) == len(presets):
        return False
    atomic_write_json(CUSTOM_PRESETS_PATH, remaining)
    return True


def save_hf_token(token: str) -> bool:
    """Persist a Hugging Face access token atomically with owner-only permissions (0600)."""
    clean = (token or "").strip()
    if not clean.startswith("hf_") or len(clean) < 10 or any(ch.isspace() for ch in clean):
        raise ValueError("Token must start with 'hf_' and be at least 10 characters with no spaces.")
    HF_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = HF_TOKEN_FILE.with_name(f".{HF_TOKEN_FILE.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            fh.write(clean + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, HF_TOKEN_FILE)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return check_hf_token()


def delete_hf_token() -> bool:
    """Remove the saved local Hugging Face token file if present."""
    if HF_TOKEN_FILE.exists():
        HF_TOKEN_FILE.unlink(missing_ok=True)
        return True
    return False


def get_memory_telemetry() -> dict[str, Any]:
    """Return live unified memory telemetry via psutil."""
    vm = psutil.virtual_memory()
    total_gb = round(vm.total / (1024**3), 1)
    available_gb = round(vm.available / (1024**3), 1)
    used_gb = round((vm.total - vm.available) / (1024**3), 1)
    return {
        "total_gb": total_gb,
        "used_gb": used_gb,
        "available_gb": available_gb,
        "percent": round(vm.percent, 1),
    }


def check_hf_token() -> bool:
    """Check offline whether a Hugging Face token exists for gated repos."""
    if os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN"):
        return True
    try:
        return HF_TOKEN_FILE.exists() and bool(HF_TOKEN_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        return False


def sanitize_filename(name: str, fallback: str = "file") -> str:
    """Normalize Unicode NFC and strip path separators and control characters."""
    norm = unicodedata.normalize("NFC", str(name or ""))
    base = Path(norm).name
    cleaned = re.sub(r"[\x00-\x1f\x7f<>:\"/\\|?*]+", "_", base).strip(" ._")
    return cleaned[:160] or fallback


def apfs_clone_file(src: Path, dst: Path) -> bool:
    """Instant zero-byte APFS copy-on-write clone via clonefile(2), falling back to copy2."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if platform.system() == "Darwin":
        try:
            libc = ctypes.CDLL("/usr/lib/libc.dylib", use_errno=True)
            clonefile = libc.clonefile
            clonefile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32]
            clonefile.restype = ctypes.c_int
            if dst.exists():
                dst.unlink()
            rc = clonefile(os.fsencode(str(src)), os.fsencode(str(dst)), 0)
            if rc == 0:
                return True
        except Exception:
            pass
    shutil.copy2(str(src), str(dst))
    return False


def write_spotlight_comment(path: Path, comment: str) -> bool:
    """Write macOS Finder/Spotlight comment xattr so generated prompts are searchable via Cmd+Space."""
    if platform.system() != "Darwin" or not path.is_file():
        return False
    clean = str(comment or "").strip()[:1000]
    if not clean:
        return False
    try:
        blob = plistlib.dumps(clean, fmt=plistlib.FMT_BINARY)
        xattr_bin = shutil.which("xattr") or "/usr/bin/xattr"
        res = subprocess.run(
            [xattr_bin, "-wx", "com.apple.metadata:kMDItemFinderComment", blob.hex(), str(path)],
            capture_output=True,
            timeout=3,
        )
        return res.returncode == 0
    except Exception:
        return False


def find_ffmpeg_bin() -> str:
    """Resolve ffmpeg binary across studio venv, PATH, Homebrew, or imageio_ffmpeg."""
    venv_ffmpeg = STUDIO_HOME / ".venv" / "bin" / "ffmpeg"
    if venv_ffmpeg.is_file() and venv_ffmpeg.stat().st_mode & 0o111:
        return str(venv_ffmpeg)
    found = shutil.which("ffmpeg")
    if found:
        return found
    hb_ffmpeg = Path("/opt/homebrew/bin/ffmpeg")
    if hb_ffmpeg.is_file():
        return str(hb_ffmpeg)
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def find_available_port(host: str = "127.0.0.1", preferred: int = 7860, max_tries: int = 20) -> int:
    """Return preferred port if bindable (no SO_REUSEADDR), else next free port."""
    start = max(1024, min(65534, int(preferred)))
    end = min(65535, start + max(1, int(max_tries)))
    for port in range(start, end):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def get_active_port(cfg: dict[str, Any] | None = None) -> int:
    """Return the active loopback port from env override or config."""
    raw = os.environ.get("AI_MEDIA_STUDIO_PORT", "").strip()
    if raw:
        try:
            port = int(raw)
            if 1 <= port <= 65535:
                return port
        except ValueError:
            pass
    try:
        return int((cfg or load_config()).get("port", 7860))
    except (TypeError, ValueError):
        return 7860


def get_disk_space_info(path: Path | None = None) -> dict[str, Any]:
    """Return disk capacity and free space for the volume holding path (or HF cache)."""
    target = (path or HF_HUB_CACHE).expanduser()
    while not target.exists() and target != target.parent:
        target = target.parent
    if not target.exists():
        target = STUDIO_HOME if STUDIO_HOME.exists() else Path("/")
    usage = shutil.disk_usage(target)
    total = int(usage.total)
    free = int(usage.free)
    used_pct = round(((total - free) / total) * 100.0, 1) if total else 0.0
    return {
        "path": str(target),
        "free_bytes": free,
        "total_bytes": total,
        "free_gb": round(free / (1024**3), 2),
        "total_gb": round(total / (1024**3), 2),
        "used_percent": used_pct,
    }


def _is_exec_file(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def get_runtimes_status() -> dict[str, Any]:
    """Check local executability of the core and optional MLX engine runtimes."""
    from .room360 import check_room360_runtime

    core_ok = _is_exec_file(STUDIO_PYTHON)
    mlxgen_ok = _is_exec_file(MLXGEN_BIN)
    ltx_ok = _is_exec_file(LTX_BIN)
    sharp_ok = _is_exec_file(SHARP_PYTHON)
    room360_info = check_room360_runtime(STUDIO_HOME)
    return {
        "core": {"installed": core_ok, "label": "Studio Core", "est_disk_gb": 0.6},
        "mlxgen": {"installed": mlxgen_ok, "label": "Image & Upscale (mlx-gen)", "est_disk_gb": 1.2},
        "ltx": {"installed": ltx_ok, "label": "Video + Audio (ltx-2-mlx)", "est_disk_gb": 1.5},
        "sharp": {"installed": sharp_ok, "label": "3D Photos (ml-sharp)", "est_disk_gb": 1.8},
        "room360": {
            "installed": bool(room360_info.get("installed")),
            "label": "360° Rooms (Brush Metal + SfM)",
            "est_disk_gb": 1.2,
            "detail": room360_info.get("detail", ""),
        },
        "all_ready": bool(core_ok and mlxgen_ok and ltx_ok and sharp_ok),
    }
