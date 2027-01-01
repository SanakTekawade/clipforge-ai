from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field

from .config import (
    DEFAULT_GEMINI_MODEL,
    LEGACY_MODEL_PREFIXES,
    RECOMMENDED_MODELS,
    get_gemini_api_key,
    get_gemini_model,
)

logger = logging.getLogger(__name__)

DEFAULT_FOCUS_PROMPT = (
    "Find the most engaging and potentially viral moments in this video. "
    "Focus on surprising celebrity revelations, emotional reactions, controversial opinions, "
    "personal secrets, relationships, wealth, business success and funny moments. "
    "Select clips with a powerful opening hook, complete context and a satisfying ending. "
    "Prioritize moments suitable for YouTube Shorts, Instagram Reels and Facebook Reels."
)

DEFAULT_GAMING_FOCUS_PROMPT = (
    "GAMING FACECAM MODE — Analyze BOTH the gameplay visuals AND the streamer's webcam reaction + audio intensity. "
    "Do NOT pick moments from dialogue alone. Prioritize moments where exciting gameplay and strong streamer reactions happen together: "
    "supercar crashes, explosions, fights, police chases, intense missions, close calls, epic wins and hilarious fails, "
    "sudden shock, loud laughter, screaming, hype, disbelief, rage, or unexpected plot twists. "
    "Support Hindi, English, and Hinglish speech naturally. Start on a high-energy hook, preserve the full action and streamer reaction, "
    "and end on a satisfying payoff without cutting mid-sentence or mid-action."
)


class ScoreBreakdown(BaseModel):
    opening_hook: int = Field(description="0-20 score for strong opening hook in the first 1-3 seconds")
    gameplay_action: int = Field(description="0-15 score for exciting action, crashes, wins, or visual spectacle")
    streamer_reaction: int = Field(description="0-15 score for facial expression, laughter, shock, or excitement")
    audio_engagement: int = Field(description="0-10 score for voice intensity, energy, and impactful sound events")
    story_completeness: int = Field(description="0-15 score for standalone context and satisfying ending")
    entertainment_value: int = Field(description="0-15 score for humor, surprise, drama, or shareability")
    retention_potential: int = Field(description="0-10 score for pacing, minimal dead air, and rewatchability")


class ClipCandidate(BaseModel):
    start: str = Field(description="Start timestamp as MM:SS or HH:MM:SS")
    end: str = Field(description="End timestamp as MM:SS or HH:MM:SS")
    title: str = Field(description="Catchy, accurate clip title grounded in what actually happens")
    hook: str = Field(description="Exact opening hook line from the start of the clip")
    description: str = Field(description="Short 1-2 sentence accurate summary of the clip")
    reason: str = Field(description="Why this moment has viral engagement potential")
    hashtags: list[str] = Field(description="4 to 8 relevant hashtags without spaces, e.g. #podcast")
    youtube_title: str = Field(description="Optimized YouTube Shorts title under 90 chars")
    instagram_caption: str = Field(description="Ready-to-post Instagram Reels caption with hashtags")
    facebook_caption: str = Field(description="Ready-to-post Facebook Reels caption with hashtags")
    caption: str = Field(description="Short punchy universal caption with 3-5 hashtags")
    score: int = Field(description="Strict viral potential score from 0 to 100")
    action_intensity: int = Field(default=50, description="0-100 gameplay/visual action intensity")
    reaction_intensity: int = Field(default=50, description="0-100 streamer/speaker emotional reaction intensity")
    audio_intensity: int = Field(default=50, description="0-100 voice loudness, laughter, or sound effect intensity")
    score_breakdown: ScoreBreakdown


class ClipAnalysisResponse(BaseModel):
    clips: list[ClipCandidate] = Field(
        description="Best standalone non-overlapping clips found. Return fewer or empty if weak."
    )


def classify_gemini_error(exc: Exception) -> tuple[str, str]:
    msg = str(exc)
    low = msg.lower()
    if any(k in low for k in ("api_key_invalid", "invalid api key", "api key not valid", "401", "unauthenticated")):
        return (
            "invalid_api_key",
            "Invalid Gemini API key. Check GEMINI_API_KEY in .env or Settings, and generate a valid key at https://aistudio.google.com/apikey",
        )
    if any(k in low for k in ("quota", "resource_exhausted", "429", "rate limit", "too many requests")):
        return (
            "quota_exceeded",
            "Gemini API quota exceeded or rate limit hit. Wait a moment, switch to gemini-3.5-flash-lite in Settings, or check billing.",
        )
    if any(k in low for k in ("not found", "404", "unsupported model", "does not exist", "deprecated")):
        return (
            "model_unavailable",
            f"The configured Gemini model is unavailable or not supported for this request: {msg[:240]}",
        )
    if any(k in low for k in ("unsupported", "invalid argument", "mime", "codec", "file state failed")):
        return (
            "unsupported_video",
            f"Gemini could not process this video format: {msg[:240]}",
        )
    if any(k in low for k in ("timeout", "timed out", "connection", "network", "dns", "ssl")):
        return (
            "network_error",
            f"Network timeout contacting Gemini API: {msg[:240]}",
        )
    return ("gemini_error", f"Gemini API error: {msg[:300]}")


