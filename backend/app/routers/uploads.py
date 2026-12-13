"""Upload router - one-click multi-upload with AI per-platform content.

Flow:
  1. POST /api/uploads/preview-content
     {video_title, video_description, platforms: ["youtube","tiktok","instagram"]}
     -> returns AI-generated platform-specific content (user can edit before publishing)

  2. POST /api/uploads/publish
     multipart: video file + JSON field `content` (the preview output) + `platforms`
     -> fans out the upload to all connected platforms, returns job id
     -> GET /api/uploads/status/{job_id} polls results

  3. GET  /api/uploads/history -> past jobs
"""
import json
import os
import uuid
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User, VideoJob
from app.services import agnes_client, upload_engine

router = APIRouter()

UPLOAD_DIR = os.path.abspath(os.getenv(
    "SOCIAL_HUB_UPLOAD_DIR",
    os.path.join(os.path.dirname(__file__), "..", "..", "uploads"),
))
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
MAX_MB = 500


class ContentPreview(BaseModel):
    video_title: str
    video_description: str
    platforms: list[str] = ["youtube", "tiktok", "instagram"]


def _get_user(db: Session = Depends(get_db)) -> User:
    u = db.query(User).first()
    if not u:
        u = User(username="local"); db.add(u); db.commit(); db.refresh(u)
    return u


@router.post("/preview-content", response_model=dict)
def preview_content(body: ContentPreview, db: Session = Depends(get_db)):
    """Generate platform-specific content with Agnes before uploading."""
    content = agnes_client.generate_platform_content(
        body.video_title, body.video_description, body.platforms
    )
    # normalise to a flat dict the frontend can display & edit
    out = {}
    for p in body.platforms:
        c = content.get(p, {})
        if p == "youtube":
            out[p] = {
                "title": c.get("title", body.video_title),
                "description": c.get("description", body.video_description),
                "tags": c.get("tags", []),
                "privacy": "public",
            }
        elif p == "tiktok":
            out[p] = {"caption": c.get("caption", ""), "hashtags": c.get("hashtags", [])}
        elif p == "instagram":
            out[p] = {"caption": c.get("caption", ""), "hashtags": c.get("hashtags", [])}
    return {"content": out, "platforms": body.platforms}


@router.post("/publish")
async def publish(
    video: UploadFile = File(...),
    content: str = Form("{}"),
    platforms: str = Form("youtube,tiktok,instagram"),
    db: Session = Depends(get_db),
    user: User = Depends(_get_user),
):
    """Accept the video + AI content, save to disk, start the fan-out upload."""
    ext = os.path.splitext(video.filename or "video.mp4")[1].lower()
    if ext not in ALLOWED:
        raise HTTPException(400, f"unsupported file type {ext}; use {sorted(ALLOWED)}")

    job_id = uuid.uuid4().hex[:12]
    dest = os.path.join(UPLOAD_DIR, f"{job_id}{ext}")
    with open(dest, "wb") as f:
        while chunk := await video.read(1024 * 1024 * 8):
            f.write(chunk)

    pl = [p.strip() for p in platforms.split(",") if p.strip()]
    job = VideoJob(
        user_id=user.id,
        filename=video.filename or "video",
        platforms=",".join(pl),
        status="pending",
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    # kick off the background upload (threads, keeps the request fast)
    import threading
    content_dict = json.loads(content) if content else {}

    def _run():
        # fresh session for the background thread
        from app.database import SessionLocal
        s = SessionLocal()
        try:
            upload_engine.run_upload(job.id, dest, content_dict, s)
        finally:
            s.close()

    threading.Thread(target=_run, daemon=True).start()

    return {"job_id": job.id, "status": "started"}


@router.get("/status/{job_id}")
def job_status(job_id: int, db: Session = Depends(get_db)):
    job = db.query(VideoJob).filter_by(id=job_id).first()
    if not job:
        raise HTTPException(404, "job not found")
    return {
        "job_id": job.id,
        "status": job.status,
        "platforms": job.platforms,
        "results": json.loads(job.results_json or "{}"),
        "filename": job.filename,
    }


@router.get("/history")
def history(db: Session = Depends(get_db), user: User = Depends(_get_user)):
    jobs = (db.query(VideoJob)
            .filter_by(user_id=user.id)
            .order_by(VideoJob.created_at.desc()).all())
    return [
        {"id": j.id, "filename": j.filename, "platforms": j.platforms,
         "status": j.status, "created_at": str(j.created_at)}
        for j in jobs
    ]
