"""Interval scheduler - runs active interval-triggered workflows in the
background every 30 seconds. Lives inside the main app process (no extra
infra needed), so it works on a VPS / Cloud Run (with min-instances=1).
"""
import threading
import time
from datetime import datetime, timedelta
from app.database import SessionLocal
from app.models import Workflow
from app.services.workflow_engine import trigger_workflow

_checking = False


def _tick() -> None:
    global _checking
    if _checking:
        return
    _checking = True
    try:
        db = SessionLocal()
        now = datetime.utcnow()
        due = (db.query(Workflow)
               .filter(Workflow.active == True)
               .filter(Workflow.trigger_type == "interval").all())
        for wf in due:
            mins = max(1, int(wf.interval_minutes or 15))
            if wf.last_run_at is None or (now - wf.last_run_at) >= timedelta(minutes=mins):
                trigger_workflow(wf.id, "interval")
        db.close()
    finally:
        _checking = False


def start_scheduler(interval_seconds: int = 30) -> threading.Thread:
    t = threading.Thread(target=_loop, args=(interval_seconds,), daemon=True,
                         name="wf-scheduler")
    t.start()
    return t


def _loop(interval_seconds: int) -> None:
    while True:
        _tick()
        time.sleep(interval_seconds)
