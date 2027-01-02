from __future__ import annotations

import logging
import random
import threading
import time
from typing import Any, Callable

from . import database as db

logger = logging.getLogger(__name__)


class QuotaExhaustedError(RuntimeError):
    """Raised when Gemini daily quota is exhausted and job should pause & resume later."""


class GeminiRequestQueue:
    """
    Thread-safe rate-limited queue for Gemini API requests:
      - Paces requests to avoid burst 429 errors.
      - Exponential backoff + jitter on 429, 503, and transient errors.
      - Tracks usage, retries, cache hits, and daily quota pauses in SQLite.
      - Detects daily quota exhaustion and signals jobs to pause cleanly.
    """

    def __init__(self, min_interval_sec: float = 1.2) -> None:
        self._lock = threading.Lock()
        self._min_interval = min_interval_sec
        self._last_call_ts = 0.0
        self._active_calls = 0
        self._waiting_calls = 0

    def _is_daily_quota_error(self, msg: str) -> bool:
        low = msg.lower()
        return any(
            k in low
            for k in (
                "per day",
                "perday",
                "daily quota",
                "quota exceeded for metric",
                "generate_content_free_tier_requests",
                "limit: 0",
            )
        )

    def _is_retryable_error(self, msg: str) -> bool:
        low = msg.lower()
        return any(
            k in low
            for k in (
                "429",
                "503",
                "500",
                "502",
                "504",
                "resource_exhausted",
                "unavailable",
                "overloaded",
                "rate limit",
                "too many requests",
                "timeout",
                "timed out",
                "connection reset",
                "temporarily",
            )
        )

    def execute(
        self,
        fn: Callable[[], Any],
        max_retries: int = 5,
        base_delay: float = 2.0,
        cancel_check: Callable[[], bool] | None = None,
        status_cb: Callable[[str], None] | None = None,
    ) -> Any:
        # Check if we are currently inside a daily quota cooldown window
        state = db.get_api_usage()
        paused_until = float(state.get("paused_until") or 0.0)
        if paused_until > time.time():
            mins = max(1, int((paused_until - time.time()) / 60))
            raise QuotaExhaustedError(
                f"Daily Gemini quota cooldown active — auto-resume in ~{mins} min."
            )

        with self._lock:
            self._waiting_calls += 1

        try:
            for attempt in range(max_retries + 1):
                if cancel_check and cancel_check():
                    raise RuntimeError("CANCELLED")

                # Rate-limit pacing across all concurrent threads
                with self._lock:
                    now = time.time()
                    wait_pace = self._min_interval - (now - self._last_call_ts)
                    if wait_pace > 0:
                        time.sleep(wait_pace)
                    self._last_call_ts = time.time()
                    self._waiting_calls = max(0, self._waiting_calls - 1)
                    self._active_calls += 1

                try:
                    db.increment_api_usage(requests=1)
                    result = fn()
                    # Clear stale quota pause on success
                    if paused_until > 0:
                        db.set_api_quota_pause(0.0, "")
                    return result
                except Exception as exc:
                    msg = str(exc)
                    low = msg.lower()
                    if msg == "CANCELLED":
                        raise

                    if "429" in low or "resource_exhausted" in low or "rate limit" in low:
                        db.increment_api_usage(errors_429=1, last_error=msg[:240])
                    elif "503" in low or "unavailable" in low or "overloaded" in low:
                        db.increment_api_usage(errors_503=1, last_error=msg[:240])

                    if self._is_daily_quota_error(msg):
                        # Pause for 1 hour cooldown and let scheduler/user resume cleanly
                        resume_ts = time.time() + 3600
                        db.set_api_quota_pause(resume_ts, msg[:300])
                        raise QuotaExhaustedError(
                            "Gemini daily API quota reached. Progress is saved and processing is paused — it will auto-resume when quota resets."
                        ) from exc

                    if attempt < max_retries and self._is_retryable_error(msg):
                        delay = min(60.0, base_delay * (2 ** attempt)) + random.uniform(0.2, 1.5)
                        logger.warning(
                            "Gemini transient error (attempt %d/%d): %s — backing off %.1fs",
                            attempt + 1,
                            max_retries,
                            msg[:160],
                            delay,
                        )
                        if status_cb:
                            status_cb(
                                f"API busy (retry {attempt + 1}/{max_retries}) — waiting {int(round(delay))}s..."
                            )
                        db.increment_api_usage(retries=1)
                        slept = 0.0
                        while slept < delay:
                            if cancel_check and cancel_check():
                                raise RuntimeError("CANCELLED")
                            chunk = min(0.5, delay - slept)
                            time.sleep(chunk)
                            slept += chunk
                        with self._lock:
                            self._waiting_calls += 1
                        continue
                    raise
                finally:
                    with self._lock:
                        self._active_calls = max(0, self._active_calls - 1)
        finally:
            with self._lock:
                if self._waiting_calls > 0 and attempt_cleanup_needed(self):
                    self._waiting_calls = max(0, self._waiting_calls)

    def snapshot(self) -> dict[str, Any]:
        usage = db.get_api_usage()
        now = time.time()
        paused_until = float(usage.get("paused_until") or 0.0)
        is_paused = paused_until > now
        with self._lock:
            active = self._active_calls
            waiting = self._waiting_calls
        return {
            **usage,
            "active_calls": active,
            "waiting_calls": waiting,
            "is_paused": is_paused,
            "resume_in_seconds": int(paused_until - now) if is_paused else 0,
        }


def attempt_cleanup_needed(_q: GeminiRequestQueue) -> bool:
    return False


gemini_queue = GeminiRequestQueue(min_interval_sec=1.2)
