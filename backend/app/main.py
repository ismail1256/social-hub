"""
Social Hub - FastAPI backend
Connects YouTube, TikTok, Instagram in one place.
AI-powered: auto-replies to comments + per-platform content generation
for one-click multi-upload.
"""
import os
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.database import Base, engine, get_db
from app.models import User, ConnectedAccount, VideoJob, CommentReply
from app.routers import accounts, uploads, comments, dashboard, workflows
from app.services.scheduler import start_scheduler
from app.services.agnes_client import test_agnes_connection

load_dotenv()

# Create tables
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Social Hub API", version="1.0.0")

# CORS - allow frontend on any dev origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/health")
def health():
    """Health check + verify Agnes key is set."""
    has_key = bool(os.getenv("AGNES_API_KEY"))
    return {
        "status": "ok",
        "agnes_configured": has_key,
        "agencies": {
            "youtube": bool(os.getenv("GOOGLE_CLIENT_ID")),
            "tiktok": bool(os.getenv("TIKTOK_CLIENT_KEY")),
            "instagram": bool(os.getenv("INSTAGRAM_CLIENT_ID")),
        },
    }


# Mount routers
app.include_router(accounts.router, prefix="/api/accounts", tags=["accounts"])
app.include_router(uploads.router, prefix="/api/uploads", tags=["uploads"])
app.include_router(comments.router, prefix="/api/comments", tags=["comments"])
app.include_router(dashboard.router, prefix="/api/dashboard", tags=["dashboard"])
app.include_router(workflows.router, prefix="/api/workflows", tags=["workflows"])

# Serve frontend PWA (static files). Path is env-configurable so the
# same code works locally (../../frontend) and in Docker (/app/frontend).
_frontend_env = os.getenv("SOCIAL_HUB_FRONTEND_DIR")
if _frontend_env:
    frontend_dir = os.path.abspath(_frontend_env)
else:
    frontend_dir = os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
frontend_dir = os.path.normpath(frontend_dir)
if os.path.exists(frontend_dir):
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")


@app.on_event("startup")
async def startup_check():
    if os.getenv("AGNES_API_KEY"):
        ok, msg = test_agnes_connection()
        print(f"[Agnes AI] {'connected' if ok else 'ERROR: ' + msg}")
    else:
        print("[Agnes AI] AGNES_API_KEY not set - AI features disabled")
    # start the interval-workflow scheduler (runs active interval triggers
    # in the background, keeping them live on Cloud Run with min-instances=1)
    start_scheduler(interval_seconds=30)
    print("[Scheduler] interval workflows enabled (checks every 30s)")
