from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from .config import DATA_DIR

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

AUTH_FILE = DATA_DIR / "youtube_auth.json"
DEFAULT_REDIRECT_URI = "http://127.0.0.1:8000/api/youtube/oauth/callback"

_state_lock = threading.Lock()
_pending_states: dict[str, tuple[float, str | None]] = {}


def get_redirect_uri() -> str:
    return os.getenv("YOUTUBE_REDIRECT_URI", "").strip() or DEFAULT_REDIRECT_URI


def _read_store() -> dict[str, Any]:
    if not AUTH_FILE.exists():
        return {}
    try:
        return json.loads(AUTH_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_store(data: dict[str, Any]) -> None:
    AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)
    AUTH_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _mask(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 12:
        return "*" * len(value)
    return f"{value[:8]}...{value[-6:]}"


def _client_config_from_store(store: dict[str, Any]) -> dict[str, Any] | None:
    cid = (store.get("client_id") or os.getenv("YOUTUBE_CLIENT_ID") or "").strip()
    csec = (store.get("client_secret") or os.getenv("YOUTUBE_CLIENT_SECRET") or "").strip()
    if not cid or not csec:
        return None
    redirect_uri = get_redirect_uri()
    return {
        "web": {
            "client_id": cid,
            "client_secret": csec,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [redirect_uri],
        }
    }


def save_oauth_client(
    client_id: str = "",
    client_secret: str = "",
    raw_json: str = "",
) -> dict[str, Any]:
    cid = (client_id or "").strip()
    csec = (client_secret or "").strip()

    if raw_json and raw_json.strip():
        try:
            parsed = json.loads(raw_json)
        except Exception as exc:
            raise ValueError(f"Invalid Google OAuth JSON: {exc}")
        block = parsed.get("web") or parsed.get("installed") or parsed
        cid = str(block.get("client_id") or "").strip()
        csec = str(block.get("client_secret") or "").strip()

    if not cid or not csec:
        raise ValueError("Both Client ID and Client Secret are required.")

    store = _read_store()
    store["client_id"] = cid
    store["client_secret"] = csec
    # If client changed, clear old token so user reconnects cleanly
    if store.get("token") and store.get("token_client_id") != cid:
        store.pop("token", None)
        store.pop("channel", None)
    _write_store(store)
    return get_auth_status()


def _load_credentials(store: dict[str, Any]) -> Any | None:
    token_data = store.get("token")
    if not token_data:
        return None
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    creds = Credentials.from_authorized_user_info(token_data, SCOPES)
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            store["token"] = json.loads(creds.to_json())
            _write_store(store)
        except Exception as exc:
            logger.warning("Failed to refresh YouTube OAuth token: %s", exc)
            return None
    return creds if (creds and creds.valid) else None


def get_auth_status() -> dict[str, Any]:
    store = _read_store()
    cfg = _client_config_from_store(store)
    cid = cfg["web"]["client_id"] if cfg else ""
    channel = store.get("channel") or {}
    creds = _load_credentials(store) if cfg else None
    return {
        "client_configured": bool(cfg),
        "client_id_preview": _mask(cid),
        "redirect_uri": get_redirect_uri(),
        "connected": bool(creds),
        "channel_title": channel.get("title", "") if creds else "",
        "channel_id": channel.get("id", "") if creds else "",
        "channel_thumbnail": channel.get("thumbnail", "") if creds else "",
    }


def build_auth_url(redirect_uri: str | None = None) -> str:
    store = _read_store()
    cfg = _client_config_from_store(store)
    if not cfg:
        raise ValueError(
            "YouTube OAuth Client ID and Secret are not configured yet. Save them in Settings first."
        )
    from google_auth_oauthlib.flow import Flow

    eff_redirect = (redirect_uri or get_redirect_uri()).strip()
    flow = Flow.from_client_config(cfg, scopes=SCOPES, redirect_uri=eff_redirect)
    state = secrets.token_urlsafe(24)
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        state=state,
    )
    with _state_lock:
        # Clean expired states (> 15 min)
        now = time.time()
        expired = [k for k, (ts, _cv) in _pending_states.items() if now - ts > 900]
        for k in expired:
            _pending_states.pop(k, None)
        _pending_states[state] = (now, getattr(flow, "code_verifier", None))
    store["last_redirect_uri"] = eff_redirect
    _write_store(store)
    return auth_url