def parse_timestamp(stamp: str) -> float:
    clean = str(stamp or "0").strip()
    m = re.match(r"^(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)$", clean)
    if m:
        h = int(m.group(1) or 0)
        mins = int(m.group(2))
        sec = float(m.group(3))
        return h * 3600 + mins * 60 + sec
    if clean.replace(".", "", 1).isdigit():
        return float(clean)
    total = 0.0
    for part in clean.split(":"):
        part_num = re.sub(r"[^\d.]", "", part)
        if part_num:
            total = total * 60 + float(part_num)
    return total


def verify_api_key_and_model(api_key: str | None = None, model_name: str | None = None) -> dict[str, Any]:
    key = (api_key or "").strip() or get_gemini_api_key()
    target_model = (model_name or "").strip() or get_gemini_model()

    if not key:
        return {
            "ok": False,
            "error_code": "missing_api_key",
            "message": "GEMINI_API_KEY is not configured. Add it in Settings or your .env file.",
            "model": target_model,
            "model_available": False,
            "available_models": [],
        }

    try:
        from google import genai

        client = genai.Client(api_key=key)
        all_names: list[str] = []
        for m in client.models.list():
            name = str(getattr(m, "name", "") or "")
            if name.startswith("models/"):
                name = name[len("models/") :]
            if not name or "gemini" not in name.lower():
                continue
            skip = ("embedding", "tts", "image", "lyria", "genie", "transcribe", "aqa", "decision", "omni")
            if any(s in name.lower() for s in skip):
                continue
            if name not in all_names:
                all_names.append(name)

        preferred = [m for m in RECOMMENDED_MODELS if m in all_names]
        others = [
            m
            for m in sorted(all_names)
            if m not in preferred and not any(m.startswith(p) for p in LEGACY_MODEL_PREFIXES)
        ]
        available_models = preferred + others
        model_available = target_model in all_names or target_model in available_models
        suggested = preferred[0] if preferred else (available_models[0] if available_models else DEFAULT_GEMINI_MODEL)

        return {
            "ok": True,
            "model": target_model,
            "model_available": model_available,
            "suggested_model": suggested if not model_available else target_model,
            "available_models": available_models[:30],
            "message": (
                f"Connected to Gemini API. Model '{target_model}' is available."
                if model_available
                else f"Connected to Gemini API, but model '{target_model}' was not found. Suggested: '{suggested}'."
            ),
        }
    except Exception as exc:
        code, msg = classify_gemini_error(exc)
        return {
            "ok": False,
            "error_code": code,
            "message": msg,
            "model": target_model,
            "model_available": False,
            "available_models": [],
        }


