from __future__ import annotations

import hashlib
import logging
import shutil
import threading
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from . import database as db
from .config import PROJECTS_DIR, get_gemini_api_key, get_gemini_model
from .gemini_queue import QuotaExhaustedError
from .gemini_service import (
    DEFAULT_FOCUS_PROMPT,
    DEFAULT_GAMING_FOCUS_PROMPT,
    analyze_transcript_fast,
    analyze_video_chunk,
    analyze_youtube_url_direct,
    classify_gemini_error,
    deduplicate_and_rank,
    parse_timestamp,
)
from .gaming_mode import (
    detect_facecam_region,
    normalize_gaming_settings,
    render_gaming_clip,
    resolve_manual_facecam_box,
)
from .transcription import format_transcript_range, slice_words_for_clip, transcribe_audio
from .video_processor import (
    download_youtube_audio_only,
    download_youtube_segment,
    extract_audio_wav,
    extract_thumbnail,
    extract_youtube_id,
    fetch_youtube_info_and_captions,
    get_video_info,
    is_valid_youtube_url,
    make_analysis_proxy,
    render_clip,
    sha256_file,
)

logger = logging.getLogger(__name__)

# Used only for uploaded videos when transcript is empty or user selects Deep Video+Audio mode
CHUNK_SECONDS = 900
OVERLAP_SECONDS = 60

_cancel_lock = threading.Lock()
_cancel_events: dict[str, threading.Event] = {}


def _get_cancel_event(project_id: str) -> threading.Event:
    with _cancel_lock:
        ev = _cancel_events.get(project_id)
        if ev is None:
            ev = threading.Event()
            _cancel_events[project_id] = ev
        return ev


def _clear_cancel_event(project_id: str) -> None:
    with _cancel_lock:
        _cancel_events.pop(project_id, None)


def cancel_project(project_id: str) -> bool:
    with _cancel_lock:
        ev = _cancel_events.get(project_id)
        if ev:
            ev.set()
            return True
    proj = db.get_project(project_id)
    if proj and proj["status"] in ("queued", "processing"):
        db.update_project(
            project_id,
            status="cancelled",
            stage="cancelled",
            stage_detail="Cancelled by user",
        )
        return True
    return False


def start_project_job(project_id: str) -> None:
    ev = _get_cancel_event(project_id)
    ev.clear()
    t = threading.Thread(target=_run_pipeline, args=(project_id,), daemon=True)
    t.start()


def start_batch_projects(project_ids: list[str]) -> None:
    """Process multiple YouTube URL projects sequentially in one worker thread to respect RAM/CPU/API quota."""
    def _runner() -> None:
        for pid in project_ids:
            ev = _get_cancel_event(pid)
            ev.clear()
            _run_pipeline(pid)
    threading.Thread(target=_runner, daemon=True).start()


def resume_paused_quota_projects() -> list[str]:
    paused = db.list_paused_quota_projects()
    resumed: list[str] = []
    for p in paused:
        pid = p["id"]
        db.update_project(pid, status="queued", stage="validating", stage_detail="Resuming after quota reset...", error="", error_code="")
        resumed.append(pid)
    if resumed:
        start_batch_projects(resumed)
    return resumed


def _parse_quality_height(quality: str) -> int:
    q = (quality or "1080p").lower()
    if q == "720p":
        return 720
    if q == "4k":
        return 2160
    return 1080


def _make_cache_key(
    source_hash: str,
    model: str,
    min_dur: int,
    max_dur: int,
    prompt: str,
    analysis_mode: str,
) -> str:
    payload = f"{source_hash}|{model}|{analysis_mode}|{min_dur}|{max_dur}|{(prompt or '').strip().lower()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def _stage(project_id: str, stage: str, progress: float, detail: str) -> None:
    db.update_project(
        project_id,
        status="processing",
        stage=stage,
        progress=round(max(0.0, min(100.0, progress)), 1),
        stage_detail=detail,
    )


def _normalize_candidate(c: dict[str, Any], offset: float, max_len: float, max_dur: int) -> dict[str, Any] | None:
    a = max(0.0, parse_timestamp(str(c.get("start", "0:00"))))
    b = min(max_len, parse_timestamp(str(c.get("end", "0:00"))))
    dur_c = b - a
    if dur_c < 5.0 or dur_c > max_dur + 25:
        return None
    return {
        "orig_start": round(offset + a, 2),
        "orig_end": round(offset + b, 2),
        "title": str(c.get("title") or "Viral Moment").strip(),
        "hook": str(c.get("hook") or "").strip(),
        "description": str(c.get("description") or "").strip(),
        "reason": str(c.get("reason") or "").strip(),
        "hashtags": [
            t if str(t).startswith("#") else f"#{t}"
            for t in (c.get("hashtags") or [])
        ][:10],
        "youtube_title": str(c.get("youtube_title") or c.get("title") or "").strip(),
        "instagram_caption": str(c.get("instagram_caption") or c.get("caption") or "").strip(),
        "facebook_caption": str(c.get("facebook_caption") or c.get("caption") or "").strip(),
        "caption": str(c.get("caption") or "").strip(),
        "score": int(c.get("score") or 0),
        "action_intensity": max(0, min(100, int(c.get("action_intensity", 50)))),
        "reaction_intensity": max(0, min(100, int(c.get("reaction_intensity", 50)))),
        "audio_intensity": max(0, min(100, int(c.get("audio_intensity", 50)))),
        "score_breakdown": c.get("score_breakdown") or {},
    }


def _cleanup_temp(temp_dir: Path) -> None:
    if temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)