def handle_oauth_callback(code: str, state: str) -> dict[str, Any]:
    with _state_lock:
        entry = _pending_states.pop(state, None)
    if entry is None or time.time() - entry[0] > 900:
        raise ValueError("Invalid or expired OAuth session. Please click Connect YouTube again.")
    _ts, code_verifier = entry

    store = _read_store()
    cfg = _client_config_from_store(store)
    if not cfg:
        raise ValueError("OAuth Client ID and Secret are missing.")

    from google_auth_oauthlib.flow import Flow
    from googleapiclient.discovery import build

    eff_redirect = store.get("last_redirect_uri") or get_redirect_uri()
    flow = Flow.from_client_config(cfg, scopes=SCOPES, redirect_uri=eff_redirect)
    if code_verifier:
        flow.code_verifier = code_verifier
    flow.fetch_token(code=code)
    creds = flow.credentials

    # Fetch connected YouTube channel metadata
    channel_info: dict[str, str] = {}
    try:
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        resp = yt.channels().list(part="snippet", mine=True).execute()
        items = resp.get("items") or []
        if items:
            ch = items[0]
            sn = ch.get("snippet") or {}
            thumbs = sn.get("thumbnails") or {}
            t_url = (thumbs.get("default") or thumbs.get("medium") or {}).get("url", "")
            channel_info = {
                "id": str(ch.get("id") or ""),
                "title": str(sn.get("title") or "YouTube Channel"),
                "thumbnail": str(t_url),
            }
    except Exception as exc:
        logger.warning("Connected YouTube but could not read channel snippet: %s", exc)
        channel_info = {"id": "", "title": "Connected YouTube Account", "thumbnail": ""}

    store["token"] = json.loads(creds.to_json())
    store["token_client_id"] = cfg["web"]["client_id"]
    store["channel"] = channel_info
    _write_store(store)
    return channel_info


def disconnect(clear_client: bool = False) -> dict[str, Any]:
    store = _read_store()
    store.pop("token", None)
    store.pop("token_client_id", None)
    store.pop("channel", None)
    if clear_client:
        store.pop("client_id", None)
        store.pop("client_secret", None)
    _write_store(store)
    return get_auth_status()


def _build_tags(hashtags: list[str] | None) -> list[str]:
    tags: list[str] = []
    total_len = 0
    seen: set[str] = set()
    for raw in hashtags or []:
        clean = re.sub(r"^#+", "", str(raw).strip())
        clean = re.sub(r"[^\w\s-]", "", clean).strip()
        if not clean:
            continue
        low = clean.lower()
        if low in seen:
            continue
        if total_len + len(clean) + 1 > 460:
            break
        seen.add(low)
        tags.append(clean)
        total_len += len(clean) + 1
    if "shorts" not in seen and total_len + 7 < 480:
        tags.append("shorts")
    return tags


def classify_youtube_upload_error(exc: Exception) -> tuple[str, str]:
    msg = str(exc)
    low = msg.lower()
    if "quotaexceeded" in low or "quota" in low:
        return (
            "quota_exceeded",
            "YouTube Data API daily quota exceeded (~6 uploads/day on free quota). Try again after midnight PT.",
        )
    if "uploadlimitexceeded" in low:
        return (
            "upload_limit_exceeded",
            "Your YouTube channel has reached its daily upload limit. Wait 24 hours and retry.",
        )
    if "invalid_grant" in low or "unauthorized" in low or "401" in low:
        return (
            "token_expired",
            "Your YouTube connection expired or was revoked. Open Settings and reconnect your channel.",
        )
    if "accessnotconfigured" in low or "has not been used" in low:
        return (
            "api_not_enabled",
            "Enable 'YouTube Data API v3' in your Google Cloud Console project, wait 1 minute, and retry.",
        )
    return ("youtube_api_error", f"YouTube upload failed: {msg[:280]}")


