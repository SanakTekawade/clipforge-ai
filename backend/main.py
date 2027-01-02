from __future__ import annotations

import io
import json
import logging
import re
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import database as db
from .config import (
    FRONTEND_DIST,
    PROJECTS_DIR,
    RECOMMENDED_MODELS,
    detect_hardware,
    get_gemini_api_key,
    get_gemini_model,
    get_masked_key,
    update_env_values,
)
from .gemini_service import verify_api_key_and_model
from .gemini_queue import gemini_queue
from .pipeline import (
    cancel_project,
    generate_clips_from_moments,
    rerender_single_clip,
    resume_paused_quota_projects,
    start_batch_projects,
    start_project_job,
)
from .youtube_publisher import (
    build_auth_url as yt_build_auth_url,
    disconnect as yt_disconnect,
    get_auth_status as yt_get_auth_status,
    handle_oauth_callback as yt_handle_oauth_callback,
    save_oauth_client as yt_save_oauth_client,
    upload_short_to_youtube,
)
from .video_processor import (
    fetch_youtube_metadata,
    is_valid_youtube_url,
    sha256_file,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("clipforge")

ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".wmv", ".flv"}
SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,40}$")

app = FastAPI(title="ClipForge AI API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    db.init_db()
    hw = detect_hardware()
    logger.info(
        "ClipForge AI started | Python %s | FFmpeg=%s | NVENC=%s | Whisper=%s (%s) | libass=%s",
        hw["python_version"],
        hw["ffmpeg_available"],
        hw["nvenc_available"],
        hw["whisper_available"],
        hw["whisper_device"],
        hw["libass_available"],
    )


def _safe_path(base: Path, *parts: str) -> Path:
    for p in parts:
        if not p or ".." in p or "/" in p or "\\" in p or not SAFE_FILENAME_RE.match(p):
            raise HTTPException(status_code=400, detail="Invalid file path")
    target = (base.joinpath(*parts)).resolve()
    if not str(target).startswith(str(base.resolve())):
        raise HTTPException(status_code=403, detail="Access denied")
    return target


@app.get("/api/health")
def health() -> dict[str, Any]:
    hw = detect_hardware()
    api_key = get_gemini_api_key()
    return {
        "status": "ok",
        "gemini": {
            "configured": bool(api_key),
            "key_preview": get_masked_key(api_key),
            "model": get_gemini_model(),
            "recommended_models": RECOMMENDED_MODELS,
        },
        "hardware": hw,
    }


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    api_key = get_gemini_api_key()
    return {
        "gemini_configured": bool(api_key),
        "gemini_key_preview": get_masked_key(api_key),
        "gemini_model": get_gemini_model(),
        "recommended_models": RECOMMENDED_MODELS,
        "preferences": db.get_app_settings(),
        "hardware": detect_hardware(),
    }


@app.put("/api/settings")
async def update_settings(request: Request) -> dict[str, Any]:
    body = await request.json()
    env_updates: dict[str, str] = {}
    if "gemini_api_key" in body and isinstance(body["gemini_api_key"], str):
        val = body["gemini_api_key"].strip()
        if val and not val.startswith("AIza..."):
            env_updates["GEMINI_API_KEY"] = val
        elif val == "":
            env_updates["GEMINI_API_KEY"] = ""
    if "gemini_model" in body and isinstance(body["gemini_model"], str):
        val = body["gemini_model"].strip()
        if val:
            env_updates["GEMINI_MODEL"] = val
    if env_updates:
        update_env_values(env_updates)

    if isinstance(body.get("preferences"), dict):
        db.save_app_settings(body["preferences"])

    return get_settings()


@app.post("/api/settings/verify-gemini")
async def verify_gemini(request: Request) -> dict[str, Any]:
    body: dict[str, Any] = {}
    try:
        body = await request.json()
    except Exception:
        pass
    api_key = body.get("gemini_api_key")
    model = body.get("gemini_model")
    if isinstance(api_key, str) and api_key.strip().startswith("AIza..."):
        api_key = None
    return verify_api_key_and_model(api_key=api_key, model_name=model)


@app.post("/api/validate-url")
async def validate_url(request: Request) -> dict[str, Any]:
    body = await request.json()
    url = str(body.get("url") or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="Please enter a YouTube video URL.")
    if not is_valid_youtube_url(url):
        raise HTTPException(
            status_code=400,
            detail="Invalid YouTube URL. Supported: youtube.com/watch?v=..., youtu.be/..., youtube.com/shorts/...",
        )
    try:
        meta = fetch_youtube_metadata(url)
        return meta
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects")
async def create_project(
    url: str = Form(default=""),
    file: UploadFile | None = File(default=None),
    title: str = Form(default=""),
    max_clips: int = Form(default=10),
    min_duration: int = Form(default=30),
    max_duration: int = Form(default=60),
    aspect_ratio: str = Form(default="9:16"),
    layout: str = Form(default="smart_crop"),
    quality: str = Form(default="1080p"),
    focus_prompt: str = Form(default=""),
    enable_subtitles: str = Form(default="true"),
    silence_removal: str = Form(default="false"),
    whisper_model: str = Form(default="base"),
    analysis_mode: str = Form(default="fast"),
    subtitle_style: str = Form(default="{}"),
    gaming_mode: str = Form(default="false"),
    gaming_settings: str = Form(default="{}"),
) -> dict[str, Any]:
    clean_url = (url or "").strip()
    has_file = file is not None and bool(file.filename)

    if not has_file and not clean_url:
        raise HTTPException(status_code=400, detail="Paste a YouTube link or upload a video file.")
    if not has_file and not is_valid_youtube_url(clean_url):
        raise HTTPException(status_code=400, detail="Please provide a valid YouTube video URL.")
    if not get_gemini_api_key():
        raise HTTPException(
            status_code=400,
            detail="GEMINI_API_KEY is not configured. Open Settings to add your Gemini API key first.",
        )

    project_id = f"proj_{uuid.uuid4().hex[:10]}"
    proj_dir = PROJECTS_DIR / project_id
    proj_dir.mkdir(parents=True, exist_ok=True)

    source_path_str = ""
    source_type = "youtube"
    source_hash = ""
    proj_title = title.strip() or "YouTube Video"

    if has_file and file is not None:
        source_type = "upload"
        clean_url = ""
        ext = Path(file.filename or "video.mp4").suffix.lower()
        if ext not in ALLOWED_VIDEO_EXTS:
            shutil.rmtree(proj_dir, ignore_errors=True)
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported video format '{ext}'. Supported: {', '.join(sorted(ALLOWED_VIDEO_EXTS))}",
            )
        dest = proj_dir / f"source{ext}"
        try:
            with dest.open("wb") as out:
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
        except Exception as exc:
            shutil.rmtree(proj_dir, ignore_errors=True)
            raise HTTPException(status_code=500, detail=f"Failed to save uploaded video: {exc}")
        source_path_str = str(dest)
        source_hash = sha256_file(dest)
        proj_title = title.strip() or Path(file.filename or "Uploaded Video").stem

    try:
        sub_style_parsed = json.loads(subtitle_style) if subtitle_style else {}
    except Exception:
        sub_style_parsed = {}
    try:
        gaming_settings_parsed = json.loads(gaming_settings) if gaming_settings else {}
    except Exception:
        gaming_settings_parsed = {}

    min_d = max(5, min(300, int(min_duration)))
    max_d = max(min_d + 5, min(600, int(max_duration)))
    ar = aspect_ratio if aspect_ratio in ("9:16", "16:9", "1:1", "original") else "9:16"
    ly = layout if layout in ("smart_crop", "crop", "blur", "original") else "smart_crop"
    ql = quality.lower() if quality.lower() in ("720p", "1080p", "4k") else "1080p"

    settings = {
        "max_clips": 0 if int(max_clips) <= 0 else max(1, min(60, int(max_clips))),
        "min_duration": min_d,
        "max_duration": max_d,
        "aspect_ratio": ar,
        "layout": ly,
        "quality": ql,
        "focus_prompt": focus_prompt.strip(),
        "enable_subtitles": enable_subtitles.lower() in ("true", "1", "yes", "on"),
        "silence_removal": silence_removal.lower() in ("true", "1", "yes", "on"),
        "whisper_model": whisper_model if whisper_model in ("tiny", "base", "small", "medium") else "base",
        "analysis_mode": analysis_mode if analysis_mode in ("fast", "visual") else "fast",
        "gaming_mode": gaming_mode.lower() in ("true", "1", "yes", "on"),
        "gaming_settings": gaming_settings_parsed,
        "model": get_gemini_model(),
        "subtitle_style": sub_style_parsed,
    }

    project = db.create_project(
        project_id=project_id,
        title=proj_title,
        source_type=source_type,
        source_url=clean_url,
        source_hash=source_hash,
        source_path=source_path_str,
        settings=settings,
    )
    start_project_job(project_id)
    return project


