"""Account & OAuth router.

Endpoints:
  GET  /api/accounts/status                    -> which platforms are connected
  POST /api/accounts/connect/{platform}         -> start OAuth (returns redirect URL)
  GET  /api/accounts/callback/{platform}        -> OAuth callback (exchanges code)
  DELETE /api/accounts/disconnect/{platform}     -> remove a connection

NOTE: user identity in this MVP is a single local user (id=1). The frontend
PWA authenticates via a simple local PIN. See routers/dashboard.py.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import User, ConnectedAccount
from app import auth
from app.auth import oauth

router = APIRouter()


def _get_user(db: Session = Depends(get_db)) -> User:
    user = db.query(User).first()
    if not user:
        user = User(username="local")
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


@router.get("/status")
def status(db: Session = Depends(get_db), user: User = Depends(_get_user)):
    accounts = db.query(ConnectedAccount).filter_by(user_id=user.id).all()
    out = {}
    for p in ("youtube", "tiktok", "instagram"):
        acc = next((a for a in accounts if a.platform == p), None)
        out[p] = {
            "connected": bool(acc),
            "handle": acc.platform_handle if acc else None,
        }
    return out


@router.post("/connect/{platform}")
def start_connect(platform: str, state: str = "state", db: Session = Depends(get_db)):
    """Returns {url} for the frontend to redirect the user to the platform's OAuth page."""
    if platform == "youtube":
        url = oauth.youtube_authorize_url(state)
    elif platform == "tiktok":
        url = oauth.tiktok_authorize_url(state)
    elif platform == "instagram":
        url = oauth.instagram_authorize_url(state)
    else:
        raise HTTPException(400, f"unknown platform: {platform}")
    if not url or "os.getenv" in url:
        raise HTTPException(
            500,
            f"{platform} OAuth not configured. Add the required keys to .env "
            f"(GOOGLE_CLIENT_ID, TIKTOK_CLIENT_KEY, or INSTAGRAM_CLIENT_ID).",
        )
    return {"url": url, "platform": platform}


@router.get("/callback/{platform}")
def callback(platform: str,
             code: str = Query(...),
             state: str = Query("state"),
             db: Session = Depends(get_db),
             user: User = Depends(_get_user)):
    """OAuth callback - exchange code for tokens, store the account."""
    if platform == "youtube":
        tokens = oauth.exchange_youtube_code(code)
        handle = user.username  # YouTube channel resolved lazily at upload time
        acc_data = {"platform": "youtube", "platform_handle": handle,
                    "access_token": tokens["access_token"],
                    "refresh_token": tokens.get("refresh_token")}
    elif platform == "tiktok":
        tokens = oauth.exchange_tiktok_code(code, state=state)
        acc_data = {"platform": "tiktok", "platform_handle": tokens.get("open_id"),
                    "access_token": tokens.get("access_token"),
                    "refresh_token": tokens.get("refresh_token")}
    elif platform == "instagram":
        tokens = oauth.exchange_instagram_code(code)
        acc_data = {"platform": "instagram", "platform_handle": tokens.get("user_id"),
                    "access_token": tokens.get("access_token")}
    else:
        raise HTTPException(400, f"unknown platform: {platform}")

    # upsert
    acc = (db.query(ConnectedAccount)
           .filter_by(user_id=user.id, platform=platform).first())
    if acc:
        acc.access_token = acc_data.get("access_token")
        acc.refresh_token = acc_data.get("refresh_token")
        acc.platform_handle = acc_data.get("platform_handle")
    else:
        acc = ConnectedAccount(user_id=user.id, **acc_data)
        db.add(acc)
    db.commit()
    # redirect back to the PWA dashboard
    return RedirectResponse(url="/?connected=1", status_code=302)


@router.delete("/disconnect/{platform}")
def disconnect(platform: str, db: Session = Depends(get_db), user: User = Depends(_get_user)):
    (db.query(ConnectedAccount)
     .filter_by(user_id=user.id, platform=platform)
     .delete())
    db.commit()
    return {"ok": True}
