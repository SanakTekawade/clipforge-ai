from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Callable

from .config import detect_hardware

logger = logging.getLogger(__name__)

_model_lock = threading.Lock()
_cached_model: Any = None
_cached_key: tuple[str, str] | None = None


def _get_whisper_model(model_size: str = "base", use_gpu: bool = True) -> tuple[Any, str]:
    global _cached_model, _cached_key

    hw = detect_hardware()
    device = "cuda" if (use_gpu and hw.get("whisper_cuda_available")) else "cpu"
    key = (model_size, device)

    with _model_lock:
        if _cached_model is not None and _cached_key == key:
            return _cached_model, device

        from faster_whisper import WhisperModel

        if device == "cuda":
            try:
                model = WhisperModel(model_size, device="cuda", compute_type="int8_float16")
                _cached_model = model
                _cached_key = key
                logger.info("Loaded Faster-Whisper '%s' on CUDA (int8_float16)", model_size)
                return model, "cuda"
            except Exception as exc:
                logger.warning("CUDA Whisper init failed (%s); falling back to CPU int8", exc)
                device = "cpu"
                key = (model_size, "cpu")
                if _cached_model is not None and _cached_key == key:
                    return _cached_model, "cpu"

        model = WhisperModel(model_size, device="cpu", compute_type="int8", cpu_threads=6)
        _cached_model = model
        _cached_key = key
        logger.info("Loaded Faster-Whisper '%s' on CPU (int8)", model_size)
        return model, "cpu"


def _load_wav_float32(audio_path: Path) -> Any:
    """Load 16 kHz mono PCM WAV directly via stdlib wave + numpy (bypasses PyAV version bugs)."""
    import wave

    import numpy as np

    with wave.open(str(audio_path), "rb") as wf:
        if wf.getnchannels() == 1 and wf.getsampwidth() == 2 and wf.getframerate() == 16000:
            raw = wf.readframes(wf.getnframes())
            return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    # Fallback to string path only if non-standard WAV
    return str(audio_path)


def transcribe_audio(
    audio_path: Path,
    model_size: str = "base",
    use_gpu: bool = True,
    progress_cb: Callable[[float, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """
    Transcribe audio locally using Faster-Whisper with word-level timestamps.
    Returns {"language": str, "duration": float, "device": str, "segments": [...], "words": [...]}.
    """
    model, device = _get_whisper_model(model_size=model_size, use_gpu=use_gpu)
    audio_input = _load_wav_float32(audio_path)

    def _run_transcribe(m: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str, float]:
        segments_gen, info = m.transcribe(
            audio_input,
            beam_size=1,
            word_timestamps=True,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
        )
        total_dur = float(getattr(info, "duration", 0.0) or 0.0)
        lang = str(getattr(info, "language", "en") or "en")

        segments: list[dict[str, Any]] = []
        words: list[dict[str, Any]] = []

        for seg in segments_gen:
            if cancel_check and cancel_check():
                raise RuntimeError("CANCELLED")
            seg_text = (seg.text or "").strip()
            seg_words: list[dict[str, Any]] = []
            for w in getattr(seg, "words", None) or []:
                w_text = (w.word or "").strip()
                if not w_text:
                    continue
                wd = {
                    "word": w_text,
                    "start": round(float(w.start), 3),
                    "end": round(float(w.end), 3),
                }
                seg_words.append(wd)
                words.append(wd)

            segments.append(
                {
                    "start": round(float(seg.start), 3),
                    "end": round(float(seg.end), 3),
                    "text": seg_text,
                    "words": seg_words,
                }
            )
            if progress_cb and total_dur > 0:
                pct = min(1.0, float(seg.end) / total_dur)
                progress_cb(pct, f"Transcribed {int(seg.end)}s / {int(total_dur)}s ({device.upper()})")

        return segments, words, lang, total_dur

    try:
        segments, words, lang, dur = _run_transcribe(model)
        return {
            "language": lang,
            "duration": dur,
            "device": device,
            "model": model_size,
            "segments": segments,
            "words": words,
        }
    except RuntimeError as exc:
        if str(exc) == "CANCELLED":
            raise
        if device == "cuda":
            logger.warning("CUDA transcription failed (%s); retrying on CPU", exc)
            cpu_model, _ = _get_whisper_model(model_size=model_size, use_gpu=False)
            segments, words, lang, dur = _run_transcribe(cpu_model)
            return {
                "language": lang,
                "duration": dur,
                "device": "cpu",
                "model": model_size,
                "segments": segments,
                "words": words,
            }
        raise


def format_transcript_range(
    segments: list[dict[str, Any]],
    start_sec: float,
    end_sec: float,
    max_chars: int = 18000,
) -> str:
    lines: list[str] = []
    total = 0
    for seg in segments:
        ss = float(seg.get("start", 0))
        se = float(seg.get("end", 0))
        if se < start_sec or ss > end_sec:
            continue
        rel = max(0.0, ss - start_sec)
        mm, sec = int(rel // 60), int(rel % 60)
        line = f"[{mm:02d}:{sec:02d}] {str(seg.get('text', '')).strip()}"
        if total + len(line) > max_chars:
            lines.append("... (transcript truncated for context window)")
            break
        lines.append(line)
        total += len(line) + 1
    return "\n".join(lines)


def slice_words_for_clip(
    words: list[dict[str, Any]],
    start_sec: float,
    end_sec: float,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for w in words:
        ws = float(w.get("start", 0))
        we = float(w.get("end", 0))
        if we <= start_sec or ws >= end_sec:
            continue
        out.append(
            {
                "word": str(w.get("word", "")),
                "start": round(max(start_sec, ws), 3),
                "end": round(min(end_sec, we), 3),
            }
        )
    return out
