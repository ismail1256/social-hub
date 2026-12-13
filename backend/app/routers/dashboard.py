"""Dashboard router - aggregate view for the PWA home screen.

  GET /api/dashboard/overview
      -> {connected_platforms, pending_replies, recent_jobs, agnes_status}
"""
import json
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User, ConnectedAccount, VideoJob, CommentReply
from app.services import agnes_client

router = APIRouter()


def _get_user(db: Session = Depends(get_db)) -> User:
    u = db.query(User).first()
    if not u:
        u = User(username="local"); db.add(u); db.commit(); db.refresh(u)
    return u


@router.get("/overview")
def overview(db: Session = Depends(get_db), user: User = Depends(_get_user)):
    accounts = db.query(ConnectedAccount).filter_by(user_id=user.id).all()
    pending = (db.query(CommentReply)
               .filter_by(user_id=user.id, posted=False).count())
    jobs = (db.query(VideoJob)
            .filter_by(user_id=user.id)
            .order_by(VideoJob.created_at.desc()).limit(5).all())

    try:
        ok, msg = agnes_client.test_agnes_connection()
    except Exception as e:
        ok, msg = False, str(e)

    return {
        "connected_platforms": [a.platform for a in accounts],
        "platform_details": [
            {"platform": a.platform, "handle": a.platform_handle} for a in accounts
        ],
        "pending_replies": pending,
        "agnes_connected": ok,
        "agnes_msg": msg,
        "recent_jobs": [
            {"id": j.id, "filename": j.filename, "platforms": j.platforms,
             "status": j.status}
            for j in jobs
        ],
    }
