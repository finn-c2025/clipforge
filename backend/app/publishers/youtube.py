from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from ..config import TOKENS_DIR, YOUTUBE_REDIRECT_URI
from ..storage import get_youtube_quota, increment_youtube_quota

YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

SECRETS_PATH = TOKENS_DIR / "youtube_client_secrets.json"
TOKEN_PATH = TOKENS_DIR / "youtube_token.json"
STATE_PATH = TOKENS_DIR / "youtube_oauth_state.json"

# Allow http://localhost redirect during local OAuth testing
os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")


def save_client_secrets(raw_bytes: bytes) -> None:
    parsed = json.loads(raw_bytes.decode("utf-8"))
    if "installed" not in parsed and "web" not in parsed:
        raise ValueError("Invalid Google OAuth client_secrets.json: missing 'installed' or 'web' key")
    SECRETS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SECRETS_PATH.write_text(json.dumps(parsed, indent=2), encoding="utf-8")


def _load_credentials() -> Credentials | None:
    if not TOKEN_PATH.is_file():
        return None
    creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), YOUTUBE_SCOPES)
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
        except Exception:
            return None
    if creds and creds.valid:
        return creds
    return None


def get_auth_url() -> str:
    if not SECRETS_PATH.is_file():
        raise FileNotFoundError("Upload your Google Cloud client_secrets.json first.")
    flow = Flow.from_client_secrets_file(
        str(SECRETS_PATH),
        scopes=YOUTUBE_SCOPES,
        redirect_uri=YOUTUBE_REDIRECT_URI,
    )
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    STATE_PATH.write_text(json.dumps({"state": state, "code_verifier": flow.code_verifier}), encoding="utf-8")
    return auth_url


def handle_oauth_callback(code: str, state: str | None = None) -> dict[str, Any]:
    if not SECRETS_PATH.is_file():
        raise FileNotFoundError("Missing YouTube client_secrets.json")
    stored = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.is_file() else {}
    flow = Flow.from_client_secrets_file(
        str(SECRETS_PATH),
        scopes=YOUTUBE_SCOPES,
        state=state or stored.get("state"),
        redirect_uri=YOUTUBE_REDIRECT_URI,
    )
    if stored.get("code_verifier"):
        flow.code_verifier = stored["code_verifier"]
    flow.fetch_token(code=code)
    creds = flow.credentials
    TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    if STATE_PATH.is_file():
        STATE_PATH.unlink(missing_ok=True)
    return get_status()


def disconnect() -> None:
    TOKEN_PATH.unlink(missing_ok=True)


def get_status() -> dict[str, Any]:
    quota = get_youtube_quota()
    remaining_units = max(0, quota["limit"] - quota["used"])
    creds = _load_credentials()
    channel_title = None
    connected = False

    if creds is not None:
        connected = True
        try:
            yt = build("youtube", "v3", credentials=creds)
            resp = yt.channels().list(part="snippet", mine=True).execute()
            items = resp.get("items", [])
            if items:
                channel_title = items[0]["snippet"]["title"]
        except Exception:
            pass

    return {
        "configured": SECRETS_PATH.is_file(),
        "connected": connected,
        "channel_title": channel_title,
        "daily_quota_used": quota["used"],
        "daily_quota_limit": quota["limit"],
        "remaining_uploads": remaining_units // 1600,
        "redirect_uri": YOUTUBE_REDIRECT_URI,
    }


def upload_short(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    privacy_status: str = "private",
    publish_at: str | None = None,
) -> dict[str, Any]:
    if not video_path.is_file():
        raise FileNotFoundError(f"Rendered video not found: {video_path}")
    creds = _load_credentials()
    if creds is None:
        raise RuntimeError("YouTube account is not connected. Connect via OAuth first.")

    safe_title = title.strip() or "Stream Highlight"
    if "#Shorts" not in safe_title and "#shorts" not in safe_title:
        if len(safe_title) <= 92:
            safe_title = f"{safe_title} #Shorts"

    safe_desc = description.strip()
    if "#Shorts" not in safe_desc and "#shorts" not in safe_desc:
        safe_desc = f"{safe_desc}\n\n#Shorts".strip()

    clean_tags = [t.lstrip("#").strip() for t in tags if t.strip()][:15]
    if "Shorts" not in clean_tags:
        clean_tags.insert(0, "Shorts")

    yt = build("youtube", "v3", credentials=creds)
    status_obj: dict[str, Any] = {
        "privacyStatus": "private" if publish_at else privacy_status,
        "selfDeclaredMadeForKids": False,
    }
    if publish_at:
        status_obj["publishAt"] = publish_at

    body = {
        "snippet": {
            "title": safe_title[:100],
            "description": safe_desc[:5000],
            "tags": clean_tags,
            "categoryId": "20",  # Gaming
        },
        "status": status_obj,
    }
    media = MediaFileUpload(str(video_path), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    increment_youtube_quota(1600)
    video_id = response["id"]
    return {
        "platform": "youtube",
        "video_id": video_id,
        "url": f"https://youtube.com/shorts/{video_id}",
        "privacy_status": status_obj["privacyStatus"],
        "publish_at": publish_at,
    }
