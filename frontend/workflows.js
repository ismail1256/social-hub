/* ============ n8n-style workflow editor ============
   Views: workflowList() and workflowEditor(id)
   Canvas: pointer-drag nodes, tap/drag ports to connect, pan + pinch-zoom.
   Talks to /api/workflows (backend app/services/workflow_engine.py).
*/

const NODE_COLORS = {
  trigger: "trigger", ai_content: "ai", upload: "upload",
  poll_comments: "comment", post_replies: "comment", condition: "condition",
};
const NODE_ICONS = {
  manual_trigger: "▶", webhook_trigger: "⚡", ai_content: "✦", upload: "⇪",
  poll_comments: "◎", post_replies: "✓", condition: "?",
};
const NODE_SUB = {
  manual_trigger: "you start it", webhook_trigger: "POST /webhook/{id}",
  ai_content: "Agnes writes titles + captions + tags", upload: "publish to platforms",
  poll_comments: "new comments → AI drafts", post_replies: "send approved replies",
  condition: "branch on a value",
};

let NODE_TYPES = [];      // specs from the backend
let wf = null;            // current workflow being edited
let selNode = null;       // selected node id
let selEdge = null;

/* --- canvas transform --- */
const view = { scale: 1, x: 0, y: 0 };
let linkFrom = null;      // {nodeId, handle, x, y} while drawing an edge

async function ensureNodeTypes() {
  if (NODE_TYPES.length) return NODE_TYPES;
  NODE_TYPES = await api("/api/workflows/node-types");
  return NODE_TYPES;
}

/* ================================================================ */
/*  List view                                                      */
/* ================================================================ */
async function viewWorkflows() {
  $("#screen").innerHTML = `
    <div class="section-title">Workflows</div>
    <button class="btn" id="wfNew">＋ New Workflow</button>
    <div id="wfList"><div class="empty">Loading…</div></div>`;
  $("#wfNew").onclick = async () => {
    const wfObj = await api("/api/workflows", {
      method: "POST",
      body: JSON.stringify({ name: "My Automation", trigger_type: "manual",
        nodes: [{ id: "n1", type: "manual_trigger", x: 80, y: 160, params: {} }],
        edges: [] }),
    });
    openEditor(wfObj.id);
  };
  loadWfList();
}

async function loadWfList() {
  const el = $("#wfList");
  if (!el) return;
  try {
    const wfs = await api("/api/workflows");
    if (!wfs.length) { el.innerHTML = `<div class="empty">No workflows yet.<br>Create one to automate
      uploads, AI comments & more.</div>`; return; }
    el.innerHTML = wfs.map((w) => `
      <div class="wf-card">
        <div class="wf-card-top">
          <div class="wf-card-name">${esc(w.name)}</div>
          <label class="wf-switch" title="active">
            <input type="checkbox" data-act="${w.id}" ${w.active ? "checked" : ""}>
            <span class="sl"></span>
          </label>
        </div>
        <div class="wf-card-meta">
          <span>⚙ ${esc(w.trigger_type)}${w.trigger_type === "interval" ? " every " + w.interval_minutes + " min" : ""}</span>
          <span>${w.nodes.length} nodes</span>
          <span class="badge ${w.last_status === "success" ? "ok" : w.last_status === "failed" ? "off" : ""}">
            ${w.last_status || "never run"}</span>
        </div>
        <div class="wf-card-actions">
          <button class="btn small" data-open="${w.id}">Open</button>
          <button class="btn small ghost" data-run="${w.id}">▶ Run Now</button>
          <button class="btn small danger" data-del="${w.id}">Delete</button>
        </div>
      </div>`).join("");
    el.querySelectorAll("[data-open]").forEach((b) => b.onclick = () => openEditor(b.dataset.open));
    el.querySelectorAll("[data-del]").forEach((b) => b.onclick = async () => {
      if (!confirm("Delete this workflow?")) return;
      await api("/api/workflows/" + b.dataset.del, { method: "DELETE" });
      toast("Deleted", "ok"); loadWfList();
    });
    el.querySelectorAll("[data-run]").forEach((b) => b.onclick = async () => {
      const r = await api(`/api/workflows/${b.dataset.run}/run`, { method: "POST" });
      toast("Started run #" + r.run_id, "ok");
      setTimeout(() => { loadWfList(); switchView("workflows"); }, 2500);
    });
    el.querySelectorAll("[data-act]").forEach((c) => c.onchange = async () => {
      const id = c.dataset.act;
      const w = await api("/api/workflows/" + id);
      w.active = c.checked;
      await api("/api/workflows/" + id, { method: "PUT", body: JSON.stringify({ active: c.checked }) });
      toast(c.checked ? "Activated" : "Paused", "ok");
    });
  } catch (e) { toast(e.message, "err"); }
}