@app.get("/api/projects")
def get_projects() -> list[dict[str, Any]]:
    return db.list_projects()


@app.get("/api/projects/{project_id}")
def get_project_detail(project_id: str) -> dict[str, Any]:
    if not SAFE_ID_RE.match(project_id):
        raise HTTPException(status_code=400, detail="Invalid project ID")
    proj = db.get_project(project_id, include_transcript=False, include_candidates=True)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    proj["clips"] = db.list_clips(project_id=project_id, sort_by="score_desc")
    return proj


@app.post("/api/projects/{project_id}/generate-moments")
async def generate_moments_endpoint(project_id: str, request: Request) -> dict[str, Any]:
    if not SAFE_ID_RE.match(project_id):
        raise HTTPException(status_code=400, detail="Invalid project ID")
    body = await request.json()
    moments = body.get("moments") or []
    if not isinstance(moments, list) or not moments:
        raise HTTPException(status_code=400, detail="Select at least one timeline moment.")
    try:
        clips = generate_clips_from_moments(project_id, moments)
        return {"created": len(clips), "clips": clips}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        logger.exception("Batch moment generation failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Failed to generate selected moments: {exc}")


@app.delete("/api/projects/{project_id}")
def remove_project(project_id: str) -> dict[str, Any]:
    if not SAFE_ID_RE.match(project_id):
        raise HTTPException(status_code=400, detail="Invalid project ID")
    cancel_project(project_id)
    ok = db.delete_project(project_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Project not found")
    proj_dir = PROJECTS_DIR / project_id
    if proj_dir.exists():
        shutil.rmtree(proj_dir, ignore_errors=True)
    return {"deleted": True, "id": project_id}


@app.post("/api/projects/{project_id}/cancel")
def cancel_project_endpoint(project_id: str) -> dict[str, Any]:
    if not SAFE_ID_RE.match(project_id):
        raise HTTPException(status_code=400, detail="Invalid project ID")
    ok = cancel_project(project_id)
    return {"cancelled": ok, "id": project_id}


@app.post("/api/projects/{project_id}/retry")
def retry_project_endpoint(project_id: str) -> dict[str, Any]:
    if not SAFE_ID_RE.match(project_id):
        raise HTTPException(status_code=400, detail="Invalid project ID")
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    if proj["status"] in ("queued", "processing"):
        raise HTTPException(status_code=409, detail="Project is already processing.")
    db.update_project(
        project_id,
        status="queued",
        stage="validating",
        progress=0,
        stage_detail="Retrying...",
        error="",
        error_code="",
    )
    start_project_job(project_id)
    return db.get_project(project_id)  # type: ignore[return-value]


@app.get("/api/projects/{project_id}/download-all")
def download_all_clips_zip(project_id: str):
    if not SAFE_ID_RE.match(project_id):
        raise HTTPException(status_code=400, detail="Invalid project ID")
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    clips = db.list_clips(project_id=project_id, sort_by="score_desc")
    existing = [c for c in clips if c.get("file_path") and Path(c["file_path"]).exists()]
    if not existing:
        raise HTTPException(status_code=404, detail="No rendered clips available to download.")

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_STORED) as zf:
        metadata_lines = [f"ClipForge AI Export — {proj['title']}", f"Source: {proj.get('source_url') or 'Uploaded file'}", ""]
        for c in existing:
            src = Path(c["file_path"])
            safe_title = re.sub(r"[^A-Za-z0-9_-]+", "_", c["title"]).strip("_")[:48] or c["id"]
            arc_name = f"{c['clip_index']:02d}_score{c['score']}_{safe_title}.mp4"
            zf.write(src, arcname=arc_name)
            metadata_lines.extend(
                [
                    f"--- {arc_name} ---",
                    f"Title: {c['title']}",
                    f"Viral Score: {c['score']}/100",
                    f"Timestamps: {c['orig_start']:.1f}s - {c['orig_end']:.1f}s",
                    f"Hook: {c['hook']}",
                    f"Reason: {c['reason']}",
                    f"YouTube Title: {c['youtube_title']}",
                    f"Instagram Caption: {c['instagram_caption']}",
                    f"Facebook Caption: {c['facebook_caption']}",
                    f"Hashtags: {' '.join(c.get('hashtags') or [])}",
                    "",
                ]
            )
        zf.writestr("captions_and_metadata.txt", "\n".join(metadata_lines))

    zip_buf.seek(0)
    safe_proj = re.sub(r"[^A-Za-z0-9_-]+", "_", proj["title"]).strip("_")[:40] or project_id
    return StreamingResponse(
        zip_buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="ClipForge_{safe_proj}.zip"'},
    )


