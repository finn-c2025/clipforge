from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

from ..config import TIKTOK_REDIRECT_URI, TOKENS_DIR

CONFIG_PATH = TOKENS_DIR / "tiktok_config.json"
TOKEN_PATH = TOKENS_DIR / "tiktok_token.json"
STATE_PATH = TOKENS_DIR / "tiktok_oauth_state.json"

TIKTOK_AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TIKTOK_TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
TIKTOK_USER_INFO_URL = "https://open.tiktokapis.com/v2/user/info/"
TIKTOK_INBOX_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
TIKTOK_DIRECT_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/video/init/"
TIKTOK_PUBLISH_STATUS_URL = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"


def save_config(client_key: str, client_secret: str) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(
        json.dumps({"client_key": client_key.strip(), "client_secret": client_secret.strip()}, indent=2),
        encoding="utf-8",
    )


def _load_config() -> dict[str, str] | None:
    if not CONFIG_PATH.is_file():
        return None
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def _load_token() -> dict[str, Any] | None:
    if not TOKEN_PATH.is_file():
        return None
    tok = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
    if time.time() >= float(tok.get("expires_at", 0)) - 60:
        refreshed = _refresh_token(tok.get("refresh_token"))
        if refreshed:
            return refreshed
        return None
    return tok


def _refresh_token(refresh_token: str | None) -> dict[str, Any] | None:
    cfg = _load_config()
    if not cfg or not refresh_token:
        return None
    resp = httpx.post(
        TIKTOK_TOKEN_URL,
        data={
            "client_key": cfg["client_key"],
            "client_secret": cfg["client_secret"],
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=20.0,
    )
    if resp.status_code != 200:
        return None
    data = resp.json()
    if "access_token" not in data:
        return None
    data["expires_at"] = time.time() + int(data.get("expires_in", 86400))
    TOKEN_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def get_auth_url() -> str:
    cfg = _load_config()
    if not cfg:
        raise FileNotFoundError("Save your TikTok Client Key and Client Secret first.")
    state = secrets.token_urlsafe(16)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()

    STATE_PATH.write_text(json.dumps({"state": state, "verifier": verifier}), encoding="utf-8")
    params = {
        "client_key": cfg["client_key"],
        "scope": "user.info.basic,video.upload,video.publish",
        "response_type": "code",
        "redirect_uri": TIKTOK_REDIRECT_URI,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{TIKTOK_AUTH_URL}?{urllib.parse.urlencode(params)}"


def handle_oauth_callback(code: str, state: str | None = None) -> dict[str, Any]:
    cfg = _load_config()
    if not cfg:
        raise FileNotFoundError("Missing TikTok app credentials")
    stored = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.is_file() else {}
    if state and stored.get("state") and state != stored.get("state"):
        raise ValueError("TikTok OAuth state mismatch")

    payload = {
        "client_key": cfg["client_key"],
        "client_secret": cfg["client_secret"],
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": TIKTOK_REDIRECT_URI,
    }
    if stored.get("verifier"):
        payload["code_verifier"] = stored["verifier"]

    resp = httpx.post(
        TIKTOK_TOKEN_URL,
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=20.0,
    )
    resp.raise_for_status()
    data = resp.json()
    if "access_token" not in data:
        raise RuntimeError(f"TikTok token exchange failed: {data}")
    data["expires_at"] = time.time() + int(data.get("expires_in", 86400))
    TOKEN_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    STATE_PATH.unlink(missing_ok=True)
    return get_status()


def disconnect() -> None:
    TOKEN_PATH.unlink(missing_ok=True)


def get_status() -> dict[str, Any]:
    cfg = _load_config()
    tok = _load_token()
    display_name = None
    if tok:
        try:
            r = httpx.get(
                TIKTOK_USER_INFO_URL,
                params={"fields": "display_name"},
                headers={"Authorization": f"Bearer {tok['access_token']}"},
                timeout=10.0,
            )
            if r.status_code == 200:
                display_name = r.json().get("data", {}).get("user", {}).get("display_name")
        except Exception:
            pass
    return {
        "configured": cfg is not None,
        "connected": tok is not None,
        "display_name": display_name,
        "redirect_uri": TIKTOK_REDIRECT_URI,
    }


def _upload_chunks(upload_url: str, video_path: Path, chunk_size: int) -> None:
    size = video_path.stat().st_size
    with video_path.open("rb") as f:
        offset = 0
        while offset < size:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            end = offset + len(chunk) - 1
            headers = {
                "Content-Type": "video/mp4",
                "Content-Length": str(len(chunk)),
                "Content-Range": f"bytes {offset}-{end}/{size}",
            }
            resp = httpx.put(upload_url, content=chunk, headers=headers, timeout=120.0)
            if resp.status_code not in (200, 201, 206):
                raise RuntimeError(f"TikTok chunk upload failed ({resp.status_code}): {resp.text}")
            offset += len(chunk)


def _poll_status(access_token: str, publish_id: str) -> dict[str, Any]:
    for _ in range(10):
        time.sleep(2.0)
        resp = httpx.post(
            TIKTOK_PUBLISH_STATUS_URL,
            json={"publish_id": publish_id},
            headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
            timeout=15.0,
        )
        if resp.status_code != 200:
            continue
        data = resp.json().get("data", {})
        status = data.get("status")
        if status in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX", "FAILED"):
            return data
    return {"status": "PROCESSING"}


def upload_video(
    video_path: Path,
    mode: str = "inbox_draft",
    title: str = "",
    privacy_level: str = "SELF_ONLY",
) -> dict[str, Any]:
    if not video_path.is_file():
        raise FileNotFoundError(f"Rendered video not found: {video_path}")
    tok = _load_token()
    if not tok:
        raise RuntimeError("TikTok account is not connected. Connect via OAuth first.")

    size = video_path.stat().st_size
    chunk_size = min(size, 10 * 1024 * 1024)
    total_chunks = max(1, (size + chunk_size - 1) // chunk_size)

    source_info = {
        "source": "FILE_UPLOAD",
        "video_size": size,
        "chunk_size": chunk_size,
        "total_chunk_count": total_chunks,
    }

    if mode == "direct_post":
        endpoint = TIKTOK_DIRECT_INIT_URL
        body = {
            "post_info": {
                "title": title[:150] or "Stream Highlight",
                "privacy_level": privacy_level,
                "disable_duet": False,
                "disable_comment": False,
                "disable_stitch": False,
            },
            "source_info": source_info,
        }
    else:
        endpoint = TIKTOK_INBOX_INIT_URL
        body = {"source_info": source_info}

    resp = httpx.post(
        endpoint,
        json=body,
        headers={
            "Authorization": f"Bearer {tok['access_token']}",
            "Content-Type": "application/json; charset=UTF-8",
        },
        timeout=20.0,
    )
    resp.raise_for_status()
    payload = resp.json()
    err = payload.get("error", {})
    if err.get("code") and err.get("code") != "ok":
        raise RuntimeError(f"TikTok init error: {err}")

    data = payload.get("data", {})
    publish_id = data["publish_id"]
    upload_url = data["upload_url"]

    _upload_chunks(upload_url, video_path, chunk_size)
    final_state = _poll_status(tok["access_token"], publish_id)
    return {
        "platform": "tiktok",
        "mode": mode,
        "publish_id": publish_id,
        "status": final_state.get("status", "UPLOADED"),
    }
