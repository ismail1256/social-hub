"""ORM models: User, ConnectedAccount, VideoJob, CommentReply."""
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(80), unique=True, index=True)
    created_at = Column(DateTime, server_default=func.now())
    accounts = relationship("ConnectedAccount", back_populates="user", cascade="all, delete-orphan")
    jobs = relationship("VideoJob", back_populates="user", cascade="all, delete-orphan")


class ConnectedAccount(Base):
    """A social platform account linked to a user."""
    __tablename__ = "connected_accounts"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    platform = Column(String(20))  # youtube | tiktok | instagram
    platform_handle = Column(String(160))  # channel name / @handle / profile url
    access_token = Column(Text)  # encrypted at-rest in prod; plain sqlite here
    refresh_token = Column(Text)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    user = relationship("User", back_populates="accounts")


class VideoJob(Base):
    """One multi-upload request (fan-out to N platforms)."""
    __tablename__ = "video_jobs"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    filename = Column(String(200))
    platforms = Column(String(60))  # comma-separated: youtube,tiktok,instagram
    status = Column(String(20), default="pending")  # pending|uploading|done|failed
    results_json = Column(Text, default="{}")
    created_at = Column(DateTime, server_default=func.now())
    user = relationship("User", back_populates="jobs")


class CommentReply(Base):
    """AI-generated reply posted (or queued) on a platform comment."""
    __tablename__ = "comment_replies"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    platform = Column(String(20))
    comment_id = Column(String(120))  # platform-native comment id
    commenter_handle = Column(String(120))
    original_comment = Column(Text)
    ai_reply = Column(Text)
    posted = Column(Boolean, default=False)
    created_at = Column(DateTime, server_default=func.now())


class Workflow(Base):
    """An n8n-style automation: a graph of nodes + edges, with a trigger.

    trigger_type: manual | interval | webhook
    nodes_json:   [{"id","type","x","y","params":{...}}]
    edges_json:   [{"id","from","fromHandle","to"}]   (fromHandle: "true"/"false" for condition)
    """
    __tablename__ = "workflows"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    name = Column(String(120))
    trigger_type = Column(String(20), default="manual")
    interval_minutes = Column(Integer, default=15)
    active = Column(Boolean, default=True)
    nodes_json = Column(Text, default="[]")
    edges_json = Column(Text, default="[]")
    last_run_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    runs = relationship("WorkflowRun", back_populates="workflow", cascade="all, delete-orphan")


class WorkflowRun(Base):
    """One execution of a workflow, with per-node results."""
    __tablename__ = "workflow_runs"
    id = Column(Integer, primary_key=True)
    workflow_id = Column(Integer, ForeignKey("workflows.id"), index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    triggered_by = Column(String(20), default="manual")  # manual|interval|webhook
    status = Column(String(20), default="running")  # running|success|failed
    started_at = Column(DateTime, server_default=func.now())
    finished_at = Column(DateTime, nullable=True)
    node_results_json = Column(Text, default="{}")  # {node_id: {status, ms, message}}
    workflow = relationship("Workflow", back_populates="runs")