@app.get("/api/clips")
def get_clips(
    project_id: str | None = Query(default=None),
    search: str = Query(default=""),
    min_score: int = Query(default=0, ge=0, le=100),
    sort_by: str = Query(default="score_desc"),
) -> list[dict[str, Any]]:
    return db.list_clips(project_id=project_id, search=search, min_score=min_score, sort_by=sort_by)


@app.get("/api/clips/{clip_id}")
def get_clip_detail(clip_id: str) -> dict[str, Any]:
    if not SAFE_ID_RE.match(clip_id):
        raise HTTPException(status_code=400, detail="Invalid clip ID")
    clip = db.get_clip(clip_id, include_words=True)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    proj = db.get_project(clip["project_id"])
    clip["project_title"] = proj["title"] if proj else ""
    clip["project_duration"] = proj["duration"] if proj else 0
    return clip


@app.patch("/api/clips/{clip_id}")
async def patch_clip(clip_id: str, request: Request) -> dict[str, Any]:
    if not SAFE_ID_RE.match(clip_id):
        raise HTTPException(status_code=400, detail="Invalid clip ID")
    body = await request.json()
    allowed = {
        "title",
        "hook",
        "description",
        "reason",
        "hashtags",
        "youtube_title",
        "instagram_caption",
        "facebook_caption",
        "caption",
        "trim_start",
        "trim_end",
        "aspect_ratio",
        "layout",
        "quality",
        "crop_x",
        "crop_y",
        "crop_zoom",
        "silence_removed",
        "subtitle_style",
        "published_youtube_id",
        "published_youtube_url",
    }
    updates = {k: v for k, v in body.items() if k in allowed}
    updated = db.update_clip(clip_id, **updates)
    if not updated:
        raise HTTPException(status_code=404, detail="Clip not found")
    return updated


