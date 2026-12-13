"""Smoke test: workflow DAG engine with stubbed nodes (no network, no Agnes).

Verifies:
  1. Topological layer execution order
  2. Condition branch -> false side is skipped
  3. Failed node marks the run failed
Run:  python backend/tests/smoke_workflow.py
"""
import os, sys, json, tempfile

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

# use a throwaway DB
tmp = os.path.join(tempfile.gettempdir(), "sh_test.db")
if os.path.exists(tmp):
    os.remove(tmp)
os.environ["SOCIAL_HUB_DB"] = tmp

from app.database import Base, engine, SessionLocal
from app.models import User, Workflow, WorkflowRun
import app.services.workflow_engine as we

# create tables in the throwaway DB
Base.metadata.create_all(bind=engine)

# --- stub out network-dependent node functions ---
calls = []

def stub(name, result=None, raise_err=False):
    def fn(ctx, params, db, user):
        calls.append(name)
        if raise_err:
            raise RuntimeError(f"{name} boom")
        if isinstance(result, dict):
            ctx.update(result)
        return result if result is not None else {}
    return fn

we.NODE_TYPES["manual_trigger"]["fn"] = stub("manual", {"triggered_by": "manual"})
we.NODE_TYPES["ai_content"]["fn"] = stub("ai", {"content": {"youtube": {"title": "T"}}})
we.NODE_TYPES["upload"]["fn"] = stub("upload", {"job_id": 1, "platforms_ok": ["youtube"]})
we.NODE_TYPES["poll_comments"]["fn"] = stub("poll", {"new_replies": 3})
we.NODE_TYPES["post_replies"]["fn"] = stub("post", {"posted": 3})
we.NODE_TYPES["condition"]["fn"] = lambda ctx, p, db, user: (
    calls.append("cond") or {"result": True})

def build_wf(nodes, edges, trigger="manual"):
    db = SessionLocal()
    u = db.query(User).filter_by(username="test").first()
    if not u:
        u = User(username="test")
        db.add(u); db.commit()
    db.refresh(u)
    wf = Workflow(user_id=u.id, name="smoke", trigger_type=trigger,
                  nodes_json=json.dumps(nodes), edges_json=json.dumps(edges))
    db.add(wf); db.commit(); db.refresh(wf)
    return db, u, wf

# --- Test 1: straight chain  manual -> ai -> upload ---
nodes = [
    {"id": "a", "type": "manual_trigger", "x": 0, "y": 0, "params": {}},
    {"id": "b", "type": "ai_content", "x": 200, "y": 0, "params": {"title": "X"}},
    {"id": "c", "type": "upload", "x": 400, "y": 0, "params": {}},
]
edges = [
    {"id": "e1", "from": "a", "fromHandle": "out", "to": "b"},
    {"id": "e2", "from": "b", "fromHandle": "out", "to": "c"},
]
db, u, wf = build_wf(nodes, edges)
run = WorkflowRun(workflow_id=wf.id, user_id=u.id, triggered_by="manual")
db.add(run); db.commit(); db.refresh(run)
res = we.run_workflow(wf, run, {}, db)
assert [c for c in calls if c in ("manual", "ai", "upload")] == ["manual", "ai", "upload"], calls
assert run.status == "success", run.status
assert all(v["status"] == "success" for v in res.values()), res
print("PASS 1: chain order + success status")

# --- Test 2: condition true-side runs, false-side skipped ---
calls.clear()
nodes = [
    {"id": "a", "type": "manual_trigger", "x": 0, "y": 0, "params": {}},
    {"id": "c", "type": "condition", "x": 200, "y": 0, "params": {}},
    {"id": "t", "type": "poll_comments", "x": 400, "y": -100, "params": {}},
    {"id": "f", "type": "post_replies", "x": 400, "y": 100, "params": {}},
]
edges = [
    {"id": "e1", "from": "a", "fromHandle": "out", "to": "c"},
    {"id": "e2", "from": "c", "fromHandle": "true", "to": "t"},
    {"id": "e3", "from": "c", "fromHandle": "false", "to": "f"},
]
db, u, wf = build_wf(nodes, edges)
run = WorkflowRun(workflow_id=wf.id, user_id=u.id, triggered_by="manual")
db.add(run); db.commit(); db.refresh(run)
res = we.run_workflow(wf, run, {}, db)
assert res["t"]["status"] == "success", res
assert res["f"]["status"] == "skipped", res
assert run.status == "success"
print("PASS 2: true-branch runs, false-branch skipped")

# --- Test 3: failing node marks run failed, downstream skipped ---
calls.clear()
# make poll_comments (which is in the graph on the true-branch) raise
we.NODE_TYPES["poll_comments"]["fn"] = stub("poll", raise_err=True)
nodes3 = [
    {"id": "a", "type": "manual_trigger", "x": 0, "y": 0, "params": {}},
    {"id": "c", "type": "condition", "x": 200, "y": 0, "params": {}},
    {"id": "t", "type": "poll_comments", "x": 400, "y": -100, "params": {}},
    {"id": "f", "type": "post_replies", "x": 400, "y": 100, "params": {}},
]
edges3 = [
    {"id": "e1", "from": "a", "fromHandle": "out", "to": "c"},
    {"id": "e2", "from": "c", "fromHandle": "true", "to": "t"},
    {"id": "e3", "from": "c", "fromHandle": "false", "to": "f"},
]
db, u, wf = build_wf(nodes3, edges3)
run = WorkflowRun(workflow_id=wf.id, user_id=u.id, triggered_by="manual")
db.add(run); db.commit(); db.refresh(run)
res = we.run_workflow(wf, run, {}, db)
assert run.status == "failed", run.status
assert res["a"]["status"] == "success"
assert res["c"]["status"] == "success"      # condition itself ok
assert res["t"]["status"] == "failed"       # the failing node
assert res["f"]["status"] == "skipped"     # false-branch skipped
print("PASS 3: failed node -> run failed, downstream skipped")

# close the engine so the SQLite file is released on Windows, then clean up
engine.dispose()
try:
    os.remove(tmp)
except PermissionError:
    pass  # still held by the process on Windows; the file is throwaway anyway
print("\nALL SMOKE TESTS PASSED")