/* ================================================================ */
/*  Canvas editor                                                  */
/* ================================================================ */
async function openEditor(id) {
  await ensureNodeTypes();
  const w = await api("/api/workflows/" + id);
  wf = { ...w };
  selNode = null; selEdge = null;
  // centre view
  view.scale = 0.8; view.x = 40; view.y = 10;
  renderEditor();
}

function renderEditor() {
  const triggerOpts = [
    ["manual", "Manual (tap Run)"],
    ["interval", `Every ${wf.interval_minutes || 15} min`],
    ["webhook", "Webhook URL"],
  ];
  $("#screen").innerHTML = `
    <div class="wf-toolbar">
      <button class="btn small ghost" id="wfBack">←</button>
      <input class="wf-name" id="wfName" value="${esc(wf.name)}">
      <button class="btn small" id="wfRun">▶ Run</button>
      <button class="btn small ghost" id="wfSave">Save</button>
    </div>

    <div class="wf-toolbar" style="gap:8px">
      <span style="font-size:12px;color:var(--txt-dim)">Trigger:</span>
      <select id="wfTrig" style="flex:1">
        ${triggerOpts.map(([v, l]) => `<option value="${v}" ${wf.trigger_type === v ? "selected" : ""}>${l}</option>`).join("")}
      </select>
      <input id="wfMin" type="number" min="1" value="${wf.interval_minutes || 15}"
             style="width:70px" placeholder="min" ${wf.trigger_type !== "interval" ? "disabled" : ""}>
      <label style="font-size:12px;color:var(--txt-dim);display:flex;align-items:center;gap:6px">
        active
        <label class="wf-switch" style="transform:scale(.8)">
          <input type="checkbox" id="wfActive" ${wf.active ? "checked" : ""}><span class="sl"></span>
        </label>
      </label>
    </div>

    ${wf.trigger_type === "webhook" ? `<div class="card" style="font-size:12px">
        <b>Webhook URL</b><br>
        <code style="word-break:break-all">${location.origin}/api/workflows/webhook/${wf.id}</code><br>
        <span style="color:var(--txt-dim)">POST JSON to this URL → payload lands in the trigger node.</span>
      </div>` : ""}

    <div class="wf-palette" id="wfPal"></div>

    <div class="wf-canvas-wrap" id="wfWrap">
      <div class="wf-canvas" id="wfCanvas">
        <div class="wf-world" id="wfWorld">
          <svg class="wf-svg" id="wfSvg"></svg>
          <div id="wfNodes"></div>
        </div>
      </div>
      <div class="wf-zoom">
        <button id="wfZin">＋</button><button id="wfZout">－</button><button id="wfZfit">⤢</button>
      </div>
      <div class="wf-config" id="wfCfg" style="display:none"></div>
    </div>

    <div class="section-title" style="margin-top:10px">Executions</div>
    <div id="wfRuns"><div class="empty">Run the workflow to see results</div></div>`;

  buildPalette();
  applyView();
  wireEditor();
  refreshRuns();
}

