"""Comments router - AI auto-reply system.

  POST /api/comments/poll      -> poll all connected platforms for new comments,
                                  generate AI replies, store them (and post if
                                  AUTO_POST_REPLIES=1). Returns a summary.
  GET  /api/comments/pending   -> list AI replies awaiting manual approval
  POST /api/comments/{id}/approve   -> post a single pending reply to the platform
  GET  /api/comments/history   -> recently generated/posted replies
"""
import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User, CommentReply
from app.services import comment_engine

router = APIRouter()


def _get_user(db: Session = Depends(get_db)) -> User:
    u = db.query(User).first()
    if not u:
        u = User(username="local"); db.add(u); db.commit(); db.refresh(u)
    return u


@router.post("/poll")
def poll(db: Session = Depends(get_db), user: User = Depends(_get_user)):
    """Trigger a poll across all connected accounts."""
    summary = comment_engine.poll_and_reply(db, user.id)
    return summary


@router.get("/pending")
def pending(db: Session = Depends(get_db), user: User = Depends(_get_user)):
    items = (db.query(CommentReply)
             .filter_by(user_id=user.id, posted=False)
             .order_by(CommentReply.created_at.desc()).limit(50).all())
    return [
        {"id": c.id, "platform": c.platform, "commenter": c.commenter_handle,
         "comment": c.original_comment, "ai_reply": c.ai_reply,
         "created_at": str(c.created_at)}
        for c in items
    ]


@router.post("/{reply_id}/approve")
def approve(reply_id: int, db: Session = Depends(get_db), user: User = Depends(_get_user)):
    c = db.query(CommentReply).filter_by(id=reply_id, user_id=user.id).first()
    if not c:
        raise HTTPException(404, "reply not found")
    if c.posted:
        return {"ok": True, "note": "already posted"}

    from app.models import ConnectedAccount
    acc = (db.query(ConnectedAccount)
           .filter_by(user_id=user.id, platform=c.platform).first())
    if not acc:
        raise HTTPException(400, f"no connected account for {c.platform}")

    try:
        ok = comment_engine._post_reply(acc.access_token, c.platform,
                                        c.comment_id, c.ai_reply)
        c.posted = ok
        db.commit()
        return {"ok": ok}
    except Exception as e:
        db.commit()
        return {"ok": False, "reason": str(e)[:300]}


@router.get("/history")
def history(db: Session = Depends(get_db), user: User = Depends(_get_user)):
    items = (db.query(CommentReply)
             .filter_by(user_id=user.id, posted=True)
             .order_by(CommentReply.created_at.desc()).limit(50).all())
    return [
        {"id": c.id, "platform": c.platform, "commenter": c.commenter_handle,
         "comment": c.original_comment, "ai_reply": c.ai_reply,
         "created_at": str(c.created_at)}
        for c in items
    ]