def _fmt_len(seconds: float) -> str:
    s = max(0, int(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{sec:02d}" if h > 0 else f"{m:02d}:{sec:02d}"


def _build_viral_prompt(
    total_length: float,
    min_dur: int,
    max_dur: int,
    max_clips: int,
    focus_prompt: str,
    transcript_snippet: str = "",
    is_video_part: bool = False,
) -> str:
    focus = (focus_prompt or "").strip() or DEFAULT_FOCUS_PROMPT
    len_str = _fmt_len(total_length)
    scope = (
        f"this video segment (length {len_str}, timestamps 00:00 to {len_str})"
        if is_video_part
        else f"this full video transcript (total length {len_str})"
    )
    transcript_block = (
        f"\n\nTIMESTAMPED TRANSCRIPT:\n{transcript_snippet}"
        if transcript_snippet.strip()
        else ""
    )

    return f"""You are a fast, sharp short-form viral video editor for YouTube Shorts, Instagram Reels, and Facebook Reels.
Analyze {scope} and pick UP TO {max_clips} of the strongest standalone viral moments.

PRIORITY FOCUS:
{focus}

RULES:
- Each clip MUST be {min_dur}–{max_dur} seconds long.
- Start on a powerful opening hook (first 1-3 seconds, no dead intro/filler), keep complete context and reaction, and end on a satisfying punchline or conclusion.
- Clips must NOT overlap or repeat the same event.
- Do NOT invent quotes, facts, or numbers not present in the content.
- Score strictly 0–100 as the EXACT sum of:
  opening_hook (0-20) + gameplay_action (0-15) + streamer_reaction (0-15) + audio_engagement (0-10) + story_completeness (0-15) + entertainment_value (0-15) + retention_potential (0-10).
- Estimate action_intensity, reaction_intensity, and audio_intensity (each 0-100) for the highlight timeline.
- Return a varied set of moments (including medium/lower-scoring runner-ups if asked for many clips so the highlight timeline is informative), but rank honestly and strictly.
- Write all text in the video's primary spoken language with 4-8 relevant #hashtags.{transcript_block}

Return valid JSON matching the schema."""


def _call_generate_content(
    client: Any,
    model: str,
    contents: Any,
    cancel_check: Callable[[], bool] | None = None,
) -> list[dict[str, Any]]:
    from google.genai import types

    last_err: Exception | None = None
    for attempt in range(2):
        if cancel_check and cancel_check():
            raise RuntimeError("CANCELLED")
        try:
            resp = client.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ClipAnalysisResponse,
                    temperature=0.4,
                ),
            )
            raw_text = (resp.text or "").strip()
            if not raw_text:
                raise RuntimeError("Empty response from Gemini model.")
            parsed = json.loads(raw_text)
            if isinstance(parsed, dict):
                clips_raw = parsed.get("clips", [])
            elif isinstance(parsed, list):
                clips_raw = parsed
            else:
                clips_raw = []
            return clips_raw if isinstance(clips_raw, list) else []
        except RuntimeError as exc:
            if str(exc) == "CANCELLED":
                raise
            last_err = exc
        except Exception as exc:
            last_err = exc
            code, _ = classify_gemini_error(exc)
            if code in ("invalid_api_key", "model_unavailable", "unsupported_video", "quota_exceeded"):
                raise
            if attempt == 0:
                logger.warning("Gemini call failed (%s); retrying once in 3s...", exc)
                for _ in range(3):
                    if cancel_check and cancel_check():
                        raise RuntimeError("CANCELLED")
                    time.sleep(1)

    if last_err:
        raise last_err
    return []