function buildPalette() {
  const pal = $("#wfPal");
  pal.innerHTML = NODE_TYPES.filter((t) => !t.trigger || t.type === "manual_trigger")
    .map((t) => `<div class="wf-pal-item" data-pal="${t.type}">
        <span class="icn">${NODE_ICONS[t.type] || "•"}</span>
        <span>${esc(t.label)}</span><small>${esc(t.desc || "")}</small>
      </div>`).join("");
  pal.querySelectorAll("[data-pal]").forEach((el) => {
    el.onclick = () => addNode(el.dataset.pal);
    // drag from palette to canvas (desktop)
    el.addEventListener("pointerdown", (e) => {
      const start = { x: e.clientX, y: e.clientY, type: el.dataset.pal };
      const move = (ev) => {
        const dx = ev.clientX - start.x, dy = ev.clientY - start.y;
        if (Math.hypot(dx, dy) > 8) start.moved = true;
      };
      const up = async (ev) => {
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up);
        if (start.moved) {
          const wrap = $("#wfWrap").getBoundingClientRect();
          const wx = (ev.clientX - wrap.left - view.x) / view.scale;
          const wy = (ev.clientY - wrap.top - view.y) / view.scale;
          addNode(start.type, wx, wy);
        }
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
    });
  });
}

function nextId(prefix) {
  let n = 1; const ids = new Set(wf.nodes.map((x) => x.id));
  while (ids.has(prefix + n)) n++;
  return prefix + n;
}

function addNode(type, wx, wy) {
  const spec = NODE_TYPES.find((t) => t.type === type);
  // only one trigger node per workflow
  if (spec?.trigger && wf.nodes.some((n) => n.type === "manual_trigger" || n.type === "webhook_trigger")) {
    toast("Only one trigger per workflow", "err"); return;
  }
  const wrap = $("#wfWrap").getBoundingClientRect();
  if (wx == null) {
    wx = (wrap.width / 2 - view.x) / view.scale - 60;
    wy = (wrap.height / 2 - view.y) / view.scale - 40;
  }
  // default params
  const params = {};
  (spec?.params || []).forEach((p) => { if (p.default != null) params[p.key] = p.default; });
  wf.nodes.push({ id: nextId("n"), type, x: Math.round(wx), y: Math.round(wy), params });
  renderNodes(); renderEdges();
}

/* ---- node + edge DOM ---- */
function renderNodes() {
  const layer = $("#wfNodes");
  if (!layer) return;
  layer.innerHTML = "";
  wf.nodes.forEach((n) => {
    const spec = NODE_TYPES.find((t) => t.type === n.type);
    const el = document.createElement("div");
    el.className = "wf-node ty-" + (NODE_COLORS[n.type] || "ai") + (selNode === n.id ? " sel" : "");
    el.dataset.id = n.id;
    el.style.left = n.x + "px"; el.style.top = n.y + "px";
    const branchPorts = n.type === "condition"
      ? `<span class="wf-port out out-true" data-port="true"></span>
         <span class="wf-port out out-false" data-port="false"></span>`
      : "";
    el.innerHTML = `
      <div class="wf-node-head">
        <div class="wf-node-icn">${NODE_ICONS[n.type] || "•"}</div>
        <div class="wf-node-ttl">${esc(spec?.label || n.type)}</div>
      </div>
      <div class="wf-node-sub">${esc(NODE_SUB[n.type] || "")}</div>
      ${n.type !== "manual_trigger" && n.type !== "webhook_trigger" ? '<span class="wf-port in" data-port="in"></span>' : ""}
      ${branchPorts}
      ${spec?.branch ? "" : n.type !== "manual_trigger" ? `<span class="wf-port out" data-port="out"></span>` : ""}
    `;
    layer.appendChild(el);
  });
  wireNodes();
}