def _run_pipeline(project_id: str) -> None:
    ev = _get_cancel_event(project_id)

    def cancelled() -> bool:
        return ev.is_set()

    proj = db.get_project(project_id, include_transcript=True)
    if not proj:
        _clear_cancel_event(project_id)
        return

    settings = proj.get("settings") or {}
    app_settings = db.get_app_settings()
    folder = PROJECTS_DIR / project_id
    folder.mkdir(parents=True, exist_ok=True)
    clips_dir = folder / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    temp_dir = folder / "temp"
    _cleanup_temp(temp_dir)
    temp_dir.mkdir(parents=True, exist_ok=True)

    is_youtube = proj["source_type"] == "youtube"
    try:
        # 1. VALIDATING
        _stage(project_id, "validating", 2, "Validating video source and API configuration...")
        if not get_gemini_api_key():
            raise RuntimeError(
                "invalid_api_key: GEMINI_API_KEY is missing. Add your Gemini API key in Settings or .env and retry."
            )
        if is_youtube and not is_valid_youtube_url(proj["source_url"]):
            raise RuntimeError("invalid_url: Invalid YouTube URL format.")
        if cancelled():
            raise RuntimeError("CANCELLED")

        quality = str(settings.get("quality") or app_settings.get("default_quality") or "1080p")
        max_height = _parse_quality_height(quality)
        model = str(settings.get("model") or get_gemini_model())
        # max_clips == 0 means "Generate All Best Moments" (no artificial fixed cap!)
        raw_max_clips = int(settings.get("max_clips", 10))
        generate_all_mode = raw_max_clips <= 0
        max_clips = 0 if generate_all_mode else max(1, min(60, raw_max_clips))
        render_preset = str(settings.get("render_preset") or app_settings.get("render_preset") or "balanced").lower()
        min_dur = max(5, int(settings.get("min_duration", 30)))
        max_dur = max(min_dur + 5, int(settings.get("max_duration", 60)))
        gaming_mode = bool(settings.get("gaming_mode", False))
        gaming_cfg = normalize_gaming_settings(settings.get("gaming_settings")) if gaming_mode else None
        user_focus = str(settings.get("focus_prompt") or "").strip()
        if gaming_mode:
            focus_prompt = (
                f"{DEFAULT_GAMING_FOCUS_PROMPT}\nAdditional creator instructions: {user_focus}"
                if user_focus
                else DEFAULT_GAMING_FOCUS_PROMPT
            )
            # Gaming Facecam Mode always uses multimodal visual+audio analysis when supported
            analysis_mode = "visual" if (gaming_cfg and (gaming_cfg.get("action_detection") or gaming_cfg.get("reaction_detection"))) else str(settings.get("analysis_mode") or "fast").lower()
        else:
            focus_prompt = user_focus or DEFAULT_FOCUS_PROMPT
            analysis_mode = str(settings.get("analysis_mode") or "fast").lower()
        use_gpu = bool(settings.get("use_gpu", app_settings.get("use_gpu", True)))
        cache_enabled = bool(app_settings.get("cache_enabled", True))
        whisper_model = str(settings.get("whisper_model") or app_settings.get("whisper_model") or "base")

        warnings: list[str] = []
        source_path: Path | None = None
        source_hash = proj.get("source_hash") or ""
        info: dict[str, Any] = {}
        transcript_segments: list[dict[str, Any]] = proj.get("transcript") or []
        all_words: list[dict[str, Any]] = []
        for seg in transcript_segments:
            all_words.extend(seg.get("words") or [])

        # =========================================================================
        # BRANCH A: DIRECT YOUTUBE URL STREAMING (NEVER downloads full video!)
        # =========================================================================
        if is_youtube:
            yt_url = proj["source_url"]
            yt_id = extract_youtube_id(yt_url) or ""
            source_hash = f"yt_{yt_id}_{max_height}"

            _stage(project_id, "importing", 8, "Reading video metadata & captions directly from YouTube URL (no full download)...")
            meta = fetch_youtube_info_and_captions(yt_url)
            total_dur = float(meta["duration"])
            if total_dur < 3:
                raise RuntimeError("unsupported_video: Video is too short or live stream has not finished.")

            info = {
                "duration": total_dur,
                "width": int(meta["width"]),
                "height": int(meta["height"]),
                "fps": float(meta["fps"]),
                "has_audio": True,
            }

            thumb_path = folder / "thumbnail.jpg"
            if meta.get("thumbnail") and not thumb_path.exists():
                try:
                    urllib.request.urlretrieve(str(meta["thumbnail"]), str(thumb_path))
                except Exception:
                    pass

            db.update_project(
                project_id,
                title=meta["title"],
                source_path="",  # Explicitly NOT storing full-length video locally
                source_hash=source_hash,
                duration=total_dur,
                width=info["width"],
                height=info["height"],
                fps=info["fps"],
                thumbnail_path=str(thumb_path) if thumb_path.exists() else "",
            )

            if quality.lower() == "4k" and int(meta.get("max_height") or 0) < 1800:
                warnings.append(
                    f"Source max resolution is {meta.get('max_height', 0)}p; clips will use the highest available stream."
                )

            if meta["segments"] and not transcript_segments:
                transcript_segments = meta["segments"]
                all_words = meta["words"]
                db.update_project(project_id, transcript=transcript_segments)
                _stage(
                    project_id,
                    "transcribing",
                    32,
                    f"Loaded {len(all_words)} timestamped words directly from YouTube captions (no download)",
                )
            elif transcript_segments:
                _stage(project_id, "transcribing", 32, f"Reused cached transcript ({len(all_words)} words)")
            else:
                _stage(
                    project_id,
                    "transcribing",
                    30,
                    "No YouTube captions found — will analyse URL directly & caption each clip individually",
                )

            if cancelled():
                raise RuntimeError("CANCELLED")

            # Analyse YouTube URL directly via Gemini (ZERO full-length download!)
            full_transcript_text = format_transcript_range(
                transcript_segments, 0.0, total_dur, max_chars=90000
            )
            cache_key = _make_cache_key(
                source_hash,
                model,
                min_dur,
                max_dur,
                focus_prompt,
                "yt_gaming" if gaming_mode else "yt_direct",
            )
            cached = db.get_cached_analysis(cache_key) if cache_enabled else None

            candidates: list[dict[str, Any]] = []
            if cached and cached.get("candidates"):
                db.increment_api_usage(cache_hits=1)
                _stage(
                    project_id,
                    "finding_moments",
                    60,
                    f"Loaded {len(cached['candidates'])} cached viral moments (saved API cost)",
                )
                candidates = cached["candidates"]
            else:
                # 1st choice: Fast transcript OR direct YouTube URL in Gemini (both 0 video download!)
                if analysis_mode == "visual" or len(full_transcript_text) < 80:
                    _stage(
                        project_id,
                        "analysing",
                        44,
                        f"Sending YouTube URL directly to Gemini ({model}) — zero local video download...",
                    )
                    try:
                        _stage(
                            project_id,
                            "finding_moments",
                            54,
                            f"Gemini ({model}) watching YouTube URL for viral moments...",
                        )
                        raw_clips = analyze_youtube_url_direct(
                            youtube_url=yt_url,
                            total_length=total_dur,
                            min_dur=min_dur,
                            max_dur=max_dur,
                            max_clips=max(max_clips, 8),
                            focus_prompt=focus_prompt,
                            transcript_snippet=full_transcript_text,
                            model_name=model,
                            cancel_check=cancelled,
                        )
                        for c in raw_clips:
                            norm = _normalize_candidate(c, 0.0, total_dur, max_dur)
                            if norm:
                                candidates.append(norm)
                    except RuntimeError as exc:
                        if str(exc) == "CANCELLED":
                            raise
                        logger.warning("Direct Gemini YouTube URL analysis failed (%s); falling back to transcript/audio-only.", exc)
                        warnings.append("Direct URL video analysis was unavailable for this video; used audio/caption fallback.")
                    except Exception as exc:
                        logger.warning("Direct Gemini YouTube URL analysis failed (%s); falling back to transcript/audio-only.", exc)
                        warnings.append("Direct URL video analysis was unavailable for this video; used audio/caption fallback.")

                # 2nd choice (or Fast default when captions exist): Fast single-shot transcript analysis
                if not candidates:
                    if len(full_transcript_text) < 80:
                        _stage(
                            project_id,
                            "extracting_audio",
                            42,
                            "Fetching temporary audio-only stream for local speech transcription...",
                        )
                        tmp_audio = download_youtube_audio_only(yt_url, temp_dir, cancel_check=cancelled)
                        try:
                            wav_path = temp_dir / "audio.wav"
                            extract_audio_wav(tmp_audio, wav_path, cancel_check=cancelled)
                            tmp_audio.unlink(missing_ok=True)
                            _stage(project_id, "transcribing", 48, f"Transcribing temporary audio (Faster-Whisper {whisper_model})...")
                            tr = transcribe_audio(
                                wav_path,
                                model_size=whisper_model,
                                use_gpu=use_gpu,
                                progress_cb=lambda pct, msg: _stage(project_id, "transcribing", 48 + pct * 8, msg),
                                cancel_check=cancelled,
                            )
                            transcript_segments = tr["segments"]
                            all_words = tr["words"]
                            db.update_project(project_id, transcript=transcript_segments)
                            full_transcript_text = format_transcript_range(
                                transcript_segments, 0.0, total_dur, max_chars=90000
                            )
                        finally:
                            tmp_audio.unlink(missing_ok=True)
                            (temp_dir / "audio.wav").unlink(missing_ok=True)

                    if len(full_transcript_text) < 40:
                        raise RuntimeError(
                            "unsupported_video: Direct YouTube processing could not extract speech or video insights from this URL. Try uploading the video file directly instead."
                        )

                    _stage(
                        project_id,
                        "finding_moments",
                        56,
                        f"Gemini ({model}) finding top viral moments from transcript (zero video download)...",
                    )
                    raw_clips = analyze_transcript_fast(
                        transcript_text=full_transcript_text,
                        total_length=total_dur,
                        min_dur=min_dur,
                        max_dur=max_dur,
                        max_clips=0 if generate_all_mode else max(max_clips, 8),
                        focus_prompt=focus_prompt,
                        model_name=model,
                        cancel_check=cancelled,
                        status_cb=lambda msg: _stage(project_id, "finding_moments", 56, msg),
                    )
                    for c in raw_clips:
                        norm = _normalize_candidate(c, 0.0, total_dur, max_dur)
                        if norm:
                            candidates.append(norm)

                if cache_enabled and candidates:
                    db.save_cached_analysis(cache_key, source_hash, model, transcript_segments, candidates)

            # Save ALL ranked candidates so the interactive AI Best Moment Timeline can reuse them
            all_ranked = deduplicate_and_rank(candidates, max_clips=60)
            db.update_project(project_id, candidates=all_ranked)

            # Rank clips (max_clips == 0 means "Generate All Best Moments")
            _stage(project_id, "ranking", 66, f"Ranking and deduplicating {len(candidates)} candidate moments...")
            picked = all_ranked if generate_all_mode else all_ranked[:max_clips]
            if not picked:
                raise RuntimeError(
                    "no_clips_found: No strong standalone viral moments were found for the selected duration range."
                )

            db.delete_project_clips(project_id)
            for old_clip in clips_dir.glob("*"):
                old_clip.unlink(missing_ok=True)

            # Stream & render ONLY the selected short clips, deleting each temp segment immediately!
            aspect_ratio = str(settings.get("aspect_ratio") or app_settings.get("default_aspect_ratio") or "9:16")
            layout = str(settings.get("layout") or app_settings.get("default_layout") or "smart_crop")
            silence_removal = bool(settings.get("silence_removal", app_settings.get("enable_silence_removal", False)))
            sub_style = dict(app_settings.get("subtitle_style") or {})
            if "enable_subtitles" in settings:
                sub_style["enabled"] = bool(settings["enable_subtitles"])
            if isinstance(settings.get("subtitle_style"), dict):
                sub_style.update(settings["subtitle_style"])

            total_picked = len(picked)
            rendered_count = 0
            last_seg_error: Exception | None = None
            for i, cand in enumerate(picked, 1):
                if cancelled():
                    raise RuntimeError("CANCELLED")

                pct_base = 69 + ((i - 1) / total_picked) * 29
                seg_start = float(cand["orig_start"])
                seg_end = float(cand["orig_end"])
                seg_len = max(1.0, seg_end - seg_start)

                _stage(
                    project_id,
                    "rendering",
                    pct_base,
                    f"Streaming clip {i}/{total_picked} segment ({int(seg_len)}s) from YouTube...",
                )
                tmp_seg: Path | None = None
                tmp_seg_wav: Path | None = None
                try:
                    tmp_seg = download_youtube_segment(
                        url=yt_url,
                        start_sec=seg_start,
                        end_sec=seg_end,
                        out_dir=temp_dir,
                        file_stem=f"seg_{i}",
                        max_height=max_height,
                        cancel_check=cancelled,
                    )
                    seg_info = get_video_info(tmp_seg)
                    actual_seg_dur = float(seg_info["duration"]) or seg_len

                    # Get clip-relative word timestamps
                    clip_words = slice_words_for_clip(all_words, seg_start, seg_end)
                    rel_words = [
                        {
                            "word": w["word"],
                            "start": round(max(0.0, float(w["start"]) - seg_start), 3),
                            "end": round(min(actual_seg_dur, float(w["end"]) - seg_start), 3),
                        }
                        for w in clip_words
                    ]

                    # If YouTube had no captions for this video, transcribe ONLY this short clip locally!
                    if not rel_words and sub_style.get("enabled", True) and seg_info.get("has_audio", True):
                        _stage(project_id, "captions", pct_base + (4 / total_picked), f"Generating captions for clip {i}/{total_picked}...")
                        tmp_seg_wav = temp_dir / f"seg_{i}.wav"
                        try:
                            extract_audio_wav(tmp_seg, tmp_seg_wav, cancel_check=cancelled)
                            tr = transcribe_audio(
                                tmp_seg_wav,
                                model_size=whisper_model,
                                use_gpu=use_gpu,
                                cancel_check=cancelled,
                            )
                            rel_words = tr["words"]
                            clip_words = [
                                {
                                    "word": w["word"],
                                    "start": round(seg_start + float(w["start"]), 3),
                                    "end": round(seg_start + float(w["end"]), 3),
                                }
                                for w in rel_words
                            ]
                        except Exception as exc:
                            logger.warning("Clip %d caption generation skipped: %s", i, exc)

                    clip_id = f"clip_{uuid.uuid4().hex[:10]}"
                    out_file = clips_dir / f"{i:02d}_{clip_id}.mp4"
                    out_thumb = clips_dir / f"{i:02d}_{clip_id}.jpg"

                    if gaming_mode and gaming_cfg:
                        manual_fc = resolve_manual_facecam_box(gaming_cfg, int(seg_info["width"]), int(seg_info["height"]))
                        if manual_fc is not None:
                            facecam_box = manual_fc
                        elif gaming_cfg.get("auto_detect_facecam", True):
                            _stage(project_id, "tracking", pct_base + (6 / total_picked), f"Detecting facecam & gameplay in clip {i}/{total_picked}...")
                            facecam_box = detect_facecam_region(tmp_seg, 0.0, actual_seg_dur)
                        else:
                            facecam_box = None
                    else:
                        facecam_box = None

                    if gaming_mode and facecam_box is not None:
                        if facecam_box.get("layout_changed"):
                            warnings.append(f"Clip {i}: Original facecam layout changed mid-clip; locked onto dominant corner.")
                        _stage(project_id, "rendering", pct_base + (12 / total_picked), f"Rendering gaming split-screen clip {i}/{total_picked} ({facecam_box['corner']} facecam)...")
                        render_res = render_gaming_clip(
                            source_path=tmp_seg,
                            output_path=out_file,
                            thumbnail_path=out_thumb,
                            start_sec=0.0,
                            end_sec=actual_seg_dur,
                            facecam_box=facecam_box,
                            gaming_settings=gaming_cfg,
                            quality=quality,
                            silence_removal=silence_removal,
                            words=rel_words,
                            subtitle_style=sub_style,
                            hook_text=cand.get("hook", ""),
                            use_gpu=use_gpu,
                            render_preset=render_preset,
                            video_info=seg_info,
                            cancel_check=cancelled,
                            progress_cb=lambda p, enc, eta, _i=i, _b=pct_base, _t=cand["title"][:28]: _stage(
                                project_id,
                                "rendering",
                                _b + (12 + p * 15) / total_picked,
                                f"Rendering gaming clip {_i}/{total_picked} [{enc}] · {int(p*100)}%" + (f" · ~{int(eta)}s left" if eta >= 1 else ""),
                            ),
                        )
                        clip_aspect_saved = "9:16"
                        clip_layout_saved = "smart_crop"
                    else:
                        if gaming_mode and gaming_cfg and gaming_cfg.get("auto_detect_facecam", True):
                            warnings.append(f"Clip {i}: No persistent streamer facecam detected — fell back to standard vertical framing.")
                        if layout == "smart_crop" and aspect_ratio != "original":
                            _stage(project_id, "tracking", pct_base + (8 / total_picked), f"Tracking speaker in clip {i}/{total_picked}...")
                        _stage(project_id, "rendering", pct_base + (12 / total_picked), f"Rendering clip {i}/{total_picked}: {cand['title'][:38]}")
                        render_res = render_clip(
                            source_path=tmp_seg,
                            output_path=out_file,
                            thumbnail_path=out_thumb,
                            start_sec=0.0,
                            end_sec=actual_seg_dur,
                            aspect_ratio=aspect_ratio,
                            layout=layout,
                            quality=quality,
                            crop_x=0.5,
                            crop_y=0.5,
                            crop_zoom=1.0,
                            silence_removal=silence_removal,
                            words=rel_words,
                            subtitle_style=sub_style,
                            hook_text=cand.get("hook", ""),
                            use_gpu=use_gpu,
                            render_preset=render_preset,
                            video_info=seg_info,
                            cancel_check=cancelled,
                            progress_cb=lambda p, enc, eta, _i=i, _b=pct_base, _t=cand["title"][:28]: _stage(
                                project_id,
                                "rendering",
                                _b + (12 + p * 15) / total_picked,
                                f"Rendering clip {_i}/{total_picked} [{enc}] · {int(p*100)}%" + (f" · ~{int(eta)}s left" if eta >= 1 else ""),
                            ),
                        )
                        clip_aspect_saved = aspect_ratio
                        clip_layout_saved = layout

                    db.insert_clip(
                        {
                            "id": clip_id,
                            "project_id": project_id,
                            "clip_index": i,
                            "file_path": render_res["file_path"],
                            "thumbnail_path": render_res["thumbnail_path"],
                            "title": cand["title"],
                            "hook": cand["hook"],
                            "description": cand["description"],
                            "reason": cand["reason"],
                            "hashtags": cand["hashtags"],
                            "youtube_title": cand["youtube_title"],
                            "instagram_caption": cand["instagram_caption"],
                            "facebook_caption": cand["facebook_caption"],
                            "caption": cand["caption"],
                            "score": cand["score"],
                            "score_breakdown": cand["score_breakdown"],
                            "orig_start": seg_start,
                            "orig_end": seg_end,
                            "trim_start": seg_start,
                            "trim_end": seg_end,
                            "duration": render_res["duration"],
                            "aspect_ratio": clip_aspect_saved,
                            "layout": clip_layout_saved,
                            "quality": quality,
                            "crop_x": 0.5,
                            "crop_y": 0.5,
                            "crop_zoom": 1.0,
                            "silence_removed": render_res["silence_removed"],
                            "subtitle_style": sub_style,
                            "words": clip_words,
                        }
                    )
                    rendered_count += 1
                except RuntimeError as exc:
                    if str(exc) == "CANCELLED":
                        raise
                    last_seg_error = exc
                    logger.warning("Clip %d/%d segment skipped: %s", i, total_picked, exc)
                    warnings.append(f"Clip {i} skipped: {str(exc)[:140]}")
                except Exception as exc:
                    last_seg_error = exc
                    logger.warning("Clip %d/%d segment failed: %s", i, total_picked, exc)
                    warnings.append(f"Clip {i} skipped: {str(exc)[:140]}")
                finally:
                    # Immediately delete temporary clip segment buffer
                    if tmp_seg is not None:
                        tmp_seg.unlink(missing_ok=True)
                    if tmp_seg_wav is not None:
                        tmp_seg_wav.unlink(missing_ok=True)

            if rendered_count == 0 and last_seg_error is not None:
                raise last_seg_error

            db.update_project(
                project_id,
                status="completed",
                stage="completed",
                progress=100.0,
                stage_detail=f"Completed — {rendered_count} clip{'s' if rendered_count != 1 else ''} ready (full video not stored)",
                warning=" | ".join(warnings)[:500],
                error="",
                error_code="",
            )
            return

        # =========================================================================
        # BRANCH B: DIRECT UPLOADED VIDEO FILE (unchanged full local processing)
        # =========================================================================
        source_path = Path(proj["source_path"]) if proj.get("source_path") else None
        if not source_path or not source_path.exists():
            raise RuntimeError("unsupported_video: Uploaded source video file was not found.")

        _stage(project_id, "importing", 14, "Inspecting uploaded video file...")
        info = get_video_info(source_path)
        total_dur = float(info["duration"])
        if total_dur < 3:
            raise RuntimeError("unsupported_video: Video is too short (must be at least 3 seconds).")
        if not source_hash:
            source_hash = sha256_file(source_path)

        thumb_path = folder / "thumbnail.jpg"
        if not thumb_path.exists():
            extract_thumbnail(source_path, thumb_path, at_sec=min(2.0, total_dur / 3.0))

        if quality.lower() == "4k" and int(info.get("height") or 0) < 1800:
            warnings.append(
                f"Source resolution is {info['width']}x{info['height']}; output resolution matches source."
            )

        db.update_project(
            project_id,
            source_hash=source_hash,
            duration=total_dur,
            width=int(info["width"]),
            height=int(info["height"]),
            fps=float(info["fps"]),
            thumbnail_path=str(thumb_path) if thumb_path.exists() else "",
        )

        # Extract audio & transcribe locally
        wav_path = temp_dir / "audio.wav"
        if not transcript_segments and cache_enabled:
            cached_tr = db.get_cached_transcript(source_hash)
            if cached_tr:
                transcript_segments = cached_tr
                for seg in transcript_segments:
                    all_words.extend(seg.get("words") or [])

        if transcript_segments:
            _stage(project_id, "transcribing", 42, f"Reused transcript ({len(all_words)} words)")
        elif info.get("has_audio", True):
            _stage(project_id, "extracting_audio", 20, "Extracting 16 kHz mono audio track...")
            extract_audio_wav(source_path, wav_path, cancel_check=cancelled)
            if not wav_path.exists() or wav_path.stat().st_size < 1024:
                warnings.append("Extracted audio track was empty; skipping speech transcription.")
            else:
                _stage(project_id, "transcribing", 24, f"Transcribing speech locally (Faster-Whisper {whisper_model})...")
                try:
                    tr = transcribe_audio(
                        wav_path,
                        model_size=whisper_model,
                        use_gpu=use_gpu,
                        progress_cb=lambda pct, msg: _stage(project_id, "transcribing", 24 + pct * 20, msg),
                        cancel_check=cancelled,
                    )
                    transcript_segments = tr["segments"]
                    all_words = tr["words"]
                    db.update_project(project_id, transcript=transcript_segments)
                except RuntimeError as exc:
                    if str(exc) == "CANCELLED":
                        raise
                    logger.warning("Faster-Whisper failed: %s", exc)
                    warnings.append(f"Local transcription skipped: {str(exc)[:140]}")
                except Exception as exc:
                    logger.warning("Faster-Whisper unavailable: %s", exc)
                    warnings.append(f"Local transcription unavailable: {str(exc)[:140]}")
        else:
            warnings.append("Source video has no audio track; subtitles cannot be generated.")

        if cancelled():
            raise RuntimeError("CANCELLED")

        full_transcript_text = format_transcript_range(
            transcript_segments, 0.0, total_dur, max_chars=90000
        )
        use_fast_transcript = (analysis_mode != "visual") and len(full_transcript_text) >= 80
        effective_mode = "fast" if use_fast_transcript else "visual"

        cache_key = _make_cache_key(source_hash, model, min_dur, max_dur, focus_prompt, effective_mode)
        cached = db.get_cached_analysis(cache_key) if cache_enabled else None

        candidates = []
        if cached and cached.get("candidates"):
            _stage(project_id, "finding_moments", 60, f"Loaded {len(cached['candidates'])} cached viral moments")
            candidates = cached["candidates"]
        elif use_fast_transcript:
            _stage(project_id, "finding_moments", 54, f"Gemini ({model}) finding top viral moments (fast mode)...")
            raw_clips = analyze_transcript_fast(
                transcript_text=full_transcript_text,
                total_length=total_dur,
                min_dur=min_dur,
                max_dur=max_dur,
                max_clips=max(max_clips, 8),
                focus_prompt=focus_prompt,
                model_name=model,
                cancel_check=cancelled,
            )
            for c in raw_clips:
                norm = _normalize_candidate(c, 0.0, total_dur, max_dur)
                if norm:
                    candidates.append(norm)
            if cache_enabled and candidates:
                db.save_cached_analysis(cache_key, source_hash, model, transcript_segments, candidates)
        else:
            starts = [0.0] if total_dur <= CHUNK_SECONDS else [
                float(s) for s in range(0, max(1, int(total_dur) - OVERLAP_SECONDS), CHUNK_SECONDS - OVERLAP_SECONDS)
            ]
            _stage(project_id, "analysing", 46, f"Encoding {len(starts)} compact temporary proxy part(s)...")
            proxies: list[tuple[int, float, float, Path]] = []
            for idx, s_off in enumerate(starts):
                if cancelled():
                    raise RuntimeError("CANCELLED")
                length = min(float(CHUNK_SECONDS), total_dur - s_off)
                if length < 5:
                    continue
                proxy = temp_dir / f"proxy_{idx}.mp4"
                make_analysis_proxy(source_path, s_off, length, proxy, cancel_check=cancelled)
                proxies.append((idx, s_off, length, proxy))

            done_parts = 0
            chunk_errors: list[str] = []
            lock = threading.Lock()

            def _process_proxy(item: tuple[int, float, float, Path]) -> list[dict[str, Any]]:
                idx, s_off, length, proxy = item
                tr_snippet = format_transcript_range(transcript_segments, s_off, s_off + length, max_chars=24000)

                def _status(msg: str) -> None:
                    with lock:
                        _stage(
                            project_id,
                            "finding_moments",
                            50 + (done_parts / max(1, len(proxies))) * 14,
                            f"[Part {idx + 1}/{len(proxies)}] {msg}",
                        )

                try:
                    raw = analyze_video_chunk(
                        chunk_path=proxy,
                        chunk_length=length,
                        min_dur=min_dur,
                        max_dur=max_dur,
                        max_clips=max_clips,
                        focus_prompt=focus_prompt,
                        transcript_snippet=tr_snippet,
                        model_name=model,
                        cancel_check=cancelled,
                        status_cb=_status,
                    )
                    return [n for c in raw if (n := _normalize_candidate(c, s_off, length, max_dur))]
                finally:
                    proxy.unlink(missing_ok=True)

            with ThreadPoolExecutor(max_workers=min(3, max(1, len(proxies)))) as pool:
                futs = {pool.submit(_process_proxy, p): p for p in proxies}
                for fut in as_completed(futs):
                    try:
                        candidates.extend(fut.result())
                    except RuntimeError as exc:
                        if str(exc) == "CANCELLED":
                            raise
                        code, msg = classify_gemini_error(exc)
                        chunk_errors.append(msg)
                        if code in ("invalid_api_key", "model_unavailable", "unsupported_video"):
                            raise RuntimeError(f"{code}: {msg}") from exc
                    except Exception as exc:
                        code, msg = classify_gemini_error(exc)
                        chunk_errors.append(msg)
                        if code in ("invalid_api_key", "model_unavailable", "unsupported_video"):
                            raise RuntimeError(f"{code}: {msg}") from exc
                    finally:
                        with lock:
                            done_parts += 1
                            _stage(
                                project_id,
                                "finding_moments",
                                50 + (done_parts / max(1, len(proxies))) * 14,
                                f"Finished analysing {done_parts}/{len(proxies)} video part(s)...",
                            )

            if not candidates and chunk_errors:
                raise RuntimeError(chunk_errors[0])
            if chunk_errors:
                warnings.append(" | ".join(chunk_errors)[:260])
            if cache_enabled and candidates:
                db.save_cached_analysis(cache_key, source_hash, model, transcript_segments, candidates)

        all_ranked_b = deduplicate_and_rank(candidates, max_clips=60)
        db.update_project(project_id, candidates=all_ranked_b)
        _stage(project_id, "ranking", 66, f"Ranking and deduplicating {len(candidates)} candidate moments...")
        picked = all_ranked_b if generate_all_mode else all_ranked_b[:max_clips]
        if not picked:
            raise RuntimeError(
                "no_clips_found: No strong standalone viral moments were found for the selected duration range."
            )

        db.delete_project_clips(project_id)
        for old_clip in clips_dir.glob("*"):
            old_clip.unlink(missing_ok=True)

        aspect_ratio = str(settings.get("aspect_ratio") or app_settings.get("default_aspect_ratio") or "9:16")
        layout = str(settings.get("layout") or app_settings.get("default_layout") or "smart_crop")
        silence_removal = bool(settings.get("silence_removal", app_settings.get("enable_silence_removal", False)))
        sub_style = dict(app_settings.get("subtitle_style") or {})
        if "enable_subtitles" in settings:
            sub_style["enabled"] = bool(settings["enable_subtitles"])
        if isinstance(settings.get("subtitle_style"), dict):
            sub_style.update(settings["subtitle_style"])

        total_picked = len(picked)
        for i, cand in enumerate(picked, 1):
            if cancelled():
                raise RuntimeError("CANCELLED")

            pct_base = 69 + ((i - 1) / total_picked) * 29
            clip_id = f"clip_{uuid.uuid4().hex[:10]}"
            out_file = clips_dir / f"{i:02d}_{clip_id}.mp4"
            out_thumb = clips_dir / f"{i:02d}_{clip_id}.jpg"
            clip_words = slice_words_for_clip(all_words, cand["orig_start"], cand["orig_end"])

            if gaming_mode and gaming_cfg:
                manual_fc = resolve_manual_facecam_box(gaming_cfg, int(info["width"]), int(info["height"]))
                if manual_fc is not None:
                    facecam_box = manual_fc
                elif gaming_cfg.get("auto_detect_facecam", True):
                    _stage(project_id, "tracking", pct_base, f"Detecting facecam & gameplay in clip {i}/{total_picked}...")
                    facecam_box = detect_facecam_region(source_path, cand["orig_start"], cand["orig_end"])
                else:
                    facecam_box = None
            else:
                facecam_box = None

            if gaming_mode and facecam_box is not None:
                if facecam_box.get("layout_changed"):
                    warnings.append(f"Clip {i}: Original facecam layout changed mid-clip; locked onto dominant corner.")
                _stage(project_id, "rendering", pct_base + (9 / total_picked), f"Rendering gaming split-screen clip {i}/{total_picked} ({facecam_box['corner']} facecam)...")
                render_res = render_gaming_clip(
                    source_path=source_path,
                    output_path=out_file,
                    thumbnail_path=out_thumb,
                    start_sec=cand["orig_start"],
                    end_sec=cand["orig_end"],
                    facecam_box=facecam_box,
                    gaming_settings=gaming_cfg,
                    quality=quality,
                    silence_removal=silence_removal,
                    words=clip_words,
                    subtitle_style=sub_style,
                    hook_text=cand.get("hook", ""),
                    use_gpu=use_gpu,
                    render_preset=render_preset,
                    video_info=info,
                    cancel_check=cancelled,
                    progress_cb=lambda p, enc, eta, _i=i, _b=pct_base: _stage(
                        project_id,
                        "rendering",
                        _b + (9 + p * 18) / total_picked,
                        f"Rendering clip {_i}/{total_picked} [{enc}] · {int(p*100)}%" + (f" · ~{int(eta)}s left" if eta >= 1 else ""),
                    ),
                )
                clip_aspect_saved = "9:16"
                clip_layout_saved = "smart_crop"
            else:
                if gaming_mode and gaming_cfg and gaming_cfg.get("auto_detect_facecam", True):
                    warnings.append(f"Clip {i}: No persistent streamer facecam detected — fell back to standard vertical framing.")
                if layout == "smart_crop" and aspect_ratio != "original":
                    _stage(project_id, "tracking", pct_base, f"Tracking speaker in clip {i}/{total_picked}...")
                if sub_style.get("enabled", True) and all_words:
                    _stage(project_id, "captions", pct_base + (4 / total_picked), f"Generating captions for clip {i}/{total_picked}...")
                _stage(project_id, "rendering", pct_base + (9 / total_picked), f"Rendering clip {i}/{total_picked}: {cand['title'][:40]}")
                render_res = render_clip(
                    source_path=source_path,
                    output_path=out_file,
                    thumbnail_path=out_thumb,
                    start_sec=cand["orig_start"],
                    end_sec=cand["orig_end"],
                    aspect_ratio=aspect_ratio,
                    layout=layout,
                    quality=quality,
                    crop_x=0.5,
                    crop_y=0.5,
                    crop_zoom=1.0,
                    silence_removal=silence_removal,
                    words=clip_words,
                    subtitle_style=sub_style,
                    hook_text=cand.get("hook", ""),
                    use_gpu=use_gpu,
                    render_preset=render_preset,
                    video_info=info,
                    cancel_check=cancelled,
                    progress_cb=lambda p, enc, eta, _i=i, _b=pct_base: _stage(
                        project_id,
                        "rendering",
                        _b + (9 + p * 18) / total_picked,
                        f"Rendering clip {_i}/{total_picked} [{enc}] · {int(p*100)}%" + (f" · ~{int(eta)}s left" if eta >= 1 else ""),
                    ),
                )
                clip_aspect_saved = aspect_ratio
                clip_layout_saved = layout

            db.insert_clip(
                {
                    "id": clip_id,
                    "project_id": project_id,
                    "clip_index": i,
                    "file_path": render_res["file_path"],
                    "thumbnail_path": render_res["thumbnail_path"],
                    "title": cand["title"],
                    "hook": cand["hook"],
                    "description": cand["description"],
                    "reason": cand["reason"],
                    "hashtags": cand["hashtags"],
                    "youtube_title": cand["youtube_title"],
                    "instagram_caption": cand["instagram_caption"],
                    "facebook_caption": cand["facebook_caption"],
                    "caption": cand["caption"],
                    "score": cand["score"],
                    "score_breakdown": cand["score_breakdown"],
                    "orig_start": cand["orig_start"],
                    "orig_end": cand["orig_end"],
                    "trim_start": cand["orig_start"],
                    "trim_end": cand["orig_end"],
                    "duration": render_res["duration"],
                    "aspect_ratio": clip_aspect_saved,
                    "layout": clip_layout_saved,
                    "quality": quality,
                    "crop_x": 0.5,
                    "crop_y": 0.5,
                    "crop_zoom": 1.0,
                    "silence_removed": render_res["silence_removed"],
                    "subtitle_style": sub_style,
                    "words": clip_words,
                }
            )

        db.update_project(
            project_id,
            status="completed",
            stage="completed",
            progress=100.0,
            stage_detail=f"Completed — {total_picked} clip{'s' if total_picked != 1 else ''} ready",
            warning=" | ".join(warnings)[:500],
            error="",
            error_code="",
        )
    except QuotaExhaustedError as exc:
        db.update_project(
            project_id,
            status="paused_quota",
            stage="paused_quota",
            stage_detail="Paused — daily Gemini quota reached (progress saved, auto-resumes on reset)",
            error=str(exc)[:500],
            error_code="quota_exhausted",
        )
        return
    except Exception as exc:
        msg = str(exc)
        if msg == "CANCELLED" or cancelled():
            db.update_project(
                project_id,
                status="cancelled",
                stage="cancelled",
                stage_detail="Cancelled by user",
                error="",
                error_code="cancelled",
            )
        else:
            error_code = "processing_error"
            clean_msg = msg
            if ":" in msg and msg.split(":", 1)[0].replace("_", "").isalpha() and len(msg.split(":", 1)[0]) < 26:
                error_code, clean_msg = msg.split(":", 1)
                clean_msg = clean_msg.strip()
            logger.exception("Pipeline failed for project %s: %s", project_id, msg)
            db.update_project(
                project_id,
                status="failed",
                stage="failed",
                stage_detail="Processing failed",
                error=clean_msg[:600],
                error_code=error_code.strip(),
            )
    finally:
        # Always delete temporary buffers regardless of success/failure/cancel
        _cleanup_temp(temp_dir)
        _clear_cancel_event(project_id)