def upload_short_to_youtube(
    file_path: Path,
    title: str,
    description: str = "",
    hashtags: list[str] | None = None,
    privacy_status: str = "private",
    made_for_kids: bool = False,
    publish_at: str | None = None,
    progress_cb: Any | None = None,
    max_retries: int = 3,
) -> dict[str, Any]:
    if not file_path.exists():
        raise FileNotFoundError("Clip MP4 file not found on disk.")

    store = _read_store()
    cfg = _client_config_from_store(store)
    if not cfg:
        raise RuntimeError("not_configured: Save your Google OAuth Client ID & Secret in Settings first.")
    creds = _load_credentials(store)
    if not creds:
        raise RuntimeError("not_connected: Connect your YouTube channel in Settings before uploading.")

    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    clean_title = (title or "Viral Short").strip()
    if "#shorts" not in clean_title.lower() and len(clean_title) <= 91:
        clean_title = f"{clean_title} #Shorts"
    clean_title = clean_title[:100]

    tags_str = " ".join(t if t.startswith("#") else f"#{t}" for t in (hashtags or []))
    desc_parts = [p.strip() for p in [description or "", tags_str] if p.strip()]
    full_desc = "\n\n".join(desc_parts)
    if "#shorts" not in full_desc.lower():
        full_desc = (full_desc + "\n\n#Shorts").strip()
    full_desc = full_desc[:4900]

    priv = privacy_status.lower()
    if priv not in ("private", "unlisted", "public"):
        priv = "private"

    status_block: dict[str, Any] = {
        "privacyStatus": priv,
        "selfDeclaredMadeForKids": bool(made_for_kids),
    }
    clean_publish_at = (publish_at or "").strip()
    if clean_publish_at:
        # YouTube Data API v3 requires privacyStatus='private' when scheduling publishAt
        status_block["privacyStatus"] = "private"
        status_block["publishAt"] = clean_publish_at
        priv = "private"

    body = {
        "snippet": {
            "title": clean_title,
            "description": full_desc,
            "tags": _build_tags(hashtags),
            "categoryId": "22",
        },
        "status": status_block,
    }

    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
            media = MediaFileUpload(str(file_path), mimetype="video/mp4", chunksize=2 * 1024 * 1024, resumable=True)
            req = yt.videos().insert(part="snippet,status", body=body, media_body=media)

            response = None
            while response is None:
                status, response = req.next_chunk()
                if status and progress_cb:
                    progress_cb(min(99.0, float(status.progress()) * 100.0))

            if progress_cb:
                progress_cb(100.0)
            vid_id = str(response.get("id") or "")
            return {
                "ok": True,
                "video_id": vid_id,
                "title": clean_title,
                "privacy_status": priv,
                "publish_at": clean_publish_at,
                "url": f"https://www.youtube.com/shorts/{vid_id}",
                "studio_url": f"https://studio.youtube.com/video/{vid_id}/edit",
            }
        except Exception as exc:
            last_exc = exc
            code, msg = classify_youtube_upload_error(exc)
            # Never retry permanent quota/auth/config errors
            if code in ("quota_exceeded", "upload_limit_exceeded", "token_expired", "api_not_enabled"):
                raise RuntimeError(f"{code}: {msg}") from exc
            if attempt < max_retries - 1:
                wait_s = 2 ** (attempt + 1)
                logger.warning("YouTube upload transient error (attempt %d/%d): %s — retrying in %ds", attempt + 1, max_retries, exc, wait_s)
                time.sleep(wait_s)
                continue
            raise RuntimeError(f"{code}: {msg}") from exc

    if last_exc:
        code, msg = classify_youtube_upload_error(last_exc)
        raise RuntimeError(f"{code}: {msg}") from last_exc
    raise RuntimeError("youtube_api_error: Upload did not complete.")