function renderEdges() {
  const svg = $("#wfSvg");
  if (!svg) return;
  svg.innerHTML = "";
  const NS = "http://www.w3.org/2000/svg";
  wf.edges.forEach((e) => {
    const [d, hint] = edgePath(e);
    const p = document.createElementNS(NS, "path");
    p.setAttribute("d", d);
    p.setAttribute("class", "wf-edge" + (selEdge === e.id ? " sel-edge" : ""));
    p.dataset.id = e.id;
    // wide invisible hit path
    const hit = document.createElementNS(NS, "path");
    hit.setAttribute("d", d);
    hit.setAttribute("stroke", "transparent");
    hit.setAttribute("stroke-width", "18");
    hit.style.pointerEvents = "stroke";
    hit.addEventListener("pointerdown", (ev) => { ev.stopPropagation(); selectEdge(e.id); });
    svg.appendChild(hit); svg.appendChild(p);
  });
}

function portPos(nid, handle) {
  const n = wf.nodes.find((x) => x.id === nid);
  if (!n) return [0, 0];
  const el = document.querySelector(`.wf-node[data-id="${nid}"]`);
  const w = el ? el.offsetWidth : 140, h = el ? el.offsetHeight : 54;
  if (handle === "in") return [n.x, n.y + h / 2];
  if (handle === "true") return [n.x + w, n.y + h - 12];
  if (handle === "false") return [n.x + w, n.y + 12];
  return [n.x + w, n.y + h / 2]; // default out
}

function edgePath(e) {
  const [sx, sy] = portPos(e.from, e.fromHandle || "out");
  const [tx, ty] = portPos(e.to, "in");
  const dx = Math.max(48, Math.abs(tx - sx) / 2);
  return [`M ${sx} ${sy} C ${sx + dx} ${sy}, ${tx - dx} ${ty}, ${tx} ${ty}`];
}