def rerender_single_clip(clip_id: str, edits: dict[str, Any]) -> dict[str, Any]:
    clip = db.get_clip(clip_id, include_words=True)
    if not clip:
        raise KeyError("Clip not found")
    proj = db.get_project(clip["project_id"], include_transcript=True)
    if not proj:
        raise KeyError("Parent project not found")

    trim_start = float(edits.get("trim_start", clip["trim_start"]))
    trim_end = float(edits.get("trim_end", clip["trim_end"]))
    aspect_ratio = str(edits.get("aspect_ratio", clip["aspect_ratio"]))
    layout = str(edits.get("layout", clip["layout"]))
    quality = str(edits.get("quality", clip["quality"]))
    crop_x = float(edits.get("crop_x", clip["crop_x"]))
    crop_y = float(edits.get("crop_y", clip["crop_y"]))
    crop_zoom = float(edits.get("crop_zoom", clip["crop_zoom"]))
    silence_removal = bool(edits.get("silence_removed", clip["silence_removed"]))
    sub_style = dict(clip.get("subtitle_style") or {})
    if isinstance(edits.get("subtitle_style"), dict):
        sub_style.update(edits["subtitle_style"])

    all_words: list[dict[str, Any]] = []
    for seg in proj.get("transcript") or []:
        all_words.extend(seg.get("words") or [])
    if all_words:
        words = slice_words_for_clip(all_words, trim_start, trim_end)
    else:
        words = clip.get("words") or []

    app_settings = db.get_app_settings()
    use_gpu = bool(app_settings.get("use_gpu", True))

    proj_dir = PROJECTS_DIR / clip["project_id"]
    clips_dir = proj_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    out_file = Path(clip["file_path"]) if clip.get("file_path") else clips_dir / f"{clip['clip_index']:02d}_{clip_id}.mp4"
    out_thumb = out_file.with_suffix(".jpg")
    tmp_out = out_file.with_name(f".tmp_{out_file.name}")

    source_path = Path(proj["source_path"]) if proj.get("source_path") else None
    temp_seg_dir: Path | None = None
    try:
        if source_path and source_path.exists():
            render_source = source_path
            render_start = trim_start
            render_end = trim_end
        elif proj["source_type"] == "youtube" and proj.get("source_url"):
            # Stream ONLY the requested trimmed window from YouTube into a temp buffer, then delete!
            temp_seg_dir = proj_dir / "temp_edit"
            render_source = download_youtube_segment(
                url=proj["source_url"],
                start_sec=trim_start,
                end_sec=trim_end,
                out_dir=temp_seg_dir,
                file_stem="edit_seg",
                max_height=_parse_quality_height(quality),
            )
            seg_info = get_video_info(render_source)
            render_start = 0.0
            render_end = float(seg_info["duration"]) or max(1.0, trim_end - trim_start)
            # Rebase word timestamps onto the fetched segment timeline
            words = [
                {
                    "word": w["word"],
                    "start": round(max(0.0, float(w["start"]) - trim_start), 3),
                    "end": round(min(render_end, float(w["end"]) - trim_start), 3),
                }
                for w in words
            ]
        else:
            raise RuntimeError("Original video source is unavailable; cannot re-render clip.")

        info = get_video_info(render_source)
        render_res = render_clip(
            source_path=render_source,
            output_path=tmp_out,
            thumbnail_path=out_thumb,
            start_sec=render_start,
            end_sec=render_end,
            aspect_ratio=aspect_ratio,
            layout=layout,
            quality=quality,
            crop_x=crop_x,
            crop_y=crop_y,
            crop_zoom=crop_zoom,
            silence_removal=silence_removal,
            words=words,
            subtitle_style=sub_style,
            hook_text=str(edits.get("hook", clip.get("hook", ""))),
            use_gpu=use_gpu,
            video_info=info,
        )
        if out_file.exists():
            out_file.unlink(missing_ok=True)
        tmp_out.replace(out_file)
    finally:
        if temp_seg_dir is not None:
            _cleanup_temp(temp_seg_dir)
        tmp_out.unlink(missing_ok=True)

    # Store absolute timestamps on clip words for future edits
    stored_words = slice_words_for_clip(all_words, trim_start, trim_end) if all_words else (clip.get("words") or [])
    updated = db.update_clip(
        clip_id,
        file_path=str(out_file),
        thumbnail_path=render_res["thumbnail_path"],
        trim_start=trim_start,
        trim_end=trim_end,
        duration=render_res["duration"],
        aspect_ratio=aspect_ratio,
        layout=layout,
        quality=quality,
        crop_x=crop_x,
        crop_y=crop_y,
        crop_zoom=crop_zoom,
        silence_removed=render_res["silence_removed"],
        subtitle_style=sub_style,
        words=stored_words,
    )
    return updated  # type: ignore[return-value]


