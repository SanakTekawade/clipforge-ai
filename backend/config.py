from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from dotenv import dotenv_values, load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
DATA_DIR = Path(os.getenv("DATA_DIR", "").strip() or (BASE_DIR / "data"))
PROJECTS_DIR = DATA_DIR / "projects"
UPLOADS_DIR = DATA_DIR / "uploads"
CACHE_DIR = DATA_DIR / "cache"
DB_PATH = DATA_DIR / "clipforge.db"
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
RECOMMENDED_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-helium",
    "gemini-3.1-flash-lite",
    "gemini-4-neon",
    "gemini-4-hydrogen",
]
LEGACY_MODEL_PREFIXES = ("gemini-2.5", "gemini-2.0", "gemini-1.5", "gemini-1.0")

for d in (DATA_DIR, PROJECTS_DIR, UPLOADS_DIR, CACHE_DIR):
    d.mkdir(parents=True, exist_ok=True)

load_dotenv(ENV_PATH, override=False)

_hw_cache: dict[str, Any] | None = None
_ffmpeg_path_cache: str | None = None
_ffprobe_path_cache: str | None = None


def reload_env() -> None:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)


def get_gemini_api_key() -> str:
    reload_env()
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if key in ("", "paste_your_key_here", "YOUR_GEMINI_API_KEY"):
        return ""
    return key


def get_gemini_model() -> str:
    reload_env()
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
    return model or DEFAULT_GEMINI_MODEL


def get_masked_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}...{key[-4:]}"


def update_env_values(updates: dict[str, str]) -> None:
    existing_lines: list[str] = []
    if ENV_PATH.exists():
        existing_lines = ENV_PATH.read_text(encoding="utf-8").splitlines()

    keys_written: set[str] = set()
    new_lines: list[str] = []
    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k in updates:
                new_lines.append(f"{k}={updates[k]}")
                keys_written.add(k)
                os.environ[k] = updates[k]
                continue
        new_lines.append(line)

    for k, v in updates.items():
        if k not in keys_written:
            new_lines.append(f"{k}={v}")
            os.environ[k] = v

    try:
        ENV_PATH.write_text("\n".join(new_lines).strip() + "\n", encoding="utf-8")
    except OSError:
        # Container / serverless runtime may have read-only app dir; os.environ is updated in-memory
        pass


def _search_winget_binary(name: str) -> str | None:
    local_app_data = os.getenv("LOCALAPPDATA", "")
    if not local_app_data:
        return None
    winget_dir = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
    if not winget_dir.exists():
        return None
    for p in winget_dir.rglob(f"{name}.exe"):
        if p.is_file():
            return str(p)
    return None


def find_ffmpeg() -> str | None:
    global _ffmpeg_path_cache
    if _ffmpeg_path_cache and Path(_ffmpeg_path_cache).exists():
        return _ffmpeg_path_cache

    found = shutil.which("ffmpeg")
    if found:
        _ffmpeg_path_cache = found
        return found

    winget_found = _search_winget_binary("ffmpeg")
    if winget_found:
        _ffmpeg_path_cache = winget_found
        return winget_found

    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            _ffmpeg_path_cache = exe
            return exe
    except Exception:
        pass

    return None


def find_ffprobe() -> str | None:
    global _ffprobe_path_cache
    if _ffprobe_path_cache and Path(_ffprobe_path_cache).exists():
        return _ffprobe_path_cache

    found = shutil.which("ffprobe")
    if found:
        _ffprobe_path_cache = found
        return found

    ffmpeg = find_ffmpeg()
    if ffmpeg:
        sibling = Path(ffmpeg).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if sibling.exists():
            _ffprobe_path_cache = str(sibling)
            return str(sibling)

    winget_found = _search_winget_binary("ffprobe")
    if winget_found:
        _ffprobe_path_cache = winget_found
        return winget_found

    return None


def find_js_runtime() -> dict[str, Any] | None:
    for runtime in ("deno", "node"):
        path = shutil.which(runtime)
        if path:
            return {runtime: {"path": path}}
    return None


