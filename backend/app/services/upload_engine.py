"""Multi-platform upload engine.

Takes a local video file + pre-generated AI content and fans it out to
every connected platform in parallel. Progress is recorded on the VideoJob.

Platforms supported:
  - YouTube   (google-api-python-client, upload in resumable chunks)
  - TikTok    (TikTok Open Platform Video API)
  - Instagram (Meta Graph API - media container + publish)

NOTE: TikTok & Instagram require the app to be in Production / approved.
In development they raise informative errors so the pipeline still works
on YouTube and reports the others as failed with the reason.
"""
import json
import os
import uuid
import httpx
from concurrent.futures import ThreadPoolExecutor

import app.services.agnes_client as agnes
from app.models import VideoJob
from app.database import get_db

# ---------------------------------------------------------------------------
# YouTube
# ---------------------------------------------------------------------------
def _upload_youtube(access_token: str, file_path: str,
                    title: str, description: str, tags: list[str],
                    privacy: str = "public") -> dict:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    creds = Credentials(
        token=access_token,
        scopes=[
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube",
        ],
    )
    creds.refresh(Request())
    service = build("youtube", "v3", credentials=creds, cache_discovery=False)

    chunk = MediaFileUpload(file_path, chunksize=8 * 1024 * 1024, resumable=True)
    body = {"snippet": {"title": title, "description": description, "tags": tags}}
    request = service.videos().insert(
        part="snippet,status",
        body=body,
        media_body=chunk,
        status={"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
    )
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            # progress callback hook
            pass
    return {"status": "ok", "video_id": response["id"]}


# ---------------------------------------------------------------------------
# TikTok
# ---------------------------------------------------------------------------
def _upload_tiktok(access_token: str, file_path: str,
                   caption: str, hashtags: list[str]) -> dict:
    base = "https://open.tiktokopen.com/api"

    # 1) upload file -> get video_id
    up = httpx.post(
        f"{base}/v2/upload/file/",
        data={"source": "file", "video_size": os.path.getsize(file_path),
              "use_format": "mp4", "video_title": caption[:20]},
        files={"file": (os.path.basename(file_path),
                         open(file_path, "rb"), "video/mp4")},
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=300,
    )
    up.raise_for_status()
    file_id = up.json()["data"]["vupload_id"]

    # 2) create post
    text = caption + " " + " ".join(hashtags)
    create = httpx.post(
        f"{base}/v2/video/post/create/",
        data={
            "title": text[:220],
            "video_id": file_id,
            "privacy_type": "public_to_everyone",
        },
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=60,
    )
    create.raise_for_status()
    return {"status": "ok", "item_id": create.json().get("data", {}).get("item_id")}


# ---------------------------------------------------------------------------
# Instagram (Reels / video)
# ---------------------------------------------------------------------------
def _upload_instagram(access_token: str, file_path: str,
                      caption: str, hashtags: list[str]) -> dict:
    text = f"{caption}\n\n" + " ".join(hashtags)

    # 1) media container
    c = httpx.post(
        "https://graph.facebook.com/v19.0/me/media",
        files={
            "media": (os.path.basename(file_path), open(file_path, "rb"), "video/mp4"),
            "media_type": "REELS",
            "caption": text,
            "access_token": access_token,
        },
        timeout=300,
    )
    c.raise_for_status()
    container = c.json()["id"]

    # 2) create the actual container upload (large videos need the /create/reel endpoint)
    create = httpx.post(
        f"https://graph.facebook.com/v19.0/{container}/videos",
        data={
            "access_token": access_token,
            "media_url": f"https://graph.facebook.com/v19.0/{container}",
        },
        timeout=300,
    )
    create.raise_for_status()

    # 3) publish
    pub = httpx.post(
        "https://graph.facebook.com/v19.0/me/reels",
        data={"reel_media_id": container, "access_token": access_token},
        timeout=60,
    )
    pub.raise_for_status()
    return {"status": "ok", "reel_id": pub.json().get("id")}


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------
def run_upload(job_id: int, file_path: str, content: dict, db) -> None:
    """Execute the fan-out upload for one VideoJob row. Runs in a thread pool."""
    job = db.query(VideoJob).get(job_id)
    if not job:
        return
    job.status = "uploading"
    db.commit()

    # load the user's connected accounts
    from app.models import ConnectedAccount
    platforms = [p.strip() for p in job.platforms.split(",")]

    def _get_token(platform: str):
        acc = (db.query(ConnectedAccount)
               .filter_by(user_id=job.user_id, platform=platform).first())
        return acc

    results = {}

    with ThreadPoolExecutor(max_workers=len(platforms)) as pool:
        futures = {}
        for p in platforms:
            acc = _get_token(p)
            if not acc:
                results[p] = {"status": "failed", "reason": "not connected"}
                continue
            c = content.get(p, {})
            if p == "youtube":
                fn = lambda a=acc, c=c: _upload_youtube(
                    a.access_token, file_path,
                    c.get("title", "Video"), c.get("description", ""),
                    c.get("tags", []), c.get("privacy", "public"))
            elif p == "tiktok":
                fn = lambda a=acc, c=c: _upload_tiktok(
                    a.access_token, file_path,
                    c.get("caption", ""), c.get("hashtags", []))
            elif p == "instagram":
                fn = lambda a=acc, c=c: _upload_instagram(
                    a.access_token, file_path,
                    c.get("caption", ""), c.get("hashtags", []))
            else:
                results[p] = {"status": "failed", "reason": "unknown platform"}
                continue
            futures[p] = pool.submit(fn)

        for p, fut in futures.items():
            try:
                results[p] = fut.result()
            except Exception as e:
                results[p] = {"status": "failed", "reason": str(e)[:300]}

    job.results_json = json.dumps(results)
    ok = all(r.get("status") == "ok" for r in results.values())
    job.status = "done" if ok else ("failed" if not any(r.get("status") == "ok" for r in results.values()) else "partial")
    db.commit()