/* ---- pointer interactions: node drag, port link, pan, pinch ---- */
function wireNodes() {
  const layer = $("#wfNodes");
  const wrap = $("#wfWrap");
  const pointers = new Map();
  let pan = null, pinch = null, nodeDrag = null;

  layer.addEventListener("pointerdown", (e) => {
    const port = e.target.closest(".wf-port");
    const nodeEl = e.target.closest(".wf-node");
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });

    if (port && e.target.dataset.port !== "in") {
      // start link from an output port
      const nid = nodeEl.dataset.id;
      const handle = port.dataset.port;
      const [px, py] = portPos(nid, handle);
      linkFrom = { nodeId: nid, handle, x: px, y: py };
      port.classList.add("linkable");
      selectNode(nid);
      e.stopPropagation();
    } else if (nodeEl && !port) {
      const nid = nodeEl.dataset.id;
      const n = wf.nodes.find((x) => x.id === nid);
      nodeDrag = { n, startX: e.clientX, startY: e.clientY, ox: n.x, oy: n.y, moved: false };
      selectNode(nid);
      nodeEl.classList.add("dragging");
      e.stopPropagation();
    } else {
      // background: pan (1 pointer) or pinch (2)
      if (pointers.size === 2) {
        const p = [...pointers.values()];
        pinch = { d0: Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y),
                  s0: view.scale, mx: (p[0].x + p[1].x) / 2, my: (p[0].y + p[1].y) / 2 };
        pan = null;
      } else {
        pan = { startX: e.clientX, startY: e.clientY, vx: view.x, vy: view.y };
        selectNode(null); selectEdge(null);
      }
    }
  });

  const onMove = (e) => {
    if (pointers.has(e.pointerId)) pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch && pointers.size >= 2) {
      const p = [...pointers.values()];
      const d = Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y);
      const ns = Math.min(2.5, Math.max(0.3, pinch.s0 * d / pinch.d0));
      const r = wrap.getBoundingClientRect();
      const mx = (p[0].x + p[1].x) / 2 - r.left, my = (p[0].y + p[1].y) / 2 - r.top;
      view.x = mx - (mx - view.x) * (ns / view.scale);
      view.y = my - (my - view.y) * (ns / view.scale);
      view.scale = ns;
      applyView(); renderEdges();
      return;
    }
    if (nodeDrag) {
      const n = nodeDrag.n;
      n.x = Math.round(nodeDrag.ox + (e.clientX - nodeDrag.startX) / view.scale);
      n.y = Math.round(nodeDrag.oy + (e.clientY - nodeDrag.startY) / view.scale);
      nodeDrag.moved = true;
      const el = document.querySelector(`.wf-node[data-id="${n.id}"]`);
      if (el) { el.style.left = n.x + "px"; el.style.top = n.y + "px"; }
      renderEdges();
    } else if (pan && pointers.has(e.pointerId)) {
      view.x = pan.vx + (e.clientX - pan.startX);
      view.y = pan.vy + (e.clientY - pan.startY);
      applyView();
    }
    // live link line
    if (linkFrom) {
      const r = wrap.getBoundingClientRect();
      const wx = (e.clientX - r.left - view.x) / view.scale;
      const wy = (e.clientY - r.top - view.y) / view.scale;
      const [d] = [`M ${linkFrom.x} ${linkFrom.y} C ${linkFrom.x + 60} ${linkFrom.y}, ${wx - 60} ${wy}, ${wx} ${wy}`];
      const svg = $("#wfSvg");
      let hint = svg.querySelector(".wf-edge-hint");
      if (!hint) {
        hint = document.createElementNS("http://www.w3.org/2000/svg", "path");
        hint.setAttribute("class", "wf-edge-hint");
        svg.appendChild(hint);
      }
      hint.setAttribute("d", d);
    }
  };

  const onUp = (e) => {
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    // complete link
    if (linkFrom) {
      const el = document.elementFromPoint(e.clientX, e.clientY);
      const inPort = el?.closest?.(".wf-port.in") || el?.closest?.('.wf-port[data-port="in"]');
      if (inPort) {
        const toId = inPort.closest(".wf-node")?.dataset.id;
        if (toId && toId !== linkFrom.nodeId) {
          const exists = wf.edges.some((ed) =>
            ed.from === linkFrom.nodeId && ed.to === toId &&
            (ed.fromHandle || "out") === (linkFrom.handle || "out"));
          if (!exists) {
            wf.edges.push({ id: nextId("e"), from: linkFrom.nodeId,
                            fromHandle: linkFrom.handle === "out" ? "out" : linkFrom.handle,
                            to: toId });
            renderEdges();
            toast("Connected", "ok");
          }
        }
      }
      $("#wfSvg").querySelector(".wf-edge-hint")?.remove();
      linkFrom = null;
    }
    if (nodeDrag) {
      if (!nodeDrag.moved) {
        // it was a tap -> open config
        openConfig(nodeDrag.n.id);
      }
      const el = document.querySelector(`.wf-node[data-id="${nodeDrag.n.id}"]`);
      el?.classList.remove("dragging");
      nodeDrag = null;
    }
    pan = null;
  };

  layer.addEventListener("pointermove", onMove);
  layer.addEventListener("pointerup", onUp);
  layer.addEventListener("pointercancel", onUp);
  layer.addEventListener("pointerleave", onUp);

  // wheel zoom (desktop)
  wrap.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = wrap.getBoundingClientRect();
    const mx = e.clientX - r.left, my = e.clientY - r.top;
    const ns = Math.min(2.5, Math.max(0.3, view.scale * (e.deltaY < 0 ? 1.1 : 0.9)));
    view.x = mx - (mx - view.x) * (ns / view.scale);
    view.y = my - (my - view.y) * (ns / view.scale);
    view.scale = ns;
    applyView();
  }, { passive: false });

  $("#wfZin").onclick = () => { view.scale = Math.min(2.5, view.scale * 1.2); applyView(); };
  $("#wfZout").onclick = () => { view.scale = Math.max(0.3, view.scale / 1.2); applyView(); };
  $("#wfZfit").onclick = () => { view.scale = 0.8; view.x = 40; view.y = 10; applyView(); };
}

