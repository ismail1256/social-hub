"""OAuth URL builders + token exchange for YouTube (Google), TikTok, Instagram (Meta Graph).

Each platform returns (authorize_url, callback_path) so the frontend can redirect
the user, and the callback endpoint stores the tokens.
"""
import os
import hashlib
import base64
import secrets
import httpx
from urllib.parse import quote as _q

_TIKTOK_PKCE: dict[str, str] = {}

def _get_google_creds():
    return (
        os.getenv("GOOGLE_CLIENT_ID", ""),
        os.getenv("GOOGLE_CLIENT_SECRET", "")
    )

def _get_tiktok_creds():
    return (
        os.getenv("TIKTOK_CLIENT_KEY", ""),
        os.getenv("TIKTOK_CLIENT_SECRET", "")
    )

def _get_ig_creds():
    return (
        os.getenv("INSTAGRAM_CLIENT_ID", ""),
        os.getenv("INSTAGRAM_CLIENT_SECRET", "")
    )

BASE_URL = os.getenv("SOCIAL_HUB_BASE_URL", "http://localhost:8000")


# ---------------------------------------------------------------------------
# YouTube (Google OAuth - Drive + YouTube Data API scopes)
# ---------------------------------------------------------------------------
def youtube_authorize_url(state: str) -> str:
    client_id, _ = _get_google_creds()
    scope = (
        "https://www.googleapis.com/auth/youtube "
        "https://www.googleapis.com/auth/youtube.upload "
        "https://www.googleapis.com/auth/youtube.force-ssl "
        "https://www.googleapis.com/auth/userinfo.email"
    )
    return (
        "https://accounts.google.com/o/oauth2/v2/auth?"
        f"client_id={_q(client_id, safe='')}"
        f"&redirect_uri={_q(_cb('youtube'), safe='')}"
        f"&response_type=code&scope={_q(scope, safe='')}"
        f"&state={_q(state, safe='')}&access_type=offline&prompt=consent"
    )


def exchange_youtube_code(code: str) -> dict:
    """code -> access + refresh tokens (YouTube API token lives 1 hour, refresh is long-lived)."""
    client_id, client_secret = _get_google_creds()
    import requests
    resp = requests.post(
        "https://oauth2.googleapis.com/token",
        json={
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": _cb("youtube"),
        },
        timeout=30,
    )
    resp.raise_for_status()
    d = resp.json()
    return {
        "access_token": d["access_token"],
        "refresh_token": d.get("refresh_token"),
        "expires_in": d.get("expires_in"),
    }


# ---------------------------------------------------------------------------
# TikTok (Login Kit v2)
# ---------------------------------------------------------------------------
def tiktok_authorize_url(state: str) -> str:
    client_key, _ = _get_tiktok_creds()
    verifier = secrets.token_urlsafe(48)
    _TIKTOK_PKCE[state] = verifier
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    scope = _q("user.info.basic,video.publish", safe="")
    return (
        "https://www.tiktok.com/v2/auth/authorize/?"
        f"client_key={_q(client_key, safe='')}"
        f"&redirect_uri={_q(_cb('tiktok'), safe='')}"
        f"&response_type=code&scope={scope}&state={_q(state, safe='')}"
        f"&code_challenge={_q(challenge, safe='')}&code_challenge_method=S256"
    )


def exchange_tiktok_code(code: str, state: str = "state") -> dict:
    client_key, client_secret = _get_tiktok_creds()
    payload = {
        "client_key": client_key,
        "client_secret": client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": _cb("tiktok"),
    }
    verifier = _TIKTOK_PKCE.pop(state, None)
    if verifier:
        payload["code_verifier"] = verifier
    resp = httpx.post(
        "https://open.tiktokapis.com/v2/oauth/token/",
        data=payload,
        timeout=30,
    )
    resp.raise_for_status()
    d = resp.json().get("data", {})
    return {
        "access_token": d.get("access_token"),
        "open_id": d.get("open_id"),
        "refresh_token": d.get("refresh_token"),
        "expires_in": d.get("expires_in"),
    }


# ---------------------------------------------------------------------------
# Instagram (Meta Graph API)
# ---------------------------------------------------------------------------
def instagram_authorize_url(state: str) -> str:
    client_id, _ = _get_ig_creds()
    scope = _q(
        "instagram_content_publish instagram_business_basic instagram_manage_comments",
        safe="")
    return (
        "https://www.instagram.com/api/v1/oauth/authorize/?"
        f"client_id={_q(client_id, safe='')}"
        f"&redirect_uri={_q(_cb('instagram'), safe='')}"
        f"&response_type=code&scope={scope}&state={_q(state, safe='')}"
    )


def exchange_instagram_code(code: str) -> dict:
    client_id, client_secret = _get_ig_creds()
    resp = httpx.post(
        "https://api.instagram.com/oauth/access_token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "authorization_code",
            "redirect_uri": _cb("instagram"),
            "code": code,
        },
        timeout=30,
    )
    resp.raise_for_status()
    d = resp.json()
    return {
        "access_token": d.get("access_token"),
        "user_id": d.get("user_id"),
        "expires_in": d.get("expires_in"),
    }


def _cb(platform: str) -> str:
    base = os.getenv("SOCIAL_HUB_BASE_URL", "http://localhost:8000")
    return f"{base}/api/accounts/callback/{platform}"
