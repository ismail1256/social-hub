"""Workflows router - n8n-style automation.

  GET    /api/workflows/node-types        -> available node types
  GET    /api/workflows                    -> list workflows
  POST   /api/workflows                    -> create workflow
  GET    /api/workflows/{id}              -> one workflow (with nodes/edges)
  PUT    /api/workflows/{id}              -> update name/trigger/active/nodes/edges
  DELETE /api/workflows/{id}
  POST   /api/workflows/{id}/run          -> trigger manually now
  GET    /api/workflows/{id}/runs         -> execution history
  POST   /api/workflows/webhook/{id}      -> webhook trigger (any payload)
"""
import json
from fastapi import APIRouter, Depends, HTTPException, Body
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import User, Workflow, WorkflowRun
from app.services.workflow_engine import (
    trigger_workflow, list_node_types, get_node_spec,
)

router = APIRouter()


def _user(db: Session = Depends(get_db)) -> User:
    u = db.query(User).first()
    if not u:
        u = User(username="local"); db.add(u); db.commit(); db.refresh(u)
    return u


# ---- DTOs ---------------------------------------------------------------
class WorkflowIn(BaseModel):
    name: str
    trigger_type: str = "manual"
    interval_minutes: int = 15
    active: bool = True
    nodes: list[dict] = []
    edges: list[dict] = []


class WorkflowUpdate(BaseModel):
    name: str | None = None
    trigger_type: str | None = None
    interval_minutes: int | None = None
    active: bool | None = None
    nodes: list[dict] | None = None
    edges: list[dict] | None = None


def _serialize(wf: Workflow) -> dict:
    return {
        "id": wf.id,
        "name": wf.name,
        "trigger_type": wf.trigger_type,
        "interval_minutes": wf.interval_minutes,
        "active": bool(wf.active),
        "last_run_at": str(wf.last_run_at) if wf.last_run_at else None,
        "nodes": json.loads(wf.nodes_json or "[]"),
        "edges": json.loads(wf.edges_json or "[]"),
    }


@router.get("/node-types")
def node_types():
    """The palette of nodes available in the canvas (n8n left sidebar)."""
    return list_node_types()


@router.get("")
def list_workflows(db: Session = Depends(get_db), user: User = Depends(_user)):
    wfs = (db.query(Workflow).filter_by(user_id=user.id)
           .order_by(Workflow.created_at.desc()).all())
    out = []
    for wf in wfs:
        d = _serialize(wf)
        last = db.query(WorkflowRun).filter_by(workflow_id=wf.id) \
            .order_by(WorkflowRun.id.desc()).first()
        d["last_status"] = last.status if last else None
        out.append(d)
    return out


@router.post("")
def create_workflow(body: WorkflowIn, db: Session = Depends(get_db),
                    user: User = Depends(_user)):
    wf = Workflow(user_id=user.id, name=body.name,
                  trigger_type=body.trigger_type,
                  interval_minutes=body.interval_minutes,
                  active=body.active,
                  nodes_json=json.dumps(body.nodes),
                  edges_json=json.dumps(body.edges))
    db.add(wf); db.commit(); db.refresh(wf)
    return _serialize(wf)


@router.get("/{wf_id}")
def get_workflow(wf_id: int, db: Session = Depends(get_db),
                 user: User = Depends(_user)):
    wf = db.query(Workflow).get(wf_id)
    if not wf:
        raise HTTPException(404, "workflow not found")
    return _serialize(wf)


@router.put("/{wf_id}")
def update_workflow(wf_id: int, body: WorkflowUpdate,
                    db: Session = Depends(get_db), user: User = Depends(_user)):
    wf = db.query(Workflow).get(wf_id)
    if not wf:
        raise HTTPException(404, "workflow not found")
    if body.name is not None:
        wf.name = body.name
    if body.trigger_type is not None:
        wf.trigger_type = body.trigger_type
    if body.interval_minutes is not None:
        wf.interval_minutes = body.interval_minutes
    if body.active is not None:
        wf.active = body.active
    if body.nodes is not None:
        wf.nodes_json = json.dumps(body.nodes)
    if body.edges is not None:
        wf.edges_json = json.dumps(body.edges)
    db.commit()
    return _serialize(wf)


@router.delete("/{wf_id}")
def delete_workflow(wf_id: int, db: Session = Depends(get_db),
                    user: User = Depends(_user)):
    wf = db.query(Workflow).get(wf_id)
    if not wf:
        raise HTTPException(404, "workflow not found")
    db.delete(wf); db.commit()
    return {"ok": True}


@router.post("/{wf_id}/run")
def run_workflow_now(wf_id: int, db: Session = Depends(get_db),
                     user: User = Depends(_user)):
    wf = db.query(Workflow).get(wf_id)
    if not wf:
        raise HTTPException(404, "workflow not found")
    # validate node types before running
    nodes = json.loads(wf.nodes_json or "[]")
    for n in nodes:
        if get_node_spec(n.get("type", "")) is None:
            raise HTTPException(400, f"unknown node type: {n.get('type')}")
    run_id = trigger_workflow(wf_id, "manual")
    return {"run_id": run_id}


@router.get("/{wf_id}/runs")
def workflow_runs(wf_id: int, db: Session = Depends(get_db),
                   user: User = Depends(_user)):
    runs = (db.query(WorkflowRun).filter_by(workflow_id=wf_id)
            .order_by(WorkflowRun.id.desc()).limit(50).all())
    out = []
    for r in runs:
        out.append({
            "id": r.id,
            "triggered_by": r.triggered_by,
            "status": r.status,
            "started_at": str(r.started_at),
            "finished_at": str(r.finished_at) if r.finished_at else None,
            "nodes": json.loads(r.node_results_json or "{}"),
        })
    return out


@router.post("/webhook/{wf_id}")
def webhook(wf_id: int, payload: dict = Body(default={}),
            db: Session = Depends(get_db), user: User = Depends(_user)):
    """Any POST to this URL triggers the workflow, payload lands in ctx."""
    wf = db.query(Workflow).get(wf_id)
    if not wf:
        raise HTTPException(404, "workflow not found")
    if wf.trigger_type != "webhook":
        raise HTTPException(400, "this workflow is not webhook-triggered")
    run_id = trigger_workflow(wf_id, "webhook", ctx={"webhook_payload": payload})
    return {"run_id": run_id}