function applyView() {
  const world = $("#wfWorld");
  if (world) world.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.scale})`;
}

function selectNode(id) {
  selNode = id; selEdge = null;
  document.querySelectorAll(".wf-node").forEach((el) =>
    el.classList.toggle("sel", el.dataset.id === id));
  renderEdges();
  if (id) openConfig(id); else $("#wfCfg")?.style.setProperty("display", "none");
}

function selectEdge(id) {
  selEdge = id; selNode = null;
  openEdgeConfig(id);
}

/* ---- config panel ---- */
function openConfig(nid) {
  const n = wf.nodes.find((x) => x.id === nid);
  const cfg = $("#wfCfg");
  if (!n || !cfg) return;
  const spec = NODE_TYPES.find((t) => t.type === n.type);
  if (!spec) return;

  let html = `<h3>${NODE_ICONS[n.type] || "•"} ${esc(spec.label)}
      <button class="wf-cfg-close" id="cfgClose">✕</button></h3>`;

  if (spec.trigger) {
    html += `<div class="wf-cfg-row"><label>Trigger</label>
      <select data-key="__trigger">
        <option value="manual" ${wf.trigger_type !== "webhook" ? "selected" : ""}>Manual</option>
        <option value="webhook" ${wf.trigger_type === "webhook" ? "selected" : ""}>Webhook</option>
      </select></div>`;
  }

  (spec.params || []).forEach((p) => {
    const val = n.params?.[p.key] ?? p.default ?? "";
    if (p.type === "select" && p.options) {
      html += `<div class="wf-cfg-row"><label>${esc(p.label)}</label>
        <select data-key="${p.key}">${p.options.map((o) =>
          `<option ${o === val ? "selected" : ""}>${o}</option>`).join("")}</select></div>`;
    } else if (p.type === "textarea") {
      html += `<div class="wf-cfg-row"><label>${esc(p.label)}</label>
        <textarea data-key="${p.key}">${esc(val)}</textarea></div>`;
    } else {
      html += `<div class="wf-cfg-row"><label>${esc(p.label)}</label>
        <input data-key="${p.key}" value="${esc(val)}" placeholder="${esc(p.label)}"></div>`;
    }
  });

  if (!spec.params?.length && !spec.trigger) {
    html += `<p style="font-size:12px;color:var(--txt-dim)">No settings — this node works on context data.</p>`;
  }
  html += `<button class="btn small danger" id="cfgDel" style="width:auto">Delete node</button>`;
  cfg.innerHTML = html;
  cfg.style.display = "block";

  cfg.querySelectorAll("[data-key]").forEach((inp) => {
    inp.onchange = () => {
      const k = inp.dataset.key;
      if (k === "__trigger") {
        wf.trigger_type = inp.value;
        cfg.querySelector("[data-key='__trigger']").onchange = null;
        // reflect on toolbar select if present
        const t = $("#wfTrig"); if (t) t.value = inp.value === "webhook" ? "webhook" : "manual";
        return;
      }
      n.params = n.params || {};
      n.params[k] = inp.value;
      toast("Saved to node", "ok");
    };
  });
  $("#cfgClose").onclick = () => { cfg.style.display = "none"; };
  $("#cfgDel").onclick = async () => {
    wf.nodes = wf.nodes.filter((x) => x.id !== nid);
    wf.edges = wf.edges.filter((ed) => ed.from !== nid && ed.to !== nid);
    cfg.style.display = "none";
    renderNodes(); renderEdges();
  };
}

function openEdgeConfig(eid) {
  const cfg = $("#wfCfg"); if (!cfg) return;
  const e = wf.edges.find((x) => x.id === eid);
  if (!e) return;
  const from = wf.nodes.find((n) => n.id === e.from);
  const to = wf.nodes.find((n) => n.id === e.to);
  cfg.innerHTML = `
    <h3>🔗 Connection <button class="wf-cfg-close" id="cfgClose">✕</button></h3>
    <p style="font-size:12px;color:var(--txt-dim)">${NODE_ICONS[from?.type] || "?"} ${esc(from?.label || from?.type || e.from)}
      <b style="color:var(--accent)">${esc(e.fromHandle || "out")}</b>
      → ${NODE_ICONS[to?.type] || "?"} ${esc(to?.label || to?.type || e.to)}</p>
    <button class="btn small danger" id="cfgDel" style="width:auto;margin-top:10px">Cut connection</button>`;
  cfg.style.display = "block";
  $("#cfgClose").onclick = () => { cfg.style.display = "none"; selEdge = null; renderEdges(); };
  $("#cfgDel").onclick = () => {
    wf.edges = wf.edges.filter((x) => x.id !== eid);
    cfg.style.display = "none"; selEdge = null;
    renderNodes(); renderEdges();
  };
}

/* ---- save / run ---- */
async function saveWf() {
  const body = {
    name: $("#wfName")?.value || wf.name,
    trigger_type: $("#wfTrig")?.value || wf.trigger_type,
    interval_minutes: parseInt($("#wfMin")?.value || wf.interval_minutes, 10),
    active: $("#wfActive")?.checked ?? wf.active,
    nodes: wf.nodes,
    edges: wf.edges,
  };
  const r = await api("/api/workflows/" + wf.id, { method: "PUT", body: JSON.stringify(body) });
  wf = { ...wf, ...r };
  return r;
}

async function runWf() {
  await saveWf();
  const r = await api(`/api/workflows/${wf.id}/run`, { method: "POST" });
  toast("Run #" + r.run_id + " started", "ok");
  pollRuns(r.run_id);
}

async function refreshRuns() {
  const el = $("#wfRuns");
  if (!el || !wf?.id) return;
  try {
    const runs = await api(`/api/workflows/${wf.id}/runs`);
    if (!runs.length) { el.innerHTML = `<div class="empty">No runs yet</div>`; return; }
    el.innerHTML = runs.slice(0, 8).map((r) => {
      const nodesHtml = Object.entries(r.nodes || {}).map(([nid, res]) => {
        const n = wf.nodes.find((x) => x.id === nid);
        const cls = res.status === "success" ? "st-ok" : res.status === "failed" ? "st-fail" : "st-skip";
        return `<div class="wf-run-node">
          <span>${NODE_ICONS[n?.type] || "•"} ${esc(n?.type || nid)}</span>
          <span class="${cls}">${res.status}${res.ms != null ? " · " + res.ms + "ms" : ""}</span>
        </div>`;
      }).join("");
      return `<div class="wf-run">
        <div class="wf-run-head">
          <span>Run #${r.id} · ${esc(r.triggered_by)} · ${esc((r.started_at || "").slice(0, 19))}</span>
          <span class="badge ${r.status === "success" ? "ok" : r.status === "failed" ? "off" : ""}">${r.status}</span>
        </div>
        ${nodesHtml}
      </div>`;
    }).join("");
  } catch (e) {}
}

function pollRuns(runId) {
  const t = setInterval(async () => {
    try {
      const runs = await api(`/api/workflows/${wf.id}/runs`);
      const r = runs.find((x) => x.id === runId);
      if (r && r.status !== "running") {
        clearInterval(t);
        toast(r.status === "success" ? "Workflow succeeded ✓" : "Workflow failed ✗",
              r.status === "success" ? "ok" : "err");
        refreshRuns();
      } else {
        $("#wfRuns").innerHTML =
          `<div class="empty"><span class="spin"></span> Run #${runId} in progress…</div>`;
      }
    } catch (e) {}
  }, 2000);
}

function wireEditor() {
  $("#wfBack").onclick = () => switchView("workflows");
  $("#wfSave").onclick = async () => {
    try { await saveWf(); toast("Workflow saved", "ok"); }
    catch (e) { toast(e.message, "err"); }
  };
  $("#wfRun").onclick = async () => {
    try { await runWf(); } catch (e) { toast(e.message, "err"); }
  };
  $("#wfTrig")?.addEventListener("change", () => {
    $("#wfMin").disabled = $("#wfTrig").value !== "interval";
    wf.trigger_type = $("#wfTrig").value;
  });
  $("#wfName").onchange = () => { wf.name = $("#wfName").value; };
}
