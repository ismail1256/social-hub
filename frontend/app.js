/* Social Hub PWA - vanilla JS, no build step.
   Views: dashboard, connect, upload, comments
   Talks to the FastAPI backend on the same origin (/api/...).
*/

const API = ""; // same-origin (backend serves the PWA at /)
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const PLATFORM_META = {
  youtube:   { label: "YouTube",   icon: "Y", color: "youtube" },
  tiktok:    { label: "TikTok",    icon: "T", color: "tiktok" },
  instagram: { label: "Instagram", icon: "IG", color: "instagram" },
};
const PLATFORMS = Object.keys(PLATFORM_META);

let aiStatus = { ok: false, msg: "" };

/* ------------------------------------------------------------------ */
/* helpers                                                            */
/* ------------------------------------------------------------------ */
async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    headers: opts.body instanceof FormData ? {} : { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try { const j = await res.json(); msg = j.detail || JSON.stringify(j); } catch {}
    throw new Error(msg);
  }
  return res.json();
}

function toast(msg, kind = "") {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast show " + kind;
  clearTimeout(t._h);
  t._h = setTimeout(() => (t.className = "toast"), 3200);
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* ------------------------------------------------------------------ */
/* AI pill                                                            */
/* ------------------------------------------------------------------ */
function paintAiPill() {
  const dot = $("#aiDot"), lbl = $("#aiLabel");
  dot.className = "dot " + (aiStatus.ok ? "ok" : aiStatus.msg ? "warn" : "off");
  lbl.textContent = aiStatus.ok ? "AI on" : (aiStatus.msg ? "AI off" : "AI…");
}

/* ------------------------------------------------------------------ */
/* views                                                              */
/* ------------------------------------------------------------------ */
function viewDashboard() {
  $("#screen").innerHTML = `
    <div class="section-title">Overview</div>
    <div class="grid-2">
      <div class="card stat-card"><div class="stat-num" id="stPlat">–</div><div class="stat-lbl">Platforms</div></div>
      <div class="card stat-card"><div class="stat-num" id="stPend">–</div><div class="stat-lbl">Pending Replies</div></div>
    </div>
    <div class="card">
      <h2>Connected</h2>
      <div id="dashPlats"><div class="empty">Loading…</div></div>
    </div>
    <div class="card">
      <h2>Recent Uploads</h2>
      <div id="dashJobs"><div class="empty">No uploads yet</div></div>
    </div>
    <button class="btn" id="dashRefresh">↻ Refresh</button>
  `;
  loadDashboard();
  $("#dashRefresh").onclick = loadDashboard;
}

async function loadDashboard() {
  try {
    const d = await api("/api/dashboard/overview");
    aiStatus = { ok: d.agnes_connected, msg: d.agnes_msg };
    paintAiPill();

    $("#stPlat").textContent = d.connected_platforms.length;
    $("#stPend").textContent = d.pending_replies;

    const platEl = $("#dashPlats");
    platEl.innerHTML = d.connected_platforms.length
      ? d.platform_details.map((p) =>
          `<div class="p-row">
             <div class="p-icon ${p.platform}">${PLATFORM_META[p.platform].icon}</div>
             <div class="p-meta">
               <div class="p-name">${PLATFORM_META[p.platform].label}</div>
               <div class="p-handle">${esc(p.handle || "")}</div>
             </div>
             <span class="badge ok">Connected</span>
           </div>`).join("")
      : `<div class="empty">No platforms connected yet.<br>Tap “Connect” below.</div>`;

    const jobsEl = $("#dashJobs");
    jobsEl.innerHTML = d.recent_jobs.length
      ? d.recent_jobs.map((j) =>
          `<div class="j-item">
             <span class="j-file">${esc(j.filename)}</span>
             <span class="badge ${j.status === "done" ? "ok" : j.status === "failed" ? "off" : ""}">${j.status}</span>
           </div>`).join("")
      : `<div class="empty">No uploads yet</div>`;
  } catch (e) {
    toast("Backend unreachable: " + e.message, "err");
  }
}

/* ------------------------------------------------------------------ */
function viewConnect() {
  $("#screen").innerHTML = `
    <div class="section-title">Connect Accounts</div>
    ${PLATFORMS.map((p) => {
      const m = PLATFORM_META[p];
      return `
        <div class="card">
          <div class="p-row" style="margin:0">
            <div class="p-icon ${p}">${m.icon}</div>
            <div class="p-meta">
              <div class="p-name">${m.label}</div>
              <div class="p-handle" id="h-${p}">Not connected</div>
            </div>
            <span class="badge off" id="b-${p}">Off</span>
          </div>
          <div style="display:flex;gap:8px;margin-top:12px">
            <button class="btn small" data-connect="${p}">Connect</button>
            <button class="btn small danger" data-disconnect="${p}">Disconnect</button>
          </div>
        </div>`;
    }).join("")}
    <div class="card" style="font-size:12px;color:var(--txt-dim);line-height:1.7">
      <b>Setup needed (one-time):</b>
      <br>• YouTube → Google Cloud Console OAuth client
      <br>• TikTok → TikTok for Developers app (key/secret)
      <br>• Instagram → Meta app (Graph API)
      <br>Put keys in <code>backend/.env</code>, then restart the server.
    </div>
  `;

  // wire buttons
  $$("[data-connect]").forEach((b) => (b.onclick = () => startConnect(b.dataset.connect)));
  $$("[data-disconnect]").forEach((b) =>
    (b.onclick = async () => {
      try {
        await api("/api/accounts/disconnect/" + b.dataset.disconnect, { method: "DELETE" });
        toast("Disconnected", "ok");
        refreshConnectStatus();
      } catch (e) { toast(e.message, "err"); }
    })
  );

  refreshConnectStatus();
}

async function startConnect(platform) {
  try {
    const r = await api("/api/accounts/connect/" + platform, { method: "POST" });
    if (r.url) window.location.href = r.url;
    else toast("No OAuth URL returned", "err");
  } catch (e) {
    toast(e.message || "Connect failed", "err");
  }
}

async function refreshConnectStatus() {
  try {
    const s = await api("/api/accounts/status");
    for (const p of PLATFORMS) {
      const el = s[p];
      if (el?.connected) {
        $("#b-" + p)?.classList.replace("off", "ok");
        if ($("#b-" + p)) $("#b-" + p).textContent = "On";
        $("#h-" + p).textContent = el.handle || "Connected";
      } else {
        const b = $("#b-" + p);
        if (b) { b.classList.remove("ok"); b.classList.add("off"); b.textContent = "Off"; }
        $("#h-" + p).textContent = "Not connected";
      }
    }
  } catch (e) {}
}

/* ------------------------------------------------------------------ */
let aiContentCache = {};
function viewUpload() {
  $("#screen").innerHTML = `
    <div class="section-title">One-Click Multi-Upload</div>
    <div class="card">
      <h2>Video</h2>
      <label>File (MP4/MOV/WEBM, ≤500MB)</label>
      <input type="file" id="uFile" accept="video/*" />
      <label>Title</label>
      <input type="text" id="uTitle" placeholder="My epic video" />
      <label>Description</label>
      <textarea id="uDesc" placeholder="What is this video about?"></textarea>

      <label style="margin-top:14px">Publish to</label>
      <div class="chips" id="uPlats">
        ${PLATFORMS.map((p) =>
          `<label class="chip"><input type="checkbox" value="${p}" checked />
           ${PLATFORM_META[p].label}</label>`).join("")}
      </div>

      <button class="btn ghost small" id="uGen" style="margin-top:14px;width:100%">
        ✦ Generate AI Content
      </button>

      <div id="uAiPreview"></div>

      <button class="btn" id="uPublish" style="margin-top:14px">
        🚀 Publish Now
      </button>
    </div>
  `;

  $("#uGen").onclick = generateContent;
  $("#uPublish").onclick = publishNow;
  $("#uPlats").addEventListener("change", () => {});
}

function selectedPlatforms() {
  return $$("#uPlats input:checked").map((i) => i.value);
}

async function generateContent() {
  const title = $("#uTitle").value.trim() || "Untitled";
  const desc = $("#uDesc").value.trim() || "(no description)";
  const platforms = selectedPlatforms();
  if (!platforms.length) return toast("Pick at least one platform", "err");

  const btn = $("#uGen");
  btn.disabled = true;
  btn.innerHTML = '<span class="spin"></span> Generating…';
  try {
    const r = await api("/api/uploads/preview-content", {
      method: "POST",
      body: JSON.stringify({
        video_title: title, video_description: desc, platforms,
      }),
    });
    aiContentCache = r.content || {};
    renderAiPreview(aiContentCache);
  } catch (e) {
    toast("AI content: " + e.message, "err");
  } finally {
    btn.disabled = false;
    btn.innerHTML = "✦ Generate AI Content";
  }
}

function renderAiPreview(content) {
  const el = $("#uAiPreview");
  if (!content || !Object.keys(content).length) {
    el.innerHTML = `<div class="empty" style="margin-top:10px">No AI content yet</div>`;
    return;
  }
  el.innerHTML = PLATFORMS.filter((p) => content[p]).map((p) => {
    const c = content[p];
    let fields = "";
    if (p === "youtube") {
      fields =
        `<div class="ai-field"><label>YouTube Title</label><input type="text" data-plat="youtube" data-key="title" value="${esc(c.title)}"></div>
         <div class="ai-field"><label>Description</label><textarea data-plat="youtube" data-key="description">${esc(c.description)}</textarea></div>
         <div class="ai-field"><label>Tags (comma)</label><input type="text" data-plat="youtube" data-key="tags" value="${esc((c.tags||[]).join(","))}"></div>`;
    } else if (p === "tiktok") {
      fields =
        `<div class="ai-field"><label>Caption</label><textarea data-plat="tiktok" data-key="caption">${esc(c.caption||"")}</textarea></div>
         <div class="ai-field"><label>Hashtags</label><input type="text" data-plat="tiktok" data-key="hashtags" value="${esc((c.hashtags||[]).join(" "))}"></div>`;
    } else {
      fields =
        `<div class="ai-field"><label>Caption</label><textarea data-plat="instagram" data-key="caption">${esc(c.caption||"")}</textarea></div>
         <div class="ai-field"><label>Hashtags</label><input type="text" data-plat="instagram" data-key="hashtags" value="${esc((c.hashtags||[]).join(" "))}"></div>`;
    }
    return `<div class="ai-box">
              <h3>${PLATFORM_META[p].label}</h3>
              ${fields}
            </div>`;
  }).join("");

  // wire editable fields back into cache
  $$("#uAiPreview [data-plat]").forEach((inp) => {
    inp.onchange = () => {
      const { plat, key } = inp.dataset;
      if (!aiContentCache[plat]) aiContentCache[plat] = {};
      let v = inp.value;
      if (key === "tags" || key === "hashtags")
        v = v.split(/[\s,]+/).filter(Boolean);
      aiContentCache[plat][key] = v;
    };
  });
}

async function publishNow() {
  const file = $("#uFile").files[0];
  if (!file) return toast("Choose a video file", "err");
  const platforms = selectedPlatforms();
  if (!platforms.length) return toast("Pick at least one platform", "err");

  const fd = new FormData();
  fd.append("video", file);
  fd.append("platforms", platforms.join(","));
  fd.append("content", JSON.stringify(aiContentCache));

  const btn = $("#uPublish");
  btn.disabled = true;
  btn.innerHTML = '<span class="spin"></span> Uploading…';
  try {
    const r = await api("/api/uploads/publish", { method: "POST", body: fd });
    toast("Upload started! Job #" + r.job_id, "ok");
    pollJob(r.job_id, btn);
  } catch (e) {
    toast("Upload failed: " + e.message, "err");
    btn.disabled = false;
    btn.innerHTML = "🚀 Publish Now";
  }
}

async function pollJob(jobId, btn) {
  const timer = setInterval(async () => {
    try {
      const s = await api("/api/uploads/status/" + jobId);
      const okCount = Object.values(s.results || {}).filter((r) => r.status === "ok").length;
      btn.innerHTML = `Uploading… ${okCount}/${Object.keys(s.results||{}).length || "…"} done`;
      if (["done", "partial", "failed"].includes(s.status)) {
        clearInterval(timer);
        btn.disabled = false;
        btn.innerHTML = "🚀 Publish Now";
        const detail = Object.entries(s.results || {})
          .map(([p, r]) => `${PLATFORM_META[p]?.label || p}: ${r.status === "ok" ? "✓" : "✗ " + (r.reason||"").slice(0,60)}`).join(" • ");
        toast(s.status === "done" ? "All uploads succeeded!" : "Finished: " + detail, s.status === "done" ? "ok" : "");
        loadDashboard();
      }
    } catch (e) { /* backend briefly down, keep polling */ }
  }, 4000);
}

/* ------------------------------------------------------------------ */
function viewComments() {
  $("#screen").innerHTML = `
    <div class="section-title">AI Comments</div>
    <div class="card">
      <h2>Poll for New Comments</h2>
      <p style="font-size:12px;color:var(--txt-dim);margin-bottom:10px">
        Fetches latest comments from all connected platforms, drafts AI replies.
        Set <code>AUTO_POST_REPLIES=1</code> in .env to auto-post; otherwise
        replies appear below for you to approve.
      </p>
      <button class="btn" id="cPoll">📡 Poll &amp; Generate</button>
    </div>

    <div class="card">
      <h2>Pending Approvals</h2>
      <div id="cPending"><div class="empty">None yet</div></div>
    </div>

    <div class="card">
      <h2>Recently Posted</h2>
      <div id="cHistory"><div class="empty">None yet</div></div>
    </div>
  `;

  $("#cPoll").onclick = doPoll;
  refreshComments();
}

async function doPoll() {
  const btn = $("#cPoll");
  btn.disabled = true;
  btn.innerHTML = '<span class="spin"></span> Polling…';
  try {
    const s = await api("/api/comments/poll", { method: "POST" });
    toast(`${s.new_replies} new AI replies generated`, "ok");
    refreshComments();
  } catch (e) {
    toast("Poll failed: " + e.message, "err");
  } finally {
    btn.disabled = false;
    btn.innerHTML = "📡 Poll & Generate";
  }
}

function commentCard(c, showApprove) {
  return `<div class="c-item">
    <div class="c-head">
      <span class="c-user">${esc(c.commenter)}</span>
      <span class="c-plat">${PLATFORM_META[c.platform]?.label || c.platform}</span>
    </div>
    <div class="c-text">${esc(c.comment)}</div>
    <div class="c-reply">✦ ${esc(c.ai_reply)}</div>
    ${showApprove ? `
      <div class="c-actions">
        <button class="btn small success" data-approve="${c.id}">✓ Approve & Post</button>
      </div>` : ""}
  </div>`;
}

async function refreshComments() {
  try {
    const [pending, history] = await Promise.all([
      api("/api/comments/pending"),
      api("/api/comments/history"),
    ]);
    $("#cPending").innerHTML = pending.length
      ? pending.map((c) => commentCard(c, true)).join("")
      : `<div class="empty">No pending replies</div>`;
    $("#cHistory").innerHTML = history.length
      ? history.map((c) => commentCard(c, false)).join("")
      : `<div class="empty">No posted replies</div>`;

    $$("[data-approve]").forEach((b) =>
      (b.onclick = async () => {
        b.disabled = true;
        try {
          const r = await api("/api/comments/" + b.dataset.approve + "/approve", { method: "POST" });
          if (r.ok) { toast("Reply posted!", "ok"); refreshComments(); }
          else toast("Post failed: " + (r.reason || ""), "err");
        } catch (e) { toast(e.message, "err"); b.disabled = false; }
      })
    );
  } catch (e) {}
}

/* ------------------------------------------------------------------ */
/* nav + boot                                                         */
/* ------------------------------------------------------------------ */
function switchView(name) {
  $$(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  ({
    dashboard: viewDashboard, connect: viewConnect, upload: viewUpload,
    comments: viewComments,
    workflows: typeof viewWorkflows === "function" ? viewWorkflows : () => {},
  })[name]?.();
}

$$(".nav-btn").forEach((b) => (b.onclick = () => switchView(b.dataset.view)));

// service worker for PWA offline + installability
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
}

// boot
switchView("dashboard");