def _probe_nvenc(ffmpeg: str) -> bool:
    try:
        enc = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=10,
            errors="ignore",
        )
        if "h264_nvenc" not in enc.stdout:
            return False
        test = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=256x256:d=0.1:r=10",
                "-c:v",
                "h264_nvenc",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            errors="ignore",
        )
        return test.returncode == 0
    except Exception:
        return False


def _probe_libass(ffmpeg: str) -> bool:
    try:
        filt = subprocess.run(
            [ffmpeg, "-hide_banner", "-filters"],
            capture_output=True,
            text=True,
            timeout=10,
            errors="ignore",
        )
        return " ass " in filt.stdout or " subtitles " in filt.stdout
    except Exception:
        return False


def _probe_nvidia_gpu() -> dict[str, Any]:
    try:
        r = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,driver_version",
                "--format=csv,noheader",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            errors="ignore",
        )
        if r.returncode == 0 and r.stdout.strip():
            parts = [p.strip() for p in r.stdout.strip().splitlines()[0].split(",")]
            return {
                "available": True,
                "name": parts[0] if len(parts) > 0 else "NVIDIA GPU",
                "vram": parts[1] if len(parts) > 1 else "",
                "driver": parts[2] if len(parts) > 2 else "",
            }
    except Exception:
        pass
    return {"available": False, "name": None, "vram": None, "driver": None}


def _probe_cuda_ctranslate2() -> bool:
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() <= 0:
            return False
        if os.name == "nt":
            import ctypes

            # ctranslate2 CUDA requires cublas64_12.dll at runtime
            try:
                ctypes.WinDLL("cublas64_12.dll")
            except OSError:
                return False
            return True
        return True
    except Exception:
        return False


def detect_hardware(force: bool = False) -> dict[str, Any]:
    global _hw_cache
    if _hw_cache is not None and not force:
        return _hw_cache

    ffmpeg = find_ffmpeg()
    ffprobe = find_ffprobe()
    gpu = _probe_nvidia_gpu()
    nvenc = _probe_nvenc(ffmpeg) if ffmpeg else False
    libass = _probe_libass(ffmpeg) if ffmpeg else False
    whisper_cuda = _probe_cuda_ctranslate2()

    ffmpeg_version = ""
    if ffmpeg:
        try:
            r = subprocess.run(
                [ffmpeg, "-version"],
                capture_output=True,
                text=True,
                timeout=5,
                errors="ignore",
            )
            if r.stdout:
                ffmpeg_version = r.stdout.splitlines()[0].strip()
        except Exception:
            pass

    mediapipe_ok = False
    try:
        import mediapipe  # noqa: F401

        mediapipe_ok = True
    except Exception:
        pass

    faster_whisper_ok = False
    try:
        import faster_whisper  # noqa: F401

        faster_whisper_ok = True
    except Exception:
        pass

    yt_dlp_ok = False
    yt_dlp_version = ""
    try:
        import yt_dlp

        yt_dlp_ok = True
        yt_dlp_version = getattr(yt_dlp.version, "__version__", "")
    except Exception:
        pass

    _hw_cache = {
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "ffmpeg_available": bool(ffmpeg),
        "ffmpeg_path": ffmpeg,
        "ffmpeg_version": ffmpeg_version,
        "ffprobe_available": bool(ffprobe),
        "ffprobe_path": ffprobe,
        "libass_available": libass,
        "gpu": gpu,
        "nvenc_available": nvenc,
        "whisper_available": faster_whisper_ok,
        "whisper_cuda_available": whisper_cuda,
        "whisper_device": "cuda" if whisper_cuda else "cpu",
        "mediapipe_available": mediapipe_ok,
        "yt_dlp_available": yt_dlp_ok,
        "yt_dlp_version": yt_dlp_version,
        "js_runtime": list((find_js_runtime() or {}).keys()),
    }
    return _hw_cache
