"""Workflow engine - n8n-style node registry + DAG runner.

A workflow is a graph: nodes (steps) + edges (connections).
The runner executes nodes in topological order, passing a shared
`context` (key-value) forward. Condition nodes branch on `true`/`false`
handles. Any node can fail; the run is marked failed with the reason.

Context keys produced by nodes:
  - trigger_*:  {platforms, comment, commenter, ...}
  - ai_content: {content: {youtube: {...}, tiktok: {...}}, platforms: [...]}
  - upload:     {job_id: int, results: {...}}
  - poll:       {new_replies: int, posted: int, details: [...]}
"""
import json
import time
from typing import Callable
from app.database import SessionLocal
from app.models import VideoJob, WorkflowRun
from app.services import agnes_client, comment_engine
from app.services.upload_engine import run_upload


# ---------------------------------------------------------------------------
# Node implementations - each: fn(context, params, db, user) -> dict (output)
# ---------------------------------------------------------------------------

def node_trigger_manual(ctx, params, db, user):
    """Manual trigger: just passes through (the run itself is the trigger)."""
    return {"triggered_by": "manual"}


def node_trigger_webhook(ctx, params, db, user):
    """Webhook payload is already in ctx['webhook_payload']."""
    return {"payload": ctx.get("webhook_payload")}


def node_ai_content(ctx, params, db, user):
    """Generate per-platform content with Agnes.
    params: {title_source, description_source, platforms, duration_sec}
    Sources read from ctx (e.g. "video_title") or are literals.
    """
    def _src(key, default=""):
        v = params.get(key)
        if isinstance(v, str) and v.startswith("$"):
            return ctx.get(v[1:], default)
        return v or default

    title = _src("title_source", params.get("title", "Untitled"))
    desc = _src("description_source", params.get("description", ""))
    platforms = params.get("platforms", ["youtube", "tiktok", "instagram"])
    if isinstance(platforms, str):
        platforms = [p.strip() for p in platforms.split(",") if p.strip()]

    content = agnes_client.generate_platform_content(title, desc, platforms,
                                                     int(params.get("duration_sec", 0)))
    # normalize (same as /uploads/preview-content)
    out = {}
    for p in platforms:
        c = content.get(p, {})
        if p == "youtube":
            out[p] = {"title": c.get("title", title),
                      "description": c.get("description", desc),
                      "tags": c.get("tags", []), "privacy": "public"}
        else:
            out[p] = {"caption": c.get("caption", ""), "hashtags": c.get("hashtags", [])}
    ctx["content"] = out
    ctx["platforms"] = platforms
    return {"platforms": platforms, "content_keys": list(out.keys())}


def node_upload(ctx, params, db, user):
    """Upload the video file in ctx['video_file_path'] to ctx/platforms.
    params: {content: bool (use ctx content)}
    Reuses the same fan-out as /uploads/publish, but synchronously so the
    workflow result is final when the node completes.
    """
    file_path = ctx.get("video_file_path")
    if not file_path:
        raise ValueError("No video file in context - add a 'video' input before this node")
    platforms = ctx.get("platforms") or [p.strip() for p in params.get("platforms", "youtube,tiktok,instagram").split(",")]
    content = ctx.get("content", {})
    if not content:
        raise ValueError("No AI content in context - add an 'AI Content' node first")

    job = VideoJob(user_id=user.id, filename=file_path.split("/")[-1].split("\\")[-1],
                   platforms=",".join(platforms), status="uploading")
    db.add(job); db.commit(); db.refresh(job)
    run_upload(job.id, file_path, content, db)

    results = json.loads(job.results_json or "{}")
    ok = [p for p, r in results.items() if r.get("status") == "ok"]
    fail = [p for p, r in results.items() if r.get("status") != "ok"]
    ctx["job_id"] = job.id
    ctx["results"] = results
    return {"job_id": job.id, "platforms_ok": ok, "platforms_failed": fail}


def node_poll_comments(ctx, params, db, user):
    """Poll connected platforms for new comments + draft AI replies."""
    summary = comment_engine.poll_and_reply(db, user.id)
    # details for the current batch
    from app.models import CommentReply
    items = (db.query(CommentReply)
             .filter_by(user_id=user.id, posted=False)
             .order_by(CommentReply.created_at.desc()).limit(20).all())
    details = [{"comment": c.original_comment, "reply": c.ai_reply,
                "platform": c.platform, "commenter": c.commenter_handle}
               for c in items]
    ctx["poll"] = summary
    ctx["pending_replies"] = details
    return summary