def generate_clips_from_moments(project_id: str, moments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Generate one or more clips directly from user-selected/adjusted AI Best Moment Timeline ranges
    WITHOUT re-analysing the full video with Gemini! Reuses stored transcript & streams only each range.
    """
    proj = db.get_project(project_id, include_transcript=True)
    if not proj:
        raise KeyError("Project not found")
    if not moments:
        raise ValueError("Select at least one moment to generate.")

    settings = proj.get("settings") or {}
    app_settings = db.get_app_settings()
    aspect_ratio = str(settings.get("aspect_ratio") or app_settings.get("default_aspect_ratio") or "9:16")
    layout = str(settings.get("layout") or app_settings.get("default_layout") or "smart_crop")
    quality = str(settings.get("quality") or app_settings.get("default_quality") or "1080p")
    silence_removal = bool(settings.get("silence_removal", app_settings.get("enable_silence_removal", False)))
    gaming_mode = bool(settings.get("gaming_mode", False))
    gaming_cfg = normalize_gaming_settings(settings.get("gaming_settings")) if gaming_mode else None
    use_gpu = bool(settings.get("use_gpu", app_settings.get("use_gpu", True)))
    sub_style = dict(app_settings.get("subtitle_style") or {})
    if "enable_subtitles" in settings:
        sub_style["enabled"] = bool(settings["enable_subtitles"])
    if isinstance(settings.get("subtitle_style"), dict):
        sub_style.update(settings["subtitle_style"])

    all_words: list[dict[str, Any]] = []
    for seg in proj.get("transcript") or []:
        all_words.extend(seg.get("words") or [])

    existing_clips = db.list_clips(project_id=project_id)
    next_idx = max((c["clip_index"] for c in existing_clips), default=0) + 1

    proj_dir = PROJECTS_DIR / project_id
    clips_dir = proj_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    temp_dir = proj_dir / "temp_moments"
    source_path = Path(proj["source_path"]) if proj.get("source_path") else None

    created: list[dict[str, Any]] = []
    try:
        for offset_i, m in enumerate(moments):
            seg_start = max(0.0, float(m.get("orig_start", 0.0)))
            seg_end = float(m.get("orig_end", seg_start + 30.0))
            if seg_end <= seg_start + 1.0:
                continue

            tmp_seg: Path | None = None
            try:
                if source_path and source_path.exists():
                    render_src = source_path
                    r_start = seg_start
                    r_end = seg_end
                    rel_words = slice_words_for_clip(all_words, seg_start, seg_end)
                elif proj["source_type"] == "youtube" and proj.get("source_url"):
                    tmp_seg = download_youtube_segment(
                        url=proj["source_url"],
                        start_sec=seg_start,
                        end_sec=seg_end,
                        out_dir=temp_dir,
                        file_stem=f"moment_{offset_i}",
                        max_height=_parse_quality_height(quality),
                    )
                    seg_info = get_video_info(tmp_seg)
                    render_src = tmp_seg
                    r_start = 0.0
                    r_end = float(seg_info["duration"]) or max(1.0, seg_end - seg_start)
                    rel_words = [
                        {
                            "word": w["word"],
                            "start": round(max(0.0, float(w["start"]) - seg_start), 3),
                            "end": round(min(r_end, float(w["end"]) - seg_start), 3),
                        }
                        for w in slice_words_for_clip(all_words, seg_start, seg_end)
                    ]
                else:
                    raise RuntimeError("Source video unavailable for moment generation.")

                info = get_video_info(render_src)
                clip_id = f"clip_{uuid.uuid4().hex[:10]}"
                idx = next_idx + offset_i
                out_file = clips_dir / f"{idx:02d}_{clip_id}.mp4"
                out_thumb = clips_dir / f"{idx:02d}_{clip_id}.jpg"

                facecam_box = None
                if gaming_mode and gaming_cfg:
                    manual_fc = resolve_manual_facecam_box(gaming_cfg, int(info["width"]), int(info["height"]))
                    facecam_box = manual_fc if manual_fc else (
                        detect_facecam_region(render_src, r_start, r_end)
                        if gaming_cfg.get("auto_detect_facecam", True)
                        else None
                    )

                if gaming_mode and facecam_box is not None:
                    rr = render_gaming_clip(
                        source_path=render_src,
                        output_path=out_file,
                        thumbnail_path=out_thumb,
                        start_sec=r_start,
                        end_sec=r_end,
                        facecam_box=facecam_box,
                        gaming_settings=gaming_cfg,
                        quality=quality,
                        silence_removal=silence_removal,
                        words=rel_words,
                        subtitle_style=sub_style,
                        hook_text=str(m.get("hook", "")),
                        use_gpu=use_gpu,
                        video_info=info,
                    )
                    clip_ar, clip_ly = "9:16", "smart_crop"
                else:
                    rr = render_clip(
                        source_path=render_src,
                        output_path=out_file,
                        thumbnail_path=out_thumb,
                        start_sec=r_start,
                        end_sec=r_end,
                        aspect_ratio=aspect_ratio,
                        layout=layout,
                        quality=quality,
                        silence_removal=silence_removal,
                        words=rel_words,
                        subtitle_style=sub_style,
                        hook_text=str(m.get("hook", "")),
                        use_gpu=use_gpu,
                        video_info=info,
                    )
                    clip_ar, clip_ly = aspect_ratio, layout

                stored_words = slice_words_for_clip(all_words, seg_start, seg_end)
                inserted = db.insert_clip(
                    {
                        "id": clip_id,
                        "project_id": project_id,
                        "clip_index": idx,
                        "file_path": rr["file_path"],
                        "thumbnail_path": rr["thumbnail_path"],
                        "title": str(m.get("title") or f"Clip {idx}").strip(),
                        "hook": str(m.get("hook") or "").strip(),
                        "description": str(m.get("description") or "").strip(),
                        "reason": str(m.get("reason") or "").strip(),
                        "hashtags": m.get("hashtags") or [],
                        "youtube_title": str(m.get("youtube_title") or m.get("title") or "").strip(),
                        "instagram_caption": str(m.get("instagram_caption") or m.get("caption") or "").strip(),
                        "facebook_caption": str(m.get("facebook_caption") or m.get("caption") or "").strip(),
                        "caption": str(m.get("caption") or "").strip(),
                        "score": int(m.get("score") or 0),
                        "score_breakdown": m.get("score_breakdown") or {},
                        "orig_start": seg_start,
                        "orig_end": seg_end,
                        "trim_start": seg_start,
                        "trim_end": seg_end,
                        "duration": rr["duration"],
                        "aspect_ratio": clip_ar,
                        "layout": clip_ly,
                        "quality": quality,
                        "silence_removed": rr["silence_removed"],
                        "subtitle_style": sub_style,
                        "words": stored_words,
                    }
                )
                created.append(inserted)
            finally:
                if tmp_seg is not None:
                    tmp_seg.unlink(missing_ok=True)
    finally:
        _cleanup_temp(temp_dir)
    return created
