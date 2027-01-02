from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
import urllib.request
from pathlib import Path
from typing import Any, Callable

from .config import detect_hardware, find_ffmpeg, find_ffprobe, find_js_runtime
from .face_tracker import build_ffmpeg_crop_x_expr, track_speaker_positions
from .subtitles import escape_ffmpeg_filter_path, generate_ass_subtitles, remap_words_to_segments

logger = logging.getLogger(__name__)

YOUTUBE_REGEX = re.compile(
    r"^https?://(?:www\.|m\.|music\.)?(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})(?:[&?/#].*)?$"
)

ASPECT_DIMENSIONS: dict[str, dict[str, tuple[int, int]]] = {
    "9:16": {"720p": (720, 1280), "1080p": (1080, 1920), "4k": (2160, 3840)},
    "16:9": {"720p": (1280, 720), "1080p": (1920, 1080), "4k": (3840, 2160)},
    "1:1": {"720p": (720, 720), "1080p": (1080, 1080), "4k": (2160, 2160)},
}


def extract_youtube_id(url: str) -> str | None:
    m = YOUTUBE_REGEX.match((url or "").strip())
    return m.group(1) if m else None


def is_valid_youtube_url(url: str) -> bool:
    return extract_youtube_id(url) is not None


def sha256_file(path: Path, max_bytes: int = 32 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    size = path.stat().st_size
    h.update(str(size).encode())
    with path.open("rb") as f:
        h.update(f.read(min(size, max_bytes)))
        if size > max_bytes:
            f.seek(max(0, size - 4 * 1024 * 1024))
            h.update(f.read(4 * 1024 * 1024))
    return h.hexdigest()


def classify_ytdlp_error(exc: Exception) -> tuple[str, str]:
    msg = str(exc)
    low = msg.lower()
    if any(k in low for k in ("private video", "this video is unavailable", "removed", "deleted")):
        return ("video_unavailable", "This YouTube video is private, deleted, or unavailable.")
    if any(k in low for k in ("sign in to confirm", "age-restricted", "cookies", "login required", "bot")):
        is_cloud = bool(str(Path("/tmp/clipforge_data")) == str(Path(__file__).resolve().parent.parent / "data") or __import__("os").getenv("VERCEL") or __import__("os").getenv("DATA_DIR", "").startswith("/tmp"))
        if is_cloud:
            return (
                "cloud_youtube_blocked",
                "YouTube blocked direct streaming from this cloud server's IP. To clip YouTube URLs directly with zero issues, run ClipForge AI locally (double-click start.bat on your PC), or upload the video file directly.",
            )
        return (
            "auth_required",
            "YouTube requires authentication or age verification for this video. Try uploading the video file directly instead.",
        )
    if any(k in low for k in ("not a valid url", "unsupported url")):
        return ("invalid_url", "Invalid or unsupported YouTube URL.")
    if any(k in low for k in ("geo", "country", "not available in your country")):
        return ("geo_blocked", "This video is region-restricted and cannot be imported from this location.")
    if any(k in low for k in ("live event", "premieres")):
        return ("live_video", "This video is a live stream or premiere that has not finished yet.")
    if any(k in low for k in ("429", "too many requests", "rate")):
        return ("rate_limited", "YouTube rate-limited the download request. Wait a bit or upload the file directly.")
    return ("download_failed", f"Video download failed: {msg[:280]}")


def _fetch_youtube_oembed(url: str, vid: str) -> dict[str, Any] | None:
    """Use YouTube's official public oEmbed API for title/channel/thumbnail preview."""
    try:
        oembed_url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={vid}&format=json"
        req = urllib.request.Request(oembed_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        return {
            "valid": True,
            "video_id": vid,
            "title": data.get("title") or f"YouTube Video ({vid})",
            "duration": 0.0,
            "uploader": data.get("author_name") or "",
            "thumbnail": data.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "max_height": 1080,
            "supports_4k": False,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "note": "Preview loaded via YouTube oEmbed (full metadata & direct cloud downloads may be restricted on datacenter IPs).",
        }
    except Exception:
        return None


def fetch_youtube_metadata(url: str) -> dict[str, Any]:
    vid = extract_youtube_id(url)
    if not vid:
        raise ValueError("Please enter a valid YouTube video URL (youtube.com/watch?v=..., youtu.be/..., or /shorts/...).")

    import yt_dlp

    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 15,
    }
    js_rt = find_js_runtime()
    if js_rt:
        opts["js_runtimes"] = js_rt

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            max_h = 0
            for fmt in info.get("formats") or []:
                h = fmt.get("height")
                if isinstance(h, int) and h > max_h:
                    max_h = h
            return {
                "valid": True,
                "video_id": vid,
                "title": info.get("title") or f"YouTube Video ({vid})",
                "duration": float(info.get("duration") or 0),
                "uploader": info.get("uploader") or info.get("channel") or "",
                "thumbnail": info.get("thumbnail") or "",
                "max_height": max_h,
                "supports_4k": max_h >= 2160,
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
    except Exception as exc:
        oembed = _fetch_youtube_oembed(url, vid)
        if oembed:
            return oembed
        code, msg = classify_ytdlp_error(exc)
        raise RuntimeError(f"{code}: {msg}") from exc


def fetch_youtube_captions(info: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Fetch YouTube manual or auto-generated json3 captions directly from metadata URLs
    (zero video or audio download). Returns (segments, all_words).
    """
    subs = info.get("subtitles") or {}
    caps = info.get("automatic_captions") or {}

    track_list: list[dict[str, Any]] = []
    # Prefer manual English, then auto English, then original language, then first available
    for source in (subs, caps):
        for lang in ("en", "en-US", "en-GB", "en-orig"):
            if source.get(lang):
                track_list = source[lang]
                break
        if track_list:
            break
    if not track_list:
        orig_lang = str(info.get("language") or "").strip()
        if orig_lang:
            for source in (subs, caps):
                if source.get(orig_lang):
                    track_list = source[orig_lang]
                    break
    if not track_list:
        for source in (subs, caps):
            if source:
                first_key = next(iter(source))
                track_list = source[first_key]
                break

    if not track_list:
        return [], []

    json3_entry = next((t for t in track_list if t.get("ext") == "json3" and t.get("url")), None)
    if not json3_entry:
        return [], []

    try:
        req = urllib.request.Request(
            str(json3_entry["url"]),
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
    except Exception as exc:
        logger.warning("Could not fetch YouTube json3 captions: %s", exc)
        return [], []

    segments: list[dict[str, Any]] = []
    all_words: list[dict[str, Any]] = []
    for ev in payload.get("events") or []:
        t_start_ms = float(ev.get("tStartMs", 0))
        d_ms = float(ev.get("dDurationMs", 0))
        segs = ev.get("segs") or []
        if not segs:
            continue
        seg_start = t_start_ms / 1000.0
        seg_end = (t_start_ms + max(200.0, d_ms)) / 1000.0

        # Build words with real tOffsetMs when available
        cue_words: list[dict[str, Any]] = []
        raw_text_parts: list[str] = []
        for s_item in segs:
            utf8 = str(s_item.get("utf8", "")).replace("\n", " ")
            if not utf8.strip():
                continue
            raw_text_parts.append(utf8)
            tok_off = float(s_item.get("tOffsetMs", 0)) / 1000.0
            tokens = [tok for tok in utf8.split() if tok]
            for j, tok in enumerate(tokens):
                ws = seg_start + tok_off + (j * 0.04)
                cue_words.append({"word": tok, "start": round(ws, 3), "end": round(ws + 0.25, 3)})

        full_text = "".join(raw_text_parts).strip()
        full_text = re.sub(r"\s+", " ", full_text)
        if not full_text or full_text in ("[Music]", "[Applause]", "[Laughter]"):
            continue

        # Smooth word end timestamps so words don't overlap or exceed cue end
        for i, wd in enumerate(cue_words):
            if i + 1 < len(cue_words):
                wd["end"] = round(max(wd["start"] + 0.06, min(seg_end, cue_words[i + 1]["start"])), 3)
            else:
                wd["end"] = round(max(wd["start"] + 0.12, seg_end), 3)

        segments.append(
            {
                "start": round(seg_start, 3),
                "end": round(seg_end, 3),
                "text": full_text,
                "words": cue_words,
            }
        )
        all_words.extend(cue_words)

    return segments, all_words


def fetch_youtube_info_and_captions(url: str) -> dict[str, Any]:
    """Inspect a YouTube URL directly (metadata + captions, NO video/audio download)."""
    vid = extract_youtube_id(url)
    if not vid:
        raise ValueError("Please enter a valid YouTube video URL.")

    import yt_dlp

    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 20,
    }
    js_rt = find_js_runtime()
    if js_rt:
        opts["js_runtimes"] = js_rt

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        code, msg = classify_ytdlp_error(exc)
        raise RuntimeError(f"{code}: {msg}") from exc

    max_h = 0
    for fmt in info.get("formats") or []:
        h = fmt.get("height")
        if isinstance(h, int) and h > max_h:
            max_h = h

    segments, words = fetch_youtube_captions(info)
    return {
        "video_id": vid,
        "title": info.get("title") or f"YouTube Video ({vid})",
        "duration": float(info.get("duration") or 0),
        "width": int(info.get("width") or 1920),
        "height": int(info.get("height") or 1080),
        "fps": float(info.get("fps") or 30.0),
        "uploader": info.get("uploader") or info.get("channel") or "",
        "thumbnail": info.get("thumbnail") or "",
        "max_height": max_h,
        "supports_4k": max_h >= 2160,
        "url": f"https://www.youtube.com/watch?v={vid}",
        "segments": segments,
        "words": words,
    }


def download_youtube_segment(
    url: str,
    start_sec: float,
    end_sec: float,
    out_dir: Path,
    file_stem: str = "seg",
    max_height: int = 1080,
    cancel_check: Callable[[], bool] | None = None,
) -> Path:
    """
    Temporarily buffer ONLY the exact [start_sec, end_sec] clip segment from a YouTube URL
    without downloading the full-length video. Caller MUST delete the returned file after rendering.
    """
    import yt_dlp
    from yt_dlp.utils import download_range_func

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob(f"{file_stem}.*"):
        old.unlink(missing_ok=True)

    # Small safety pad so frame-accurate cuts & audio never clip edges
    s = max(0.0, float(start_sec))
    e = max(s + 1.0, float(end_sec))

    def hook(d: dict[str, Any]) -> None:
        if cancel_check and cancel_check():
            raise RuntimeError("CANCELLED")

    fmt_str = (
        f"bv*[vcodec^=avc1][height<={max_height}]+ba[ext=m4a]/"
        f"bv*[height<={max_height}][ext=mp4]+ba[ext=m4a]/"
        f"bv*[height<={max_height}]+ba/"
        f"b[height<={max_height}]/best"
    )
    base_opts: dict[str, Any] = {
        "format": fmt_str,
        "merge_output_format": "mp4",
        "outtmpl": str(out_dir / f"{file_stem}.%(ext)s"),
        "ffmpeg_location": ffmpeg,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "download_ranges": download_range_func(None, [(s, e)]),
        "force_keyframes_at_cuts": False,
        "progress_hooks": [hook],
        "retries": 4,
        "fragment_retries": 4,
        "socket_timeout": 30,
    }
    js_rt = find_js_runtime()
    if js_rt:
        base_opts["js_runtimes"] = js_rt

    safe_h = min(max_height, 1080)
    fallback_fmt = (
        f"bv*[vcodec^=avc1][height<={safe_h}]+ba[ext=m4a]/"
        f"bv*[height<={safe_h}][ext=mp4]+ba[ext=m4a]/"
        f"b[height<={safe_h}]/best"
    )
    attempts = [
        base_opts,
        {
            **base_opts,
            "force_keyframes_at_cuts": False,
            "extractor_args": {"youtube": {"player_client": ["android_vr", "web_safari"]}},
        },
        {
            **base_opts,
            "format": fallback_fmt,
            "force_keyframes_at_cuts": False,
            "extractor_args": {"youtube": {"player_client": ["tv", "android_vr"]}},
        },
        {
            **base_opts,
            "format": f"b[height<={min(max_height, 720)}]/b/best",
            "force_keyframes_at_cuts": False,
            "extractor_args": {"youtube": {"player_client": ["android_vr", "ios", "web"]}},
        },
    ]

    last_exc: Exception | None = None
    for idx, opts in enumerate(attempts):
        # Clear any partial/corrupt files from prior failed attempts
        for old in out_dir.glob(f"{file_stem}.*"):
            old.unlink(missing_ok=True)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
            files = [
                p
                for p in out_dir.glob(f"{file_stem}.*")
                if p.is_file() and p.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov", ".m4v") and p.stat().st_size > 1024
            ]
            if files:
                return files[0]
        except RuntimeError as exc:
            if str(exc) == "CANCELLED":
                raise
            last_exc = exc
            if idx < len(attempts) - 1:
                logger.warning("Section stream attempt %d failed (%s); retrying fallback client...", idx + 1, exc)
                continue
        except Exception as exc:
            last_exc = exc
            if idx < len(attempts) - 1:
                logger.warning("Section stream attempt %d failed (%s); retrying fallback client...", idx + 1, exc)
                continue

    if last_exc:
        code, msg = classify_ytdlp_error(last_exc)
        raise RuntimeError(
            f"{code}: {msg} Direct segment streaming is not supported for this video — try uploading the video file directly instead."
        ) from last_exc
    raise RuntimeError(
        "download_failed: Could not stream the requested clip segment from YouTube. Try uploading the video file directly instead."
    )


def download_youtube_audio_only(
    url: str,
    out_dir: Path,
    file_stem: str = "temp_audio",
    cancel_check: Callable[[], bool] | None = None,
) -> Path:
    """Download only the lightweight audio track (no video) into a temp directory when YouTube captions are absent."""
    import yt_dlp

    ffmpeg = find_ffmpeg()
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob(f"{file_stem}.*"):
        old.unlink(missing_ok=True)

    def hook(d: dict[str, Any]) -> None:
        if cancel_check and cancel_check():
            raise RuntimeError("CANCELLED")

    base_opts: dict[str, Any] = {
        "format": "ba[ext=m4a]/ba/bestaudio",
        "outtmpl": str(out_dir / f"{file_stem}.%(ext)s"),
        "ffmpeg_location": ffmpeg,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
        "retries": 3,
    }
    js_rt = find_js_runtime()
    if js_rt:
        base_opts["js_runtimes"] = js_rt

    attempts = [
        base_opts,
        {**base_opts, "extractor_args": {"youtube": {"player_client": ["android_vr", "web_safari"]}}},
    ]
    last_exc: Exception | None = None
    for idx, opts in enumerate(attempts):
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
            files = [p for p in out_dir.glob(f"{file_stem}.*") if p.is_file() and p.stat().st_size > 1024]
            if files:
                return files[0]
        except RuntimeError as exc:
            if str(exc) == "CANCELLED":
                raise
            last_exc = exc
        except Exception as exc:
            last_exc = exc
        if idx < len(attempts) - 1:
            continue

    code, msg = classify_ytdlp_error(last_exc or RuntimeError("Audio stream unavailable"))
    raise RuntimeError(f"{code}: {msg}")


def download_youtube_video(
    url: str,
    out_dir: Path,
    max_height: int = 1080,
    progress_cb: Callable[[float, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    import yt_dlp

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed. Run setup.bat or install FFmpeg first.")

    out_dir.mkdir(parents=True, exist_ok=True)
    # Remove any partial previous source files
    for old in out_dir.glob("source.*"):
        if old.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            old.unlink(missing_ok=True)

    def hook(d: dict[str, Any]) -> None:
        if cancel_check and cancel_check():
            raise RuntimeError("CANCELLED")
        status = d.get("status")
        if status == "downloading" and progress_cb:
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            pct = (downloaded / total) if total > 0 else 0.0
            speed = d.get("speed")
            spd_str = f" ({speed / 1024 / 1024:.1f} MB/s)" if speed else ""
            progress_cb(min(1.0, pct), f"Downloading video {int(pct * 100)}%{spd_str}")
        elif status == "finished" and progress_cb:
            progress_cb(1.0, "Merging video and audio tracks...")

    fmt_str = (
        f"bv*[vcodec^=avc1][height<={max_height}]+ba[ext=m4a]/"
        f"bv*[height<={max_height}][ext=mp4]+ba[ext=m4a]/"
        f"bv*[height<={max_height}]+ba/"
        f"b[height<={max_height}]/best"
    )
    base_opts: dict[str, Any] = {
        "format": fmt_str,
        "merge_output_format": "mp4",
        "outtmpl": str(out_dir / "source.%(ext)s"),
        "ffmpeg_location": ffmpeg,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
        "retries": 4,
        "fragment_retries": 4,
    }
    js_rt = find_js_runtime()
    if js_rt:
        base_opts["js_runtimes"] = js_rt

    attempts: list[dict[str, Any]] = [
        base_opts,
        {**base_opts, "extractor_args": {"youtube": {"player_client": ["android_vr", "web_safari"]}}},
        {**base_opts, "format": f"b[height<={max_height}]/best", "extractor_args": {"youtube": {"player_client": ["tv", "android_vr"]}}},
    ]

    info = None
    last_exc: Exception | None = None
    for idx, opts in enumerate(attempts):
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
            break
        except RuntimeError as exc:
            if str(exc) == "CANCELLED":
                raise
            last_exc = exc
            if "403" in str(exc) or "Forbidden" in str(exc) or "Requested format" in str(exc):
                if idx < len(attempts) - 1:
                    logger.warning("yt-dlp attempt %d failed (%s); trying fallback client...", idx + 1, exc)
                    continue
            code, msg = classify_ytdlp_error(exc)
            raise RuntimeError(f"{code}: {msg}") from exc
        except Exception as exc:
            last_exc = exc
            if "403" in str(exc) or "Forbidden" in str(exc) or "Requested format" in str(exc):
                if idx < len(attempts) - 1:
                    logger.warning("yt-dlp attempt %d failed (%s); trying fallback client...", idx + 1, exc)
                    continue
            code, msg = classify_ytdlp_error(exc)
            raise RuntimeError(f"{code}: {msg}") from exc

    if info is None and last_exc is not None:
        code, msg = classify_ytdlp_error(last_exc)
        raise RuntimeError(f"{code}: {msg}") from last_exc

    video_files = [
        p
        for p in out_dir.glob("source.*")
        if p.is_file() and p.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov", ".m4v")
    ]
    if not video_files:
        raise RuntimeError("download_failed: Download completed but no video file was found.")
    source_path = video_files[0]

    thumb_path = out_dir / "thumbnail.jpg"
    thumb_url = info.get("thumbnail") if isinstance(info, dict) else ""
    if thumb_url:
        try:
            urllib.request.urlretrieve(thumb_url, str(thumb_path))
        except Exception:
            pass
    if not thumb_path.exists():
        extract_thumbnail(source_path, thumb_path, at_sec=min(2.0, float(info.get("duration") or 2) / 2.0))

    return {
        "source_path": source_path,
        "thumbnail_path": thumb_path if thumb_path.exists() else None,
        "title": (info.get("title") if isinstance(info, dict) else None) or source_path.stem,
        "duration": float(info.get("duration") or 0) if isinstance(info, dict) else 0.0,
    }


def get_encoder_args(use_nvenc: bool, render_preset: str = "balanced") -> tuple[list[str], str]:
    """Return optimal FFmpeg H.264 encoder args tuned for RTX 4050 NVENC or i5-13450HX CPU."""
    preset = (render_preset or "balanced").lower()
    if use_nvenc:
        nv_map = {
            "fast": (["-c:v", "h264_nvenc", "-preset", "p2", "-rc", "vbr", "-cq", "24", "-b:v", "0", "-pix_fmt", "yuv420p"], "h264_nvenc"),
            "quality": (["-c:v", "h264_nvenc", "-preset", "p6", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-pix_fmt", "yuv420p"], "h264_nvenc"),
            "balanced": (["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "21", "-b:v", "0", "-pix_fmt", "yuv420p"], "h264_nvenc"),
        }
        return nv_map.get(preset, nv_map["balanced"])
    cpu_map = {
        "fast": (["-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-threads", "0", "-pix_fmt", "yuv420p"], "libx264"),
        "quality": (["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-threads", "0", "-pix_fmt", "yuv420p"], "libx264"),
        "balanced": (["-c:v", "libx264", "-preset", "superfast", "-crf", "22", "-threads", "0", "-pix_fmt", "yuv420p"], "libx264"),
    }
    return cpu_map.get(preset, cpu_map["balanced"])


def _run_ffmpeg_cancelable(
    cmd: list[str],
    cancel_check: Callable[[], bool] | None = None,
    total_duration: float = 0.0,
    progress_cb: Callable[[float, float], None] | None = None,
) -> str:
    """Run FFmpeg with non-blocking stderr reader thread, instant cancel, and optional real progress/ETA."""
    import collections
    import threading
    import time as _time

    extra_prog = ["-progress", "pipe:1", "-nostats"] if (progress_cb and total_duration > 0) else []
    full_cmd = [cmd[0], "-hide_banner", "-loglevel", "warning", *extra_prog, *cmd[1:]]
    proc = subprocess.Popen(
        full_cmd,
        stdout=subprocess.PIPE if extra_prog else subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        errors="ignore",
        bufsize=1,
    )
    tail: collections.deque[str] = collections.deque(maxlen=60)
    t_start = _time.time()

    def _drain_err() -> None:
        assert proc.stderr is not None
        try:
            for line in proc.stderr:
                tail.append(line)
        except Exception:
            pass

    def _drain_out() -> None:
        if not proc.stdout or not progress_cb or total_duration <= 0:
            return
        try:
            for line in proc.stdout:
                if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                    val_str = line.split("=", 1)[1].strip()
                    if val_str.isdigit():
                        sec = float(val_str) / 1_000_000.0
                        pct = max(0.0, min(0.99, sec / total_duration))
                        elapsed = _time.time() - t_start
                        eta = (elapsed / pct - elapsed) if pct > 0.04 else 0.0
                        progress_cb(pct, max(0.0, eta))
        except Exception:
            pass

    err_reader = threading.Thread(target=_drain_err, daemon=True)
    err_reader.start()
    out_reader = None
    if extra_prog:
        out_reader = threading.Thread(target=_drain_out, daemon=True)
        out_reader.start()

    while True:
        if cancel_check and cancel_check():
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
            raise RuntimeError("CANCELLED")
        try:
            ret = proc.wait(timeout=0.35)
            err_reader.join(timeout=2.0)
            if out_reader:
                out_reader.join(timeout=1.0)
            full_err = "".join(tail)
            if ret != 0:
                raise RuntimeError(f"FFmpeg failed (code {ret}): {full_err[-600:]}")
            if progress_cb:
                progress_cb(1.0, 0.0)
            return full_err
        except subprocess.TimeoutExpired:
            continue


def get_video_info(path: Path) -> dict[str, Any]:
    ffprobe = find_ffprobe()
    if ffprobe:
        try:
            r = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "quiet",
                    "-print_format",
                    "json",
                    "-show_format",
                    "-show_streams",
                    str(path),
                ],
                capture_output=True,
                text=True,
                timeout=20,
                errors="ignore",
            )
            if r.returncode == 0 and r.stdout.strip():
                data = json.loads(r.stdout)
                fmt = data.get("format") or {}
                streams = data.get("streams") or []
                vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
                astream = next((s for s in streams if s.get("codec_type") == "audio"), None)
                if not vstream:
                    raise RuntimeError("This file does not contain a valid video stream.")
                fps = 30.0
                r_fps = vstream.get("avg_frame_rate") or vstream.get("r_frame_rate") or "30/1"
                if "/" in str(r_fps):
                    num, den = str(r_fps).split("/", 1)
                    if float(den) > 0:
                        fps = float(num) / float(den)
                return {
                    "duration": float(fmt.get("duration") or vstream.get("duration") or 0.0),
                    "width": int(vstream.get("width") or 0),
                    "height": int(vstream.get("height") or 0),
                    "fps": round(fps, 3),
                    "has_audio": astream is not None,
                    "video_codec": str(vstream.get("codec_name") or ""),
                    "size_bytes": path.stat().st_size,
                }
        except RuntimeError:
            raise
        except Exception as exc:
            logger.warning("ffprobe failed (%s), falling back to ffmpeg -i", exc)

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")
    r = subprocess.run(
        [ffmpeg, "-i", str(path)],
        capture_output=True,
        text=True,
        timeout=20,
        errors="ignore",
    )
    err = r.stderr
    dm = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", err)
    if not dm:
        raise RuntimeError("Could not read this video file. Ensure it is a valid video format.")
    dur = int(dm[1]) * 3600 + int(dm[2]) * 60 + float(dm[3])
    vm = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", err)
    w, h = (int(vm[1]), int(vm[2])) if vm else (1920, 1080)
    fm = re.search(r"([\d.]+)\s*fps", err)
    fps = float(fm[1]) if fm else 30.0
    has_audio = "Audio:" in err
    return {
        "duration": dur,
        "width": w,
        "height": h,
        "fps": round(fps, 3),
        "has_audio": has_audio,
        "video_codec": "",
        "size_bytes": path.stat().st_size,
    }


def extract_thumbnail(video_path: Path, out_path: Path, at_sec: float = 1.0) -> bool:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return False
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-ss",
                f"{max(0.0, at_sec):.2f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-q:v",
                "3",
                str(out_path),
            ],
            capture_output=True,
            timeout=15,
            errors="ignore",
        )
        return out_path.exists() and out_path.stat().st_size > 0
    except Exception:
        return False


def extract_audio_wav(
    video_path: Path,
    wav_path: Path,
    cancel_check: Callable[[], bool] | None = None,
) -> Path:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(wav_path),
    ]
    _run_ffmpeg_cancelable(cmd, cancel_check=cancel_check)
    return wav_path


def make_analysis_proxy(
    video_path: Path,
    start_sec: float,
    length_sec: float,
    out_path: Path,
    cancel_check: Callable[[], bool] | None = None,
) -> Path:
    """Create a tiny 360p 1 fps proxy video with mono audio for fast Gemini upload & analysis."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-ss",
        f"{max(0.0, start_sec):.2f}",
        "-i",
        str(video_path),
        "-t",
        f"{max(1.0, length_sec):.2f}",
        "-vf",
        "fps=0.5,scale=-2:240",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "36",
        "-c:a",
        "aac",
        "-b:a",
        "32k",
        "-ac",
        "1",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    _run_ffmpeg_cancelable(cmd, cancel_check=cancel_check)
    return out_path


def detect_keep_segments(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    noise_db: float = -32.0,
    min_silence_dur: float = 0.65,
    pad_sec: float = 0.12,
) -> list[tuple[float, float]]:
    """
    Detect silences in [start_sec, end_sec] using FFmpeg silencedetect and return
    relative keep segments [(rel_s, rel_e), ...] within [0, end_sec - start_sec].
    """
    ffmpeg = find_ffmpeg()
    clip_len = max(0.5, end_sec - start_sec)
    if not ffmpeg:
        return [(0.0, clip_len)]

    cmd = [
        ffmpeg,
        "-hide_banner",
        "-ss",
        f"{max(0.0, start_sec):.3f}",
        "-t",
        f"{clip_len:.3f}",
        "-i",
        str(video_path),
        "-vn",
        "-af",
        f"silencedetect=noise={noise_db}dB:d={min_silence_dur}",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, errors="ignore")
    log = proc.stderr

    silences: list[tuple[float, float]] = []
    cur_start: float | None = None
    for line in log.splitlines():
        ms = re.search(r"silence_start:\s*([\d.]+)", line)
        if ms:
            cur_start = float(ms.group(1))
            continue
        me = re.search(r"silence_end:\s*([\d.]+)", line)
        if me and cur_start is not None:
            sil_end = min(clip_len, float(me.group(1)))
            if sil_end - cur_start >= min_silence_dur:
                silences.append((max(0.0, cur_start), sil_end))
            cur_start = None
    if cur_start is not None and clip_len - cur_start >= min_silence_dur:
        silences.append((max(0.0, cur_start), clip_len))

    if not silences:
        return [(0.0, clip_len)]

    # Invert silences into speech segments with natural breathing padding
    keep: list[tuple[float, float]] = []
    pos = 0.0
    for s0, s1 in silences:
        seg_s = max(0.0, pos)
        seg_e = min(clip_len, s0 + pad_sec)
        if seg_e - seg_s >= 0.25:
            keep.append((round(seg_s, 3), round(seg_e, 3)))
        pos = max(pos, s1 - pad_sec)
    if clip_len - pos >= 0.25:
        keep.append((round(pos, 3), round(clip_len, 3)))

    # Merge tiny adjacent segments if padding overlapped
    merged: list[tuple[float, float]] = []
    for ks, ke in keep:
        if merged and ks <= merged[-1][1] + 0.08:
            merged[-1] = (merged[-1][0], max(merged[-1][1], ke))
        else:
            merged.append((ks, ke))

    # Safety fallback: never strip more than 75% or leave < 1.5s
    total_keep = sum(e - s for s, e in merged)
    if total_keep < 1.5 or total_keep < clip_len * 0.25:
        return [(0.0, clip_len)]
    # Cap segment count to avoid gigantic filtergraphs
    if len(merged) > 30:
        return [(0.0, clip_len)]
    return merged


def _resolve_target_dimensions(
    aspect_ratio: str,
    quality: str,
    src_w: int,
    src_h: int,
) -> tuple[int, int]:
    q = quality.lower()
    if q not in ("720p", "1080p", "4k"):
        q = "1080p"

    # Never fake-upscale a 1080p/720p source into 4K (4x-8x slower CPU encode, zero extra detail)
    if q == "4k" and src_h > 0 and src_h < 1800:
        q = "1080p" if src_h >= 900 else "720p"

    if aspect_ratio in ASPECT_DIMENSIONS:
        tw, th = ASPECT_DIMENSIONS[aspect_ratio][q]
        return tw, th

    # Original aspect ratio capped at target height
    cap_h = {"720p": 720, "1080p": 1080, "4k": 2160}[q]
    if src_h <= 0 or src_w <= 0:
        return (1920, 1080)
    scale = min(1.0, cap_h / float(src_h)) if src_h > cap_h else (cap_h / float(src_h) if q == "4k" and src_h >= 1440 else 1.0)
    tw = max(2, (int(round(src_w * scale)) // 2) * 2)
    th = max(2, (int(round(src_h * scale)) // 2) * 2)
    return tw, th


def render_clip(
    source_path: Path,
    output_path: Path,
    thumbnail_path: Path,
    start_sec: float,
    end_sec: float,
    aspect_ratio: str = "9:16",
    layout: str = "smart_crop",
    quality: str = "1080p",
    crop_x: float = 0.5,
    crop_y: float = 0.5,
    crop_zoom: float = 1.0,
    silence_removal: bool = False,
    words: list[dict[str, Any]] | None = None,
    subtitle_style: dict[str, Any] | None = None,
    hook_text: str = "",
    use_gpu: bool = True,
    render_preset: str = "balanced",
    video_info: dict[str, Any] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    progress_cb: Callable[[float, str, float], None] | None = None,
) -> dict[str, Any]:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")

    hw = detect_hardware()
    info = video_info or get_video_info(source_path)
    src_w = int(info.get("width") or 1920)
    src_h = int(info.get("height") or 1080)
    has_audio = bool(info.get("has_audio", True))

    start_sec = max(0.0, float(start_sec))
    end_sec = min(float(info.get("duration") or end_sec), float(end_sec))
    if end_sec <= start_sec + 0.5:
        raise RuntimeError("Clip duration is too short (minimum 0.5 seconds).")

    clip_len = end_sec - start_sec
    tw, th = _resolve_target_dimensions(aspect_ratio, quality, src_w, src_h)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Silence detection (relative to clip start)
    keep_segments: list[tuple[float, float]] = [(0.0, clip_len)]
    applied_silence_removal = False
    if silence_removal and has_audio:
        detected = detect_keep_segments(source_path, start_sec, end_sec)
        if len(detected) > 1 or (detected and (detected[0][1] - detected[0][0]) < clip_len - 0.5):
            keep_segments = detected
            applied_silence_removal = True

    final_duration = sum(e - s for s, e in keep_segments)

    # 2. Generate animated ASS subtitles if enabled & libass available
    ass_path: Path | None = None
    sub_enabled = bool((subtitle_style or {}).get("enabled", True)) and bool(hw.get("libass_available"))
    if sub_enabled and words:
        # Convert word timestamps to clip-relative then remap for silence removal
        rel_words = [
            {
                "word": w["word"],
                "start": max(0.0, float(w["start"]) - start_sec),
                "end": min(clip_len, float(w["end"]) - start_sec),
            }
            for w in words
            if float(w["end"]) > start_sec and float(w["start"]) < end_sec
        ]
        remapped = remap_words_to_segments(rel_words, keep_segments) if applied_silence_removal else rel_words
        if remapped:
            ass_candidate = output_path.with_suffix(".ass")
            ass_path = generate_ass_subtitles(
                words=remapped,
                output_path=ass_candidate,
                play_res_x=tw,
                play_res_y=th,
                style=subtitle_style,
                hook_text=hook_text,
            )

    # 3. Build visual reframing / crop filter
    zoom = max(1.0, min(2.5, float(crop_zoom or 1.0)))
    cx_manual = max(0.0, min(1.0, float(crop_x if crop_x is not None else 0.5)))
    cy_manual = max(0.0, min(1.0, float(crop_y if crop_y is not None else 0.5)))

    effective_layout = layout if layout in ("smart_crop", "crop", "blur", "original") else "smart_crop"
    if aspect_ratio == "original":
        effective_layout = "original"

    filter_parts: list[str] = []

    # Trim / concat stage for silence removal
    if applied_silence_removal and len(keep_segments) > 1:
        v_labels = []
        a_labels = []
        for idx, (ks, ke) in enumerate(keep_segments):
            filter_parts.append(f"[0:v]trim=start={ks:.3f}:end={ke:.3f},setpts=PTS-STARTPTS[sv{idx}]")
            v_labels.append(f"[sv{idx}]")
            if has_audio:
                filter_parts.append(f"[0:a]atrim=start={ks:.3f}:end={ke:.3f},asetpts=PTS-STARTPTS[sa{idx}]")
                a_labels.append(f"[sa{idx}]")
        if has_audio:
            interleaved = "".join(v_labels[i] + a_labels[i] for i in range(len(keep_segments)))
            filter_parts.append(f"{interleaved}concat=n={len(keep_segments)}:v=1:a=1[cv][ca]")
        else:
            filter_parts.append(f"{''.join(v_labels)}concat=n={len(keep_segments)}:v=1:a=0[cv]")
        v_in = "[cv]"
        a_in = "[ca]" if has_audio else None
    elif applied_silence_removal and len(keep_segments) == 1:
        ks, ke = keep_segments[0]
        filter_parts.append(f"[0:v]trim=start={ks:.3f}:end={ke:.3f},setpts=PTS-STARTPTS[cv]")
        v_in = "[cv]"
        if has_audio:
            filter_parts.append(f"[0:a]atrim=start={ks:.3f}:end={ke:.3f},asetpts=PTS-STARTPTS[ca]")
            a_in = "[ca]"
        else:
            a_in = None
    else:
        v_in = "[0:v]"
        a_in = "0:a?" if has_audio else None

    # Layout / Reframing filter
    target_ar = tw / float(th)
    src_ar = src_w / float(src_h) if src_h > 0 else 16.0 / 9.0

    if effective_layout == "blur":
        fg_w = int(round(tw * zoom))
        fg_h = int(round(th * zoom))
        filter_parts.append(
            f"{v_in}split=2[bg_in][fg_in];"
            f"[bg_in]scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th},boxblur=24:4,eq=brightness=-0.08[bg];"
            f"[fg_in]scale={fg_w}:{fg_h}:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=x=(W-w)*{cx_manual:.3f}:y=(H-h)*{cy_manual:.3f},setsar=1[vout_base]"
        )
    elif effective_layout in ("smart_crop", "crop"):
        # Compute zoomed crop window matching target aspect ratio within source frame
        if src_ar > target_ar:
            # Source is wider than target -> crop width
            crop_h = int(round(src_h / zoom))
            crop_w = int(round(crop_h * target_ar))
        else:
            crop_w = int(round(src_w / zoom))
            crop_h = int(round(crop_w / target_ar))
        crop_w = max(2, min(src_w, (crop_w // 2) * 2))
        crop_h = max(2, min(src_h, (crop_h // 2) * 2))

        max_y = max(0, src_h - crop_h)
        y_pos = int(round(cy_manual * max_y))

        if effective_layout == "smart_crop" and src_w - crop_w > 16:
            pts = track_speaker_positions(source_path, start_sec, end_sec)
            x_expr = build_ffmpeg_crop_x_expr(pts, src_w, crop_w, manual_offset_x=cx_manual)
            x_expr_escaped = x_expr.replace(",", r"\,")
            filter_parts.append(
                f"{v_in}crop={crop_w}:{crop_h}:x='{x_expr_escaped}':y={y_pos},scale={tw}:{th},setsar=1[vout_base]"
            )
        else:
            max_x = max(0, src_w - crop_w)
            x_pos = int(round(cx_manual * max_x))
            filter_parts.append(
                f"{v_in}crop={crop_w}:{crop_h}:x={x_pos}:y={y_pos},scale={tw}:{th},setsar=1[vout_base]"
            )
    else:
        # Original shape (apply zoom if > 1)
        if zoom > 1.01:
            crop_w = max(2, (int(round(src_w / zoom)) // 2) * 2)
            crop_h = max(2, (int(round(src_h / zoom)) // 2) * 2)
            x_pos = int(round(cx_manual * max(0, src_w - crop_w)))
            y_pos = int(round(cy_manual * max(0, src_h - crop_h)))
            filter_parts.append(
                f"{v_in}crop={crop_w}:{crop_h}:{x_pos}:{y_pos},scale={tw}:{th},setsar=1[vout_base]"
            )
        else:
            filter_parts.append(f"{v_in}scale={tw}:{th},setsar=1[vout_base]")

    # Subtitles burn-in
    if ass_path and ass_path.exists():
        escaped_ass = escape_ffmpeg_filter_path(ass_path)
        filter_parts.append(f"[vout_base]ass='{escaped_ass}'[vout]")
    else:
        filter_parts.append("[vout_base]null[vout]")

    filter_complex = ";".join(filter_parts)

    # 3.5 FAST STREAM-COPY PATH (zero re-encoding when no visual/subtitle/silence changes needed!)
    can_stream_copy = (
        aspect_ratio == "original"
        and layout in ("original", "crop")
        and zoom <= 1.01
        and not applied_silence_removal
        and not (ass_path and ass_path.exists())
    )
    if can_stream_copy:
        copy_cmd = [
            ffmpeg, "-y",
            "-ss", f"{start_sec:.3f}",
            "-t", f"{clip_len:.3f}",
            "-i", str(source_path),
            "-c", "copy",
            "-movflags", "+faststart",
            str(output_path),
        ]
        try:
            _run_ffmpeg_cancelable(
                copy_cmd,
                cancel_check=cancel_check,
                total_duration=clip_len,
                progress_cb=(lambda p, eta: progress_cb(p, "stream_copy", eta)) if progress_cb else None,
            )
            extract_thumbnail(output_path, thumbnail_path, at_sec=min(1.5, clip_len / 3.0))
            return {
                "file_path": str(output_path),
                "thumbnail_path": str(thumbnail_path) if thumbnail_path.exists() else "",
                "duration": round(clip_len, 2),
                "width": src_w,
                "height": src_h,
                "encoder": "stream_copy",
                "silence_removed": False,
                "subtitles_burned": False,
            }
        except Exception as exc:
            logger.warning("Stream-copy fallback to full encode: %s", exc)

    # 4. Encoder selection (NVIDIA RTX 4050 NVENC with CPU fallback + preset tuning)
    nvenc = bool(use_gpu and hw.get("nvenc_available"))
    codec_args, enc_name = get_encoder_args(nvenc, render_preset)

    cmd = [
        ffmpeg,
        "-y",
        "-ss",
        f"{start_sec:.3f}",
        "-t",
        f"{clip_len:.3f}",
        "-i",
        str(source_path),
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
    ]
    if a_in is not None:
        cmd.extend(["-map", a_in, "-c:a", "aac", "-b:a", "160k", "-ar", "48000"])
    else:
        cmd.append("-an")
    cmd.extend([*codec_args, "-movflags", "+faststart", str(output_path)])

    try:
        _run_ffmpeg_cancelable(
            cmd,
            cancel_check=cancel_check,
            total_duration=final_duration,
            progress_cb=(lambda p, eta: progress_cb(p, enc_name, eta)) if progress_cb else None,
        )
    except RuntimeError as exc:
        if str(exc) == "CANCELLED":
            raise
        if nvenc:
            logger.warning("NVENC render failed (%s); falling back to libx264 CPU", exc)
            cpu_args, enc_name = get_encoder_args(False, render_preset)
            cpu_cmd = [
                ffmpeg,
                "-y",
                "-ss",
                f"{start_sec:.3f}",
                "-t",
                f"{clip_len:.3f}",
                "-i",
                str(source_path),
                "-filter_complex",
                filter_complex,
                "-map",
                "[vout]",
            ]
            if a_in is not None:
                cpu_cmd.extend(["-map", a_in, "-c:a", "aac", "-b:a", "160k", "-ar", "48000"])
            else:
                cpu_cmd.append("-an")
            cpu_cmd.extend([*cpu_args, "-movflags", "+faststart", str(output_path)])
            _run_ffmpeg_cancelable(
                cpu_cmd,
                cancel_check=cancel_check,
                total_duration=final_duration,
                progress_cb=(lambda p, eta: progress_cb(p, enc_name, eta)) if progress_cb else None,
            )
            nvenc = False
        else:
            raise

    # 5. Extract clip thumbnail
    extract_thumbnail(output_path, thumbnail_path, at_sec=min(1.5, final_duration / 3.0))

    return {
        "file_path": str(output_path),
        "thumbnail_path": str(thumbnail_path) if thumbnail_path.exists() else "",
        "duration": round(final_duration, 2),
        "width": tw,
        "height": th,
        "encoder": "h264_nvenc" if nvenc else "libx264",
        "silence_removed": applied_silence_removal,
        "subtitles_burned": bool(ass_path and ass_path.exists()),
    }