def analyze_youtube_url_direct(
    youtube_url: str,
    total_length: float,
    min_dur: int,
    max_dur: int,
    max_clips: int,
    focus_prompt: str,
    transcript_snippet: str = "",
    model_name: str | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> list[dict[str, Any]]:
    """
    Analyze a public/authorized YouTube URL DIRECTLY inside Gemini without downloading
    or storing the full-length video on the user's computer!
    """
    from google import genai
    from google.genai import types

    api_key = get_gemini_api_key()
    if not api_key:
        raise RuntimeError("MISSING_API_KEY: GEMINI_API_KEY is not configured in .env.")

    model = model_name or get_gemini_model()
    client = genai.Client(api_key=api_key, http_options={"timeout": 120_000})
    prompt = _build_viral_prompt(
        total_length=total_length,
        min_dur=min_dur,
        max_dur=max_dur,
        max_clips=max_clips,
        focus_prompt=focus_prompt,
        transcript_snippet=transcript_snippet,
        is_video_part=False,
    )
    contents = [
        types.Part.from_uri(file_uri=youtube_url, mime_type="video/mp4"),
        prompt,
    ]
    return _call_generate_content(client, model, contents, cancel_check=cancel_check)


def analyze_transcript_fast(
    transcript_text: str,
    total_length: float,
    min_dur: int,
    max_dur: int,
    max_clips: int,
    focus_prompt: str,
    model_name: str | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> list[dict[str, Any]]:
    """Single-shot ultra-fast viral clip detection from timestamped transcript (typically 3-10 seconds)."""
    from google import genai

    api_key = get_gemini_api_key()
    if not api_key:
        raise RuntimeError("MISSING_API_KEY: GEMINI_API_KEY is not configured in .env.")

    model = model_name or get_gemini_model()
    client = genai.Client(api_key=api_key, http_options={"timeout": 60_000})
    prompt = _build_viral_prompt(
        total_length=total_length,
        min_dur=min_dur,
        max_dur=max_dur,
        max_clips=max_clips,
        focus_prompt=focus_prompt,
        transcript_snippet=transcript_text,
        is_video_part=False,
    )
    return _call_generate_content(client, model, prompt, cancel_check=cancel_check)


def analyze_video_chunk(
    chunk_path: Path,
    chunk_length: float,
    min_dur: int,
    max_dur: int,
    max_clips: int,
    focus_prompt: str,
    transcript_snippet: str = "",
    model_name: str | None = None,
    cancel_check: Callable[[], bool] | None = None,
    status_cb: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """Multimodal video+audio clip detection for silent videos or Deep Visual+Audio mode."""
    from google import genai

    api_key = get_gemini_api_key()
    if not api_key:
        raise RuntimeError("MISSING_API_KEY: GEMINI_API_KEY is not configured in .env.")

    model = model_name or get_gemini_model()
    client = genai.Client(api_key=api_key, http_options={"timeout": 90_000})
    prompt = _build_viral_prompt(
        total_length=chunk_length,
        min_dur=min_dur,
        max_dur=max_dur,
        max_clips=max_clips,
        focus_prompt=focus_prompt,
        transcript_snippet=transcript_snippet,
        is_video_part=True,
    )

    if status_cb:
        mb = chunk_path.stat().st_size / (1024 * 1024)
        status_cb(f"Uploading {mb:.1f} MB proxy video to Gemini...")
    uploaded = client.files.upload(file=str(chunk_path))
    try:
        t0 = time.time()
        while True:
            if cancel_check and cancel_check():
                raise RuntimeError("CANCELLED")
            state_name = getattr(getattr(uploaded, "state", None), "name", None) or str(getattr(uploaded, "state", ""))
            if state_name == "ACTIVE":
                break
            if state_name == "FAILED":
                raise RuntimeError("Gemini Files API failed while processing this video segment.")
            elapsed = int(time.time() - t0)
            if status_cb:
                status_cb(f"Gemini processing video stream ({elapsed}s)...")
            if elapsed > 120:
                raise RuntimeError("timeout: Timed out waiting for Gemini Files API to finish processing video.")
            time.sleep(2.5)
            uploaded = client.files.get(name=uploaded.name)

        if status_cb:
            status_cb(f"Gemini ({model}) finding viral moments...")
        return _call_generate_content(client, model, [uploaded, prompt], cancel_check=cancel_check)
    finally:
        try:
            client.files.delete(name=uploaded.name)
        except Exception:
            pass


def deduplicate_and_rank(
    candidates: list[dict[str, Any]],
    max_clips: int,
    overlap_ratio: float = 0.25,
) -> list[dict[str, Any]]:
    """Sort candidates by score desc and drop duplicate / heavily overlapping windows."""
    normalized: list[dict[str, Any]] = []
    for c in candidates:
        bd = c.get("score_breakdown") or {}
        if isinstance(bd, dict) and all(
            k in bd
            for k in (
                "opening_hook",
                "gameplay_action",
                "streamer_reaction",
                "audio_engagement",
                "story_completeness",
                "entertainment_value",
                "retention_potential",
            )
        ):
            computed = (
                max(0, min(20, int(bd["opening_hook"])))
                + max(0, min(15, int(bd["gameplay_action"])))
                + max(0, min(15, int(bd["streamer_reaction"])))
                + max(0, min(10, int(bd["audio_engagement"])))
                + max(0, min(15, int(bd["story_completeness"])))
                + max(0, min(15, int(bd["entertainment_value"])))
                + max(0, min(10, int(bd["retention_potential"])))
            )
            c = {**c, "score": computed}
        elif isinstance(bd, dict) and all(
            k in bd for k in ("hook_strength", "emotion_surprise", "standalone_clarity", "payoff")
        ):
            computed = (
                max(0, min(30, int(bd["hook_strength"])))
                + max(0, min(25, int(bd["emotion_surprise"])))
                + max(0, min(25, int(bd["standalone_clarity"])))
                + max(0, min(20, int(bd["payoff"])))
            )
            c = {**c, "score": computed}
        else:
            c = {**c, "score": max(0, min(100, int(c.get("score", 0))))}
        normalized.append(c)

    picked: list[dict[str, Any]] = []
    for c in sorted(normalized, key=lambda x: (-x["score"], x["orig_start"])):
        c_start = float(c["orig_start"])
        c_end = float(c["orig_end"])
        c_len = max(0.1, c_end - c_start)
        overlaps = False
        for p in picked:
            p_start = float(p["orig_start"])
            p_end = float(p["orig_end"])
            p_len = max(0.1, p_end - p_start)
            inter = min(c_end, p_end) - max(c_start, p_start)
            if inter > 0 and inter >= overlap_ratio * min(c_len, p_len):
                overlaps = True
                break
        if not overlaps:
            picked.append(c)
        if len(picked) >= max_clips:
            break
    return picked
