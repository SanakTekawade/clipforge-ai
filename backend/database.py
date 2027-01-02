from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

from .config import DB_PATH

_local = threading.local()
_init_lock = threading.Lock()
_initialized = False


def _now() -> float:
    return time.time()


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(str(DB_PATH), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        _local.conn = conn
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def init_db() -> None:
    global _initialized
    with _init_lock:
        if _initialized:
            return
        with get_conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT 'Untitled Video',
                    source_type TEXT NOT NULL,
                    source_url TEXT NOT NULL DEFAULT '',
                    source_hash TEXT NOT NULL DEFAULT '',
                    source_path TEXT NOT NULL DEFAULT '',
                    thumbnail_path TEXT NOT NULL DEFAULT '',
                    duration REAL NOT NULL DEFAULT 0,
                    width INTEGER NOT NULL DEFAULT 0,
                    height INTEGER NOT NULL DEFAULT 0,
                    fps REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'queued',
                    stage TEXT NOT NULL DEFAULT 'validating',
                    stage_detail TEXT NOT NULL DEFAULT '',
                    progress REAL NOT NULL DEFAULT 0,
                    warning TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    error_code TEXT NOT NULL DEFAULT '',
                    settings_json TEXT NOT NULL DEFAULT '{}',
                    transcript_json TEXT NOT NULL DEFAULT '[]',
                    candidates_json TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS clips (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    clip_index INTEGER NOT NULL,
                    file_path TEXT NOT NULL DEFAULT '',
                    thumbnail_path TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    hook TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    reason TEXT NOT NULL DEFAULT '',
                    hashtags_json TEXT NOT NULL DEFAULT '[]',
                    youtube_title TEXT NOT NULL DEFAULT '',
                    instagram_caption TEXT NOT NULL DEFAULT '',
                    facebook_caption TEXT NOT NULL DEFAULT '',
                    caption TEXT NOT NULL DEFAULT '',
                    score INTEGER NOT NULL DEFAULT 0,
                    score_breakdown_json TEXT NOT NULL DEFAULT '{}',
                    orig_start REAL NOT NULL DEFAULT 0,
                    orig_end REAL NOT NULL DEFAULT 0,
                    trim_start REAL NOT NULL DEFAULT 0,
                    trim_end REAL NOT NULL DEFAULT 0,
                    duration REAL NOT NULL DEFAULT 0,
                    aspect_ratio TEXT NOT NULL DEFAULT '9:16',
                    layout TEXT NOT NULL DEFAULT 'smart_crop',
                    quality TEXT NOT NULL DEFAULT '1080p',
                    crop_x REAL NOT NULL DEFAULT 0.5,
                    crop_y REAL NOT NULL DEFAULT 0.5,
                    crop_zoom REAL NOT NULL DEFAULT 1.0,
                    silence_removed INTEGER NOT NULL DEFAULT 0,
                    subtitle_style_json TEXT NOT NULL DEFAULT '{}',
                    words_json TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_clips_project_id ON clips(project_id);
                CREATE INDEX IF NOT EXISTS idx_clips_score ON clips(score DESC);

                CREATE TABLE IF NOT EXISTS analysis_cache (
                    cache_key TEXT PRIMARY KEY,
                    source_hash TEXT NOT NULL,
                    model TEXT NOT NULL,
                    transcript_json TEXT NOT NULL DEFAULT '[]',
                    candidates_json TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS api_usage (
                    date_key TEXT PRIMARY KEY,
                    requests INTEGER NOT NULL DEFAULT 0,
                    cache_hits INTEGER NOT NULL DEFAULT 0,
                    errors_429 INTEGER NOT NULL DEFAULT 0,
                    errors_503 INTEGER NOT NULL DEFAULT 0,
                    retries INTEGER NOT NULL DEFAULT 0,
                    paused_until REAL NOT NULL DEFAULT 0,
                    last_error TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS youtube_uploads (
                    id TEXT PRIMARY KEY,
                    clip_id TEXT NOT NULL,
                    project_id TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    video_id TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    privacy_status TEXT NOT NULL DEFAULT 'private',
                    publish_at TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'queued',
                    progress REAL NOT NULL DEFAULT 0,
                    error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                """
            )
            # Safe backward-compatible migration for existing databases
            try:
                conn.execute("ALTER TABLE projects ADD COLUMN candidates_json TEXT NOT NULL DEFAULT '[]'")
            except sqlite3.OperationalError:
                pass
            for col_sql in (
                "ALTER TABLE clips ADD COLUMN published_youtube_id TEXT NOT NULL DEFAULT ''",
                "ALTER TABLE clips ADD COLUMN published_youtube_url TEXT NOT NULL DEFAULT ''",
            ):
                try:
                    conn.execute(col_sql)
                except sqlite3.OperationalError:
                    pass
            # Mark any orphaned processing jobs from a previous crash as failed
            conn.execute(
                """
                UPDATE projects
                SET status='failed',
                    stage='failed',
                    error='Server restarted before processing completed. Click Retry to resume.',
                    error_code='interrupted',
                    updated_at=?
                WHERE status IN ('queued', 'processing')
                """,
                (_now(),),
            )
        _initialized = True


def _row_to_project(row: sqlite3.Row | None, include_transcript: bool = False, include_candidates: bool = False) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    d["settings"] = json.loads(d.pop("settings_json") or "{}")
    transcript_raw = d.pop("transcript_json") or "[]"
    candidates_raw = d.pop("candidates_json", "[]") or "[]"
    if include_transcript:
        d["transcript"] = json.loads(transcript_raw)
    else:
        d["has_transcript"] = len(transcript_raw) > 2
    if include_candidates:
        d["candidates"] = json.loads(candidates_raw)
    else:
        d["candidate_count"] = len(json.loads(candidates_raw)) if len(candidates_raw) > 2 else 0
    return d


def _row_to_clip(row: sqlite3.Row | None, include_words: bool = False) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    d["hashtags"] = json.loads(d.pop("hashtags_json") or "[]")
    d["score_breakdown"] = json.loads(d.pop("score_breakdown_json") or "{}")
    d["subtitle_style"] = json.loads(d.pop("subtitle_style_json") or "{}")
    d["silence_removed"] = bool(d.get("silence_removed", 0))
    words_raw = d.pop("words_json") or "[]"
    if include_words:
        d["words"] = json.loads(words_raw)
    else:
        d["word_count"] = len(json.loads(words_raw)) if words_raw != "[]" else 0
    if d.get("file_path"):
        fname = d["file_path"].replace("\\", "/").split("/")[-1]
        d["video_url"] = f"/api/media/clips/{d['project_id']}/{fname}"
        d["download_url"] = f"/api/media/clips/{d['project_id']}/{fname}?download=1"
    else:
        d["video_url"] = ""
        d["download_url"] = ""
    if d.get("thumbnail_path"):
        tfname = d["thumbnail_path"].replace("\\", "/").split("/")[-1]
        d["thumbnail_url"] = f"/api/media/clips/{d['project_id']}/{tfname}"
    else:
        d["thumbnail_url"] = ""
    return d


def create_project(
    project_id: str,
    title: str,
    source_type: str,
    source_url: str,
    source_hash: str,
    source_path: str,
    settings: dict[str, Any],
) -> dict[str, Any]:
    now = _now()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO projects (
                id, title, source_type, source_url, source_hash, source_path,
                status, stage, stage_detail, progress, settings_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'queued', 'validating', 'Queued for processing', 0, ?, ?, ?)
            """,
            (
                project_id,
                title,
                source_type,
                source_url,
                source_hash,
                source_path,
                json.dumps(settings),
                now,
                now,
            ),
        )
    return get_project(project_id)  # type: ignore[return-value]


def update_project(project_id: str, **fields: Any) -> None:
    if not fields:
        return
    mapped: dict[str, Any] = {}
    for k, v in fields.items():
        if k == "settings":
            mapped["settings_json"] = json.dumps(v)
        elif k == "transcript":
            mapped["transcript_json"] = json.dumps(v)
        elif k == "candidates":
            mapped["candidates_json"] = json.dumps(v)
        else:
            mapped[k] = v
    mapped["updated_at"] = _now()
    cols = ", ".join(f"{k}=?" for k in mapped)
    vals = list(mapped.values()) + [project_id]
    with get_conn() as conn:
        conn.execute(f"UPDATE projects SET {cols} WHERE id=?", vals)


def get_project(
    project_id: str,
    include_transcript: bool = False,
    include_candidates: bool = False,
) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    proj = _row_to_project(row, include_transcript=include_transcript, include_candidates=include_candidates)
    if proj:
        if proj.get("thumbnail_path"):
            tfname = proj["thumbnail_path"].replace("\\", "/").split("/")[-1]
            proj["thumbnail_url"] = f"/api/media/projects/{proj['id']}/{tfname}"
        else:
            proj["thumbnail_url"] = ""
        clips = list_clips(project_id=project_id, sort_by="score_desc")
        proj["clip_count"] = len(clips)
        proj["top_score"] = max((c["score"] for c in clips), default=0)
    return proj


def list_projects() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall()
        counts = {
            r["project_id"]: (r["cnt"], r["top_score"] or 0)
            for r in conn.execute(
                "SELECT project_id, COUNT(*) as cnt, MAX(score) as top_score FROM clips GROUP BY project_id"
            ).fetchall()
        }
    out = []
    for row in rows:
        p = _row_to_project(row, include_transcript=False)
        if not p:
            continue
        if p.get("thumbnail_path"):
            tfname = p["thumbnail_path"].replace("\\", "/").split("/")[-1]
            p["thumbnail_url"] = f"/api/media/projects/{p['id']}/{tfname}"
        else:
            p["thumbnail_url"] = ""
        cnt, top = counts.get(p["id"], (0, 0))
        p["clip_count"] = cnt
        p["top_score"] = top
        out.append(p)
    return out


def delete_project(project_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
        return cur.rowcount > 0


def insert_clip(data: dict[str, Any]) -> dict[str, Any]:
    now = _now()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO clips (
                id, project_id, clip_index, file_path, thumbnail_path,
                title, hook, description, reason, hashtags_json,
                youtube_title, instagram_caption, facebook_caption, caption,
                score, score_breakdown_json,
                orig_start, orig_end, trim_start, trim_end, duration,
                aspect_ratio, layout, quality, crop_x, crop_y, crop_zoom,
                silence_removed, subtitle_style_json, words_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["id"],
                data["project_id"],
                data["clip_index"],
                data.get("file_path", ""),
                data.get("thumbnail_path", ""),
                data.get("title", ""),
                data.get("hook", ""),
                data.get("description", ""),
                data.get("reason", ""),
                json.dumps(data.get("hashtags", [])),
                data.get("youtube_title", ""),
                data.get("instagram_caption", ""),
                data.get("facebook_caption", ""),
                data.get("caption", ""),
                int(data.get("score", 0)),
                json.dumps(data.get("score_breakdown", {})),
                float(data.get("orig_start", 0)),
                float(data.get("orig_end", 0)),
                float(data.get("trim_start", data.get("orig_start", 0))),
                float(data.get("trim_end", data.get("orig_end", 0))),
                float(data.get("duration", 0)),
                data.get("aspect_ratio", "9:16"),
                data.get("layout", "smart_crop"),
                data.get("quality", "1080p"),
                float(data.get("crop_x", 0.5)),
                float(data.get("crop_y", 0.5)),
                float(data.get("crop_zoom", 1.0)),
                1 if data.get("silence_removed") else 0,
                json.dumps(data.get("subtitle_style", {})),
                json.dumps(data.get("words", [])),
                now,
                now,
            ),
        )
    return get_clip(data["id"])  # type: ignore[return-value]


def get_clip(clip_id: str, include_words: bool = False) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
    return _row_to_clip(row, include_words=include_words)


def update_clip(clip_id: str, **fields: Any) -> dict[str, Any] | None:
    if not fields:
        return get_clip(clip_id, include_words=True)
    mapped: dict[str, Any] = {}
    for k, v in fields.items():
        if k == "hashtags":
            mapped["hashtags_json"] = json.dumps(v)
        elif k == "score_breakdown":
            mapped["score_breakdown_json"] = json.dumps(v)
        elif k == "subtitle_style":
            mapped["subtitle_style_json"] = json.dumps(v)
        elif k == "words":
            mapped["words_json"] = json.dumps(v)
        elif k == "silence_removed":
            mapped["silence_removed"] = 1 if v else 0
        else:
            mapped[k] = v
    mapped["updated_at"] = _now()
    cols = ", ".join(f"{k}=?" for k in mapped)
    vals = list(mapped.values()) + [clip_id]
    with get_conn() as conn:
        conn.execute(f"UPDATE clips SET {cols} WHERE id=?", vals)
    return get_clip(clip_id, include_words=True)


def list_clips(
    project_id: str | None = None,
    search: str = "",
    min_score: int = 0,
    sort_by: str = "score_desc",
) -> list[dict[str, Any]]:
    where = ["score >= ?"]
    params: list[Any] = [int(min_score)]
    if project_id:
        where.append("project_id = ?")
        params.append(project_id)
    if search.strip():
        q = f"%{search.strip()}%"
        where.append("(title LIKE ? OR hook LIKE ? OR description LIKE ? OR caption LIKE ? OR hashtags_json LIKE ?)")
        params.extend([q, q, q, q, q])

    order_map = {
        "score_desc": "score DESC, created_at DESC",
        "score_asc": "score ASC, created_at DESC",
        "newest": "created_at DESC",
        "duration_desc": "duration DESC",
        "timeline": "orig_start ASC",
    }
    order_sql = order_map.get(sort_by, "score DESC, created_at DESC")
    sql = f"SELECT * FROM clips WHERE {' AND '.join(where)} ORDER BY {order_sql}"
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [c for c in (_row_to_clip(r) for r in rows) if c is not None]


def delete_clip(clip_id: str) -> dict[str, Any] | None:
    clip = get_clip(clip_id)
    if not clip:
        return None
    with get_conn() as conn:
        conn.execute("DELETE FROM clips WHERE id=?", (clip_id,))
    return clip


def delete_project_clips(project_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM clips WHERE project_id=?", (project_id,))


def get_cached_analysis(cache_key: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM analysis_cache WHERE cache_key=?", (cache_key,)
        ).fetchone()
    if not row:
        return None
    return {
        "cache_key": row["cache_key"],
        "source_hash": row["source_hash"],
        "model": row["model"],
        "transcript": json.loads(row["transcript_json"] or "[]"),
        "candidates": json.loads(row["candidates_json"] or "[]"),
        "created_at": row["created_at"],
    }


def save_cached_analysis(
    cache_key: str,
    source_hash: str,
    model: str,
    transcript: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO analysis_cache (cache_key, source_hash, model, transcript_json, candidates_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                transcript_json=excluded.transcript_json,
                candidates_json=excluded.candidates_json,
                created_at=excluded.created_at
            """,
            (cache_key, source_hash, model, json.dumps(transcript), json.dumps(candidates), _now()),
        )


def get_cached_transcript(source_hash: str) -> list[dict[str, Any]] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT transcript_json FROM analysis_cache WHERE source_hash=? AND LENGTH(transcript_json) > 10 ORDER BY created_at DESC LIMIT 1",
            (source_hash,),
        ).fetchone()
    if row:
        return json.loads(row["transcript_json"])
    return None


def get_app_settings() -> dict[str, Any]:
    defaults = {
        "whisper_model": "base",
        "default_quality": "1080p",
        "default_aspect_ratio": "9:16",
        "default_layout": "smart_crop",
        "render_preset": "balanced",  # fast | balanced | quality
        "use_gpu": True,
        "enable_subtitles": True,
        "enable_silence_removal": False,
        "cache_enabled": True,
        "subtitle_style": {
            "enabled": True,
            "font": "Arial Black",
            "font_size": 58,
            "primary_color": "#FFFFFF",
            "highlight_color": "#A855F7",
            "outline_color": "#000000",
            "bg_box": False,
            "uppercase": True,
            "position": "auto",
            "position_pct": 76,
            "words_per_line": 3,
            "highlight_keywords": True,
        },
    }
    with get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
    for r in rows:
        try:
            defaults[r["key"]] = json.loads(r["value"])
        except Exception:
            defaults[r["key"]] = r["value"]
    return defaults


def save_app_settings(updates: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        for k, v in updates.items():
            conn.execute(
                """
                INSERT INTO app_settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (k, json.dumps(v)),
            )
    return get_app_settings()


def _today_key() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def get_api_usage() -> dict[str, Any]:
    dk = _today_key()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM api_usage WHERE date_key=?", (dk,)).fetchone()
    if not row:
        return {
            "date_key": dk,
            "requests": 0,
            "cache_hits": 0,
            "errors_429": 0,
            "errors_503": 0,
            "retries": 0,
            "paused_until": 0.0,
            "last_error": "",
        }
    return dict(row)


def increment_api_usage(
    requests: int = 0,
    cache_hits: int = 0,
    errors_429: int = 0,
    errors_503: int = 0,
    retries: int = 0,
    last_error: str = "",
) -> None:
    dk = _today_key()
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO api_usage (date_key) VALUES (?)", (dk,))
        if last_error:
            conn.execute(
                """
                UPDATE api_usage
                SET requests = requests + ?,
                    cache_hits = cache_hits + ?,
                    errors_429 = errors_429 + ?,
                    errors_503 = errors_503 + ?,
                    retries = retries + ?,
                    last_error = ?
                WHERE date_key = ?
                """,
                (requests, cache_hits, errors_429, errors_503, retries, last_error, dk),
            )
        else:
            conn.execute(
                """
                UPDATE api_usage
                SET requests = requests + ?,
                    cache_hits = cache_hits + ?,
                    errors_429 = errors_429 + ?,
                    errors_503 = errors_503 + ?,
                    retries = retries + ?
                WHERE date_key = ?
                """,
                (requests, cache_hits, errors_429, errors_503, retries, dk),
            )


def set_api_quota_pause(paused_until: float, last_error: str = "") -> None:
    dk = _today_key()
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO api_usage (date_key) VALUES (?)", (dk,))
        conn.execute(
            "UPDATE api_usage SET paused_until=?, last_error=? WHERE date_key=?",
            (float(paused_until), last_error, dk),
        )


def list_paused_quota_projects() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM projects WHERE status='paused_quota' ORDER BY created_at ASC"
        ).fetchall()
    return [p for p in (_row_to_project(r) for r in rows) if p is not None]


def create_youtube_upload(record: dict[str, Any]) -> dict[str, Any]:
    now = _now()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO youtube_uploads (
                id, clip_id, project_id, title, video_id, url,
                privacy_status, publish_at, status, progress, error, created_at, updated_at
            ) VALUES (?, ?, ?, ?, '', '', ?, ?, ?, ?, '', ?, ?)
            """,
            (
                record["id"],
                record["clip_id"],
                record.get("project_id", ""),
                record.get("title", ""),
                record.get("privacy_status", "private"),
                record.get("publish_at", ""),
                record.get("status", "queued"),
                float(record.get("progress", 0)),
                now,
                now,
            ),
        )
    return get_youtube_upload(record["id"])  # type: ignore[return-value]


def update_youtube_upload(upload_id: str, **fields: Any) -> dict[str, Any] | None:
    if not fields:
        return get_youtube_upload(upload_id)
    fields["updated_at"] = _now()
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [upload_id]
    with get_conn() as conn:
        conn.execute(f"UPDATE youtube_uploads SET {cols} WHERE id=?", vals)
    return get_youtube_upload(upload_id)


def get_youtube_upload(upload_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM youtube_uploads WHERE id=?", (upload_id,)).fetchone()
    return dict(row) if row else None


def list_youtube_uploads(limit: int = 50) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM youtube_uploads ORDER BY created_at DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
    return [dict(r) for r in rows]


def has_completed_youtube_upload(clip_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM youtube_uploads WHERE clip_id=? AND status='completed' AND video_id!='' ORDER BY updated_at DESC LIMIT 1",
            (clip_id,),
        ).fetchone()
    return dict(row) if row else None
