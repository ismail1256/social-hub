"""Comment engine - polls new comments on connected platforms,
generates AI replies via Agnes, and optionally posts them back.

Scheduling: run `poll_and_reply(user_id)` periodically (background task
or cron). Each call checks every connected account for new comments,
generates a reply for each, stores it as a CommentReply, and posts it
when AUTO_POST_REPLIES=1 (default: store-only for review).
"""
import os
import httpx

import app.services.agnes_client as agnes
from app.models import ConnectedAccount, CommentReply, User
from sqlalchemy.orm import Session

AUTO_POST = os.getenv("AUTO_POST_REPLIES", "0") == "1"


# ---------------------------------------------------------------------------
# Fetch new comments (last N hours)
# ---------------------------------------------------------------------------
def _fetch_youtube_comments(access_token: str, channel_id: str,
                            max_results: int = 25) -> list[dict]:
    from googleapiclient.discovery import build
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    creds = Credentials(
        token=access_token,
        scopes=["https://www.googleapis.com/auth/youtube.force-ssl"],
    )
    creds.refresh(Request())
    service = build("youtube", "v3", credentials=creds, cache_discovery=False)

    # most recent comment threads (requires the channel's most recent video)
    vids = service.videos().list(part="snippet",
                                 maxResults=1,
                                 mine=True,
                                 myCharts="true",
                                 order="date").execute()
    items = vids.get("items", [])
    if not items:
        return []
    video_id = items[0]["id"]
    resp = service.commentThreads().list(
        part="replies,snippet",
        videoId=video_id,
        maxResults=max_results,
        order="time",
        textFormat="plainText",
    ).execute()
    out = []
    for t in resp.get("items", []):
        snip = t["snippet"]["topLevelComment"]["snippet"]
        out.append({
            "platform": "youtube",
            "video_id": video_id,
            "comment_id": t["id"],
            "commenter": snip["authorDisplayName"],
            "text": snip["textDisplay"],
        })
    return out


def _fetch_tiktok_comments(access_token: str, open_id: str,
                          max_results: int = 25) -> list[dict]:
    # Requires the video creator to have the latest video; use video list
    base = "https://open.tiktokopen.com/api"
    vids = httpx.get(
        f"{base}/v2/video/list/",
        params={"open_id": open_id, "count": 1},
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=30,
    ).json()
    data = vids.get("data", {})
    if data.get("has_more") is None and not data.get("item_list"):
        return []
    video_id = (data.get("item_list") or [{}])[0].get("id")
    if not video_id:
        return []
    cr = httpx.get(
        f"{base}/v2/comment/list/",
        params={"open_id": open_id, "video_id": video_id, "count": max_results},
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=30,
    ).json()
    out = []
    for c in cr.get("data", {}).get("item_list", []):
        out.append({
            "platform": "tiktok",
            "video_id": video_id,
            "comment_id": c.get("id"),
            "commenter": c.get("username", ""),
            "text": c.get("text", ""),
        })
    return out


def _fetch_instagram_comments(access_token: str, media_id: str,
                              max_results: int = 25) -> list[dict]:
    c = httpx.get(
        f"https://graph.facebook.com/v19.0/{media_id}/comments",
        params={"limit": max_results, "access_token": access_token},
        timeout=30,
    ).json()
    out = []
    for cm in c.get("data", []):
        out.append({
            "platform": "instagram",
            "video_id": media_id,
            "comment_id": cm.get("id"),
            "commenter": cm.get("from", {}).get("name", ""),
            "text": cm.get("text", ""),
        })
    return out


# ---------------------------------------------------------------------------
# Post reply
# ---------------------------------------------------------------------------
def _post_reply(access_token: str, platform: str, comment_id: str, reply: str) -> bool:
    if platform == "youtube":
        from googleapiclient.discovery import build
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        creds = Credentials(token=access_token,
                            scopes=["https://www.googleapis.com/auth/youtube.force-ssl"])
        creds.refresh(Request())
        service = build("youtube", "v3", credentials=creds, cache_discovery=False)
        service.commentThreads().replyToThread(
            part="snippet",
            body={"snippet": {"textOriginal": reply}},
            id=comment_id,
        ).execute()
        return True
    elif platform == "tiktok":
        httpx.post(
            "https://open.tiktokopen.com/api/v2/comment/reply/",
            params={"comment_id": comment_id},
            data={"text": reply},
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=30,
        )
        return True
    elif platform == "instagram":
        httpx.post(
            "https://graph.facebook.com/v19.0/" + comment_id + "/replies",
            data={"message": reply, "access_token": access_token},
            timeout=30,
        )
        return True
    return False


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
def poll_and_reply(db: Session, user_id: int) -> dict:
    """Fetch new comments, generate + post AI replies. Returns summary."""
    accounts = db.query(ConnectedAccount).filter_by(user_id=user_id).all()
    new_replies = 0
    posted = 0

    for acc in accounts:
        if acc.platform == "youtube":
            comments = _fetch_youtube_comments(acc.access_token, acc.platform_handle)
        elif acc.platform == "tiktok":
            comments = _fetch_tiktok_comments(acc.access_token, acc.platform_handle)
        else:
            comments = []

        for c in comments:
            if not c.get("text"):
                continue
            # skip if we already replied to this comment
            exists = (db.query(CommentReply)
                      .filter_by(user_id=user_id,
                                 comment_id=c["comment_id"]).first())
            if exists:
                continue

            reply = agnes.generate_comment_reply(
                comment=c["text"],
                commenter=c.get("commenter", "someone"),
            )

            cr = CommentReply(
                user_id=user_id,
                platform=acc.platform,
                comment_id=c["comment_id"],
                commenter_handle=c.get("commenter", ""),
                original_comment=c["text"],
                ai_reply=reply,
                posted=False,
            )
            db.add(cr)
            new_replies += 1

            if AUTO_POST:
                try:
                    ok = _post_reply(acc.access_token, acc.platform,
                                     c["comment_id"], reply)
                    cr.posted = ok
                    posted += int(ok)
                except Exception:
                    pass

    db.commit()
    return {"new_replies": new_replies, "posted": posted, "auto_post": AUTO_POST}