def node_post_replies(ctx, params, db, user):
    """Post pending AI replies (or only a platform subset).
    params: {platform: "all" | "youtube" | "tiktok" | "instagram"}
    """
    from app.models import CommentReply, ConnectedAccount
    target = params.get("platform", "all")
    q = db.query(CommentReply).filter_by(user_id=user.id, posted=False)
    if target != "all":
        q = q.filter(CommentReply.platform == target)
    items = q.all()
    posted = 0
    for c in items:
        acc = db.query(ConnectedAccount).filter_by(user_id=user.id,
                                                   platform=c.platform).first()
        if not acc:
            continue
        try:
            if comment_engine._post_reply(acc.access_token, c.platform,
                                          c.comment_id, c.ai_reply):
                c.posted = True
                posted += 1
        except Exception:
            pass
    db.commit()
    ctx["posted_count"] = posted
    return {"posted": posted, "of": len(items)}


def node_condition(ctx, params, db, user):
    """Branch: true/false handles.
    params: {field: "posted_count", operator: ">", value: 0}
    Operators: ==, !=, >, <, >=, <=, contains, not_contains, truthy
    """
    field = params.get("field", "")
    op = params.get("operator", "truthy")
    raw = ctx.get(field, params.get("value_from_ctx"))
    target = params.get("value", 0)
    try:
        a, b = float(raw), float(target)
    except (TypeError, ValueError):
        a, b = str(raw), str(target)

    def cmp():
        if op == "==": return a == b
        if op == "!=": return a != b
        if op == ">": return a > b
        if op == "<": return a < b
        if op == ">=": return a >= b
        if op == "<=": return a <= b
        if op == "contains": return str(b) in str(a)
        if op == "not_contains": return str(b) not in str(a)
        if op == "truthy": return bool(raw)
        return False
    ok = cmp()
    ctx["_branch_" + str(id(node_condition))] = ok  # not used; see runner
    return {"result": ok}


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
NODE_TYPES: dict[str, dict] = {
    "manual_trigger": {
        "label": "Manual Trigger", "fn": node_trigger_manual, "trigger": True,
        "desc": "Run when you click Play",
    },
    "webhook_trigger": {
        "label": "Webhook Trigger", "fn": node_trigger_webhook, "trigger": True,
        "desc": "Run when POST /api/workflows/webhook/{id} is called",
    },
    "ai_content": {
        "label": "AI Content (Agnes)", "fn": node_ai_content,
        "desc": "Generate per-platform titles, captions, hashtags",
        "params": [
            {"key": "title", "label": "Video title", "type": "text"},
            {"key": "description", "label": "Video description", "type": "textarea"},
            {"key": "platforms", "label": "Platforms (comma-sep)", "type": "text", "default": "youtube,tiktok,instagram"},
        ],
    },
    "upload": {
        "label": "Multi-Upload", "fn": node_upload,
        "desc": "Fan-out video to all platforms in context",
        "params": [],
    },
    "poll_comments": {
        "label": "Poll Comments", "fn": node_poll_comments,
        "desc": "Fetch new comments, draft AI replies",
        "params": [],
    },
    "post_replies": {
        "label": "Post AI Replies", "fn": node_post_replies,
        "desc": "Post pending AI replies to platforms",
        "params": [{"key": "platform", "label": "Platform filter", "type": "text", "default": "all"}],
    },
    "condition": {
        "label": "Condition", "fn": node_condition, "branch": ["true", "false"],
        "desc": "Branch flow based on a context value",
        "params": [
            {"key": "field", "label": "Context field", "type": "text"},
            {"key": "operator", "label": "Operator", "type": "select",
             "options": ["truthy", "==", "!=", ">", "<", ">=", "<=", "contains"]},
            {"key": "value", "label": "Compare value", "type": "text"},
        ],
    },
}


def get_node_spec(node_type: str) -> dict | None:
    return NODE_TYPES.get(node_type)


# ---------------------------------------------------------------------------
# DAG runner
# ---------------------------------------------------------------------------
def _topo_layers(nodes: list[dict], edges: list[dict]) -> list[list[dict]]:
    """Kahn's algorithm -> layers of nodes (same-layer nodes are independent).

    Branch edges carry handle 'true'/'false'; the runner picks which output
    of a condition node actually propagates.
    """
    ids = {n["id"] for n in nodes}
    indeg = {n["id"]: 0 for n in nodes}
    outs: dict[str, list[dict]] = {n["id"]: [] for n in nodes}
    for e in edges:
        if e["from"] in ids and e["to"] in ids:
            indeg[e["to"]] = indeg.get(e["to"], 0) + 1
            outs[e["from"]].append(e)
    cur = [n for n in nodes if indeg[n["id"]] == 0]
    layers = []
    while cur:
        layers.append(cur)
        nxt = []
        for n in cur:
            for e in outs[n["id"]]:
                indeg[e["to"]] -= 1
                if indeg[e["to"]] == 0:
                    nxt.append(next(x for x in nodes if x["id"] == e["to"]))
        cur = nxt
    return layers