@app.post("/api/clips/{clip_id}/render")
async def render_clip_endpoint(clip_id: str, request: Request) -> dict[str, Any]:
    if not SAFE_ID_RE.match(clip_id):
        raise HTTPException(status_code=400, detail="Invalid clip ID")
    edits: dict[str, Any] = {}
    try:
        edits = await request.json()
    except Exception:
        pass
    try:
        updated = rerender_single_clip(clip_id, edits)
        return updated
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        logger.exception("Re-render failed for %s: %s", clip_id, exc)
        raise HTTPException(status_code=500, detail=f"Re-render failed: {exc}")


@app.delete("/api/clips/{clip_id}")
def remove_clip(clip_id: str) -> dict[str, Any]:
    if not SAFE_ID_RE.match(clip_id):
        raise HTTPException(status_code=400, detail="Invalid clip ID")
    clip = db.delete_clip(clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    for key in ("file_path", "thumbnail_path"):
        p_str = clip.get(key)
        if p_str:
            p = Path(p_str)
            p.unlink(missing_ok=True)
            p.with_suffix(".ass").unlink(missing_ok=True)
    return {"deleted": True, "id": clip_id}


@app.get("/api/gemini/quota")
def get_gemini_quota() -> dict[str, Any]:
    return gemini_queue.snapshot()


@app.post("/api/gemini/resume")
def resume_gemini_quota() -> dict[str, Any]:
    db.set_api_quota_pause(0.0, "")
    resumed = resume_paused_quota_projects()
    return {"ok": True, "resumed_projects": resumed, "quota": gemini_queue.snapshot()}


@app.post("/api/projects/batch")
async def create_batch_projects(request: Request) -> dict[str, Any]:
    body = await request.json()
    raw_urls = body.get("urls") or []
    if isinstance(raw_urls, str):
        raw_urls = [u.strip() for u in raw_urls.splitlines() if u.strip()]
    valid_urls = [u.strip() for u in raw_urls if is_valid_youtube_url(str(u).strip())]
    if not valid_urls:
        raise HTTPException(status_code=400, detail="Enter at least one valid YouTube URL.")
    if not get_gemini_api_key():
        raise HTTPException(status_code=400, detail="GEMINI_API_KEY is not configured in Settings.")

    max_clips_raw = int(body.get("max_clips", 0))
    settings = {
        "max_clips": 0 if max_clips_raw <= 0 else max(1, min(60, max_clips_raw)),
        "min_duration": max(5, int(body.get("min_duration", 30))),
        "max_duration": max(10, int(body.get("max_duration", 60))),
        "aspect_ratio": str(body.get("aspect_ratio", "9:16")),
        "layout": str(body.get("layout", "smart_crop")),
        "quality": str(body.get("quality", "1080p")),
        "render_preset": str(body.get("render_preset", "balanced")),
        "focus_prompt": str(body.get("focus_prompt", "")).strip(),
        "enable_subtitles": bool(body.get("enable_subtitles", True)),
        "silence_removal": bool(body.get("silence_removal", False)),
        "whisper_model": str(body.get("whisper_model", "base")),
        "analysis_mode": str(body.get("analysis_mode", "fast")),
        "gaming_mode": bool(body.get("gaming_mode", False)),
        "gaming_settings": body.get("gaming_settings") or {},
        "model": get_gemini_model(),
        "subtitle_style": body.get("subtitle_style") or {},
    }

    created_ids: list[str] = []
    created_projects: list[dict[str, Any]] = []
    for u in valid_urls[:20]:
        pid = f"proj_{uuid.uuid4().hex[:10]}"
        (PROJECTS_DIR / pid).mkdir(parents=True, exist_ok=True)
        p = db.create_project(
            project_id=pid,
            title=f"YouTube Batch ({pid[-5:]})",
            source_type="youtube",
            source_url=u,
            source_hash="",
            source_path="",
            settings=settings,
        )
        created_ids.append(pid)
        created_projects.append(p)

    start_batch_projects(created_ids)
    return {"created": len(created_ids), "projects": created_projects}


@app.get("/api/youtube/status")
def youtube_status() -> dict[str, Any]:
    return yt_get_auth_status()


@app.post("/api/youtube/client")
async def youtube_save_client(request: Request) -> dict[str, Any]:
    body = await request.json()
    try:
        return yt_save_oauth_client(
            client_id=str(body.get("client_id") or ""),
            client_secret=str(body.get("client_secret") or ""),
            raw_json=str(body.get("raw_json") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/youtube/connect")
async def youtube_connect(request: Request) -> dict[str, Any]:
    try:
        base_url = str(request.base_url).rstrip("/")
        # Prefer localhost 127.0.0.1 callback when running locally
        redirect_uri = None
        if "127.0.0.1" in base_url or "localhost" in base_url:
            redirect_uri = f"{base_url}/api/youtube/oauth/callback"
        auth_url = yt_build_auth_url(redirect_uri=redirect_uri)
        return {"auth_url": auth_url}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/youtube/oauth/callback", response_class=HTMLResponse)
def youtube_oauth_callback(
    code: str = Query(default=""),
    state: str = Query(default=""),
    error: str = Query(default=""),
):
    if error:
        return HTMLResponse(
            f"""<html><body style="background:#06070B;color:#f4f4f5;font-family:system-ui;display:flex;align-items:center;justify-content:center;height:100vh;margin:0">
            <div style="background:#111420;border:1px solid #ef4444;border-radius:16px;padding:32px;max-width:440px;text-align:center">
              <h2 style="margin:0 0 10px;color:#fca5a5">YouTube Connection Cancelled</h2>
              <p style="font-size:14px;color:#a1a1aa">{error}</p>
              <button onclick="window.close()" style="margin-top:16px;padding:10px 20px;border-radius:10px;border:none;background:#9333ea;color:#fff;font-weight:700;cursor:pointer">Close Window</button>
            </div></body></html>""",
            status_code=400,
        )
    try:
        ch = yt_handle_oauth_callback(code=code, state=state)
        title = ch.get("title") or "YouTube Channel"
        return HTMLResponse(
            f"""<html><body style="background:#06070B;color:#f4f4f5;font-family:system-ui;display:flex;align-items:center;justify-content:center;height:100vh;margin:0">
            <div style="background:#111420;border:1px solid #10b981;border-radius:16px;padding:32px;max-width:440px;text-align:center">
              <h2 style="margin:0 0 10px;color:#6ee7b7">Connected!</h2>
              <p style="font-size:14px;color:#e4e4e7">YouTube channel <b>{title}</b> is now connected to ClipForge AI.</p>
              <p style="font-size:12px;color:#a1a1aa">You can close this window and return to ClipForge AI.</p>
              <script>try{{window.opener&&window.opener.postMessage({{type:'youtube_connected'}},'*');}}catch(e){{}}setTimeout(()=>window.close(),1800);</script>
            </div></body></html>"""
        )
    except Exception as exc:
        return HTMLResponse(
            f"""<html><body style="background:#06070B;color:#f4f4f5;font-family:system-ui;display:flex;align-items:center;justify-content:center;height:100vh;margin:0">
            <div style="background:#111420;border:1px solid #ef4444;border-radius:16px;padding:32px;max-width:460px;text-align:center">
              <h2 style="margin:0 0 10px;color:#fca5a5">Connection Failed</h2>
              <p style="font-size:13px;color:#d4d4d8">{str(exc)}</p>
              <button onclick="window.close()" style="margin-top:16px;padding:10px 20px;border-radius:10px;border:none;background:#9333ea;color:#fff;font-weight:700;cursor:pointer">Close</button>
            </div></body></html>""",
            status_code=400,
        )


@app.post("/api/youtube/disconnect")
async def youtube_disconnect_endpoint(request: Request) -> dict[str, Any]:
    clear_client = False
    try:
        body = await request.json()
        clear_client = bool(body.get("clear_client", False))
    except Exception:
        pass
    return yt_disconnect(clear_client=clear_client)


@app.post("/api/clips/{clip_id}/publish-youtube")
async def publish_clip_youtube(clip_id: str, request: Request) -> dict[str, Any]:
    if not SAFE_ID_RE.match(clip_id):
        raise HTTPException(status_code=400, detail="Invalid clip ID")
    clip = db.get_clip(clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    file_path = Path(clip.get("file_path") or "")
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Clip MP4 file not found on disk.")

    body: dict[str, Any] = {}
    try:
        body = await request.json()
    except Exception:
        pass

    title = str(body.get("title") or clip.get("youtube_title") or clip.get("title") or "Viral Short")
    description = str(body.get("description") or clip.get("description") or clip.get("caption") or "")
    raw_tags = body.get("hashtags")
    if isinstance(raw_tags, str):
        tags = [t.strip() for t in re.split(r"[\s,]+", raw_tags) if t.strip()]
    elif isinstance(raw_tags, list):
        tags = [str(t) for t in raw_tags]
    else:
        tags = clip.get("hashtags") or []
    privacy_status = str(body.get("privacy_status") or "private").lower()
    made_for_kids = bool(body.get("made_for_kids", False))
    publish_at = str(body.get("publish_at") or "").strip() or None
    force_reupload = bool(body.get("force_reupload", False))

    # Duplicate upload protection
    if not force_reupload:
        existing_up = db.has_completed_youtube_upload(clip_id)
        if existing_up or clip.get("published_youtube_id"):
            dup_url = clip.get("published_youtube_url") or (existing_up or {}).get("url") or ""
            raise HTTPException(
                status_code=409,
                detail=f"This clip was already uploaded to YouTube ({dup_url}). Check 'Allow re-upload' if you intentionally want a duplicate.",
            )

    up_id = f"ytup_{uuid.uuid4().hex[:10]}"
    db.create_youtube_upload(
        {
            "id": up_id,
            "clip_id": clip_id,
            "project_id": clip["project_id"],
            "title": title,
            "privacy_status": "private" if publish_at else privacy_status,
            "publish_at": publish_at or "",
            "status": "uploading",
            "progress": 5,
        }
    )

    try:
        res = upload_short_to_youtube(
            file_path=file_path,
            title=title,
            description=description,
            hashtags=tags,
            privacy_status=privacy_status,
            made_for_kids=made_for_kids,
            publish_at=publish_at,
            progress_cb=lambda pct: db.update_youtube_upload(up_id, progress=round(pct, 1)),
        )
        db.update_youtube_upload(
            up_id,
            video_id=res["video_id"],
            url=res["url"],
            status="completed",
            progress=100,
        )
        updated = db.update_clip(
            clip_id,
            published_youtube_id=res["video_id"],
            published_youtube_url=res["url"],
        )
        return {**res, "upload_id": up_id, "clip": updated}
    except Exception as exc:
        msg = str(exc)
        db.update_youtube_upload(up_id, status="failed", error=msg[:400])
        raise HTTPException(status_code=400, detail=msg)


@app.get("/api/youtube/uploads")
def list_youtube_upload_history(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
    return db.list_youtube_uploads(limit=limit)


@app.post("/api/youtube/bulk-upload")
async def bulk_upload_youtube(request: Request) -> dict[str, Any]:
    import threading

    body = await request.json()
    items = body.get("items") or []
    if not isinstance(items, list) or not items:
        raise HTTPException(status_code=400, detail="Select at least one clip to upload.")

    force = bool(body.get("force_reupload", False))
    queued_records: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []

    for it in items:
        cid = str(it.get("clip_id") or "")
        clip = db.get_clip(cid) if SAFE_ID_RE.match(cid) else None
        if not clip or not Path(clip.get("file_path") or "").exists():
            skipped.append({"clip_id": cid, "reason": "Clip file not found"})
            continue
        if not force and (clip.get("published_youtube_id") or db.has_completed_youtube_upload(cid)):
            skipped.append({"clip_id": cid, "reason": "Already uploaded (duplicate prevented)"})
            continue

        pub_at = str(it.get("publish_at") or "").strip()
        priv = "private" if pub_at else str(it.get("privacy_status") or "private").lower()
        up_id = f"ytup_{uuid.uuid4().hex[:10]}"
        rec = db.create_youtube_upload(
            {
                "id": up_id,
                "clip_id": cid,
                "project_id": clip["project_id"],
                "title": str(it.get("title") or clip.get("youtube_title") or clip.get("title") or "Viral Short"),
                "privacy_status": priv,
                "publish_at": pub_at,
                "status": "queued",
                "progress": 0,
            }
        )
        queued_records.append({**rec, "_meta": it, "_clip": clip})

    def _run_bulk(records: list[dict[str, Any]]) -> None:
        for r in records:
            uid = r["id"]
            it = r["_meta"]
            cl = r["_clip"]
            db.update_youtube_upload(uid, status="uploading", progress=2)
            raw_tags = it.get("hashtags")
            if isinstance(raw_tags, str):
                tags = [t.strip() for t in re.split(r"[\s,]+", raw_tags) if t.strip()]
            elif isinstance(raw_tags, list):
                tags = [str(t) for t in raw_tags]
            else:
                tags = cl.get("hashtags") or []
            try:
                res = upload_short_to_youtube(
                    file_path=Path(cl["file_path"]),
                    title=r["title"],
                    description=str(it.get("description") or cl.get("description") or cl.get("caption") or ""),
                    hashtags=tags,
                    privacy_status=r["privacy_status"],
                    made_for_kids=bool(it.get("made_for_kids", False)),
                    publish_at=r["publish_at"] or None,
                    progress_cb=lambda pct, _u=uid: db.update_youtube_upload(_u, progress=round(pct, 1)),
                )
                db.update_youtube_upload(uid, video_id=res["video_id"], url=res["url"], status="completed", progress=100)
                db.update_clip(cl["id"], published_youtube_id=res["video_id"], published_youtube_url=res["url"])
            except Exception as exc:
                db.update_youtube_upload(uid, status="failed", error=str(exc)[:400])

    if queued_records:
        threading.Thread(target=_run_bulk, args=(queued_records,), daemon=True).start()

    return {
        "queued": len(queued_records),
        "skipped": skipped,
        "uploads": [{k: v for k, v in r.items() if not k.startswith("_")} for r in queued_records],
    }


@app.get("/api/media/projects/{project_id}/{filename}")
def serve_project_media(project_id: str, filename: str):
    if not SAFE_ID_RE.match(project_id):
        raise HTTPException(status_code=400, detail="Invalid project ID")
    path = _safe_path(PROJECTS_DIR, project_id, filename)
    if not path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(path))


@app.get("/api/media/clips/{project_id}/{filename}")
def serve_clip_media(project_id: str, filename: str, download: int = Query(default=0)):
    if not SAFE_ID_RE.match(project_id):
        raise HTTPException(status_code=400, detail="Invalid project ID")
    path = _safe_path(PROJECTS_DIR, project_id, "clips", filename)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Clip file not found")
    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    else:
        headers["Cache-Control"] = "no-store"
    return FileResponse(str(path), headers=headers)


# Serve built React SPA when present
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        candidate = (FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIST.resolve())):
            return FileResponse(str(candidate))
        index = FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(
                str(index),
                headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
            )
        return JSONResponse(status_code=404, content={"detail": "Frontend build not found."})