def run_workflow(workflow, run_row: WorkflowRun, ctx: dict, db):
    """Execute the graph, record per-node results on the run."""
    import threading as _t
    from app.models import User
    user = db.query(User).get(workflow.user_id) or User(username="wf", id=workflow.user_id)

    nodes = json.loads(workflow.nodes_json or "[]")
    edges = json.loads(workflow.edges_json or "[]")
    results: dict = {}
    layers = _topo_layers(nodes, edges)

    for layer in layers:
        for n in layer:
            nid = n["id"]
            spec = get_node_spec(n.get("type", ""))
            if spec is None:
                results[nid] = {"status": "failed", "message": f"unknown node type: {n.get('type')}"}
                continue
            # a branch-False condition should skip downstream 'false' side;
            # skip nodes that are only reachable through a failed false-branch
            if not _reachable(nid, nodes, edges, results, ctx):
                results[nid] = {"status": "skipped"}
                continue
            t0 = time.time()
            try:
                out = spec["fn"](ctx, n.get("params", {}), db, user)
                # record condition branch outcome so _reachable can skip sides
                if spec.get("branch"):
                    ctx.setdefault("_branches", {})[nid] = out.get("result", False)
                results[nid] = {"status": "success", "ms": int((time.time() - t0) * 1000),
                                "message": json.dumps(out)[:400]}
            except Exception as e:
                results[nid] = {"status": "failed", "ms": int((time.time() - t0) * 1000),
                                "message": str(e)[:400]}
                run_row.status = "failed"

    run_row.node_results_json = json.dumps(results)
    run_row.status = "failed" if run_row.status == "failed" else "success"
    from datetime import datetime
    run_row.finished_at = datetime.utcnow()
    db.commit()
    return results


def _reachable(nid, nodes, edges, results, ctx) -> bool:
    """True unless every path from a start node leads through a false-branch
    whose outcome is recorded as False."""
    branches = ctx.get("_branches", {})
    # find incoming edges
    preds = [e for e in edges if e["to"] == nid]
    if not preds:
        return True
    for e in preds:
        handle = e.get("fromHandle")
        if handle == "false" and branches.get(e["from"]) is False:
            continue  # this edge is disabled
        if handle == "true" and branches.get(e["from"]) is True:
            return True
        if handle in ("true", "false"):
            continue  # other branch side, can't confirm yet
        if results.get(e["from"], {}).get("status") in ("success", "skipped"):
            return True
    return False


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------
def trigger_workflow(workflow_id: int, triggered_by: str, ctx: dict | None = None) -> int:
    """Start a run in a background thread. Returns the run id."""
    import threading
    from datetime import datetime
    from app.models import Workflow, WorkflowRun
    from app import models as M

    db = SessionLocal()
    try:
        wf = db.query(Workflow).get(workflow_id)
        if not wf:
            raise ValueError("workflow not found")
        run = WorkflowRun(workflow_id=wf.id, user_id=wf.user_id,
                          triggered_by=triggered_by, status="running")
        db.add(run); db.commit(); db.refresh(run)
        run_id = run.id
    finally:
        db.close()

    def _bg():
        s = SessionLocal()
        try:
            w2 = s.query(M.Workflow).get(wf.id)
            r2 = s.query(M.WorkflowRun).get(run_id)
            run_workflow(w2, r2, ctx or {}, s)
        except Exception as e:
            print(f"[workflow] run {run_id} crashed: {e}")
        finally:
            s.close()
        # record last run on the workflow
        s2 = SessionLocal()
        try:
            w3 = s2.query(M.Workflow).get(wf.id)
            w3.last_run_at = datetime.utcnow()
            s2.commit()
        finally:
            s2.close()

    threading.Thread(target=_bg, daemon=True).start()
    return run_id


# convenience for the router
def list_node_types() -> list[dict]:
    out = []
    for t, s in NODE_TYPES.items():
        out.append({
            "type": t, "label": s["label"], "desc": s.get("desc", ""),
            "trigger": s.get("trigger", False), "branch": s.get("branch"),
            "params": s.get("params", []),
        })
    return out
