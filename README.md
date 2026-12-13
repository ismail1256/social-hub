# ◆ Social Hub

One mobile app for **YouTube + TikTok + Instagram**. Connect all your accounts,
and it will:

- **Auto-reply to comments** with **Agnes AI** (you approve each reply, or
  set auto-post)
- **One-click multi-upload** — upload a video once, and it publishes to every
  connected platform with **AI-generated, platform-specific** titles, captions,
  hashtags & descriptions (edit before publishing)
- **n8n-style visual automation** — build workflows on a drag-and-drop canvas:
  *comment comes in → AI replies → posts it*, *video → AI content → publish
  to 3 platforms*, on a schedule or webhook.

Mobile-first **PWA** — install it on your phone's home screen.
Deploys to **Cloud Run** so it runs **24/7 even when your PC is off** (see
*Deploy for 24/7* below).

---

## Features

| Feature | What it does |
| --- | --- |
| 🔗 Connect | OAuth to YouTube, TikTok, Instagram in one tap |
| 📤 Multi-upload | Fan-out one video to N platforms in parallel |
| ✦ AI content | Agnes writes per-platform title / caption / hashtags / tags |
| 💬 AI comments | Polls new comments, drafts replies, you approve & post |
| ⚙️ Workflows | n8n-style drag-and-drop automations (schedule/webhook) |
| 📱 PWA | Works on phone, offline shell, installable |

---

## Automations (n8n-style)

Open the **⚙️ Automate** tab. You get a node canvas — pull nodes from the
palette, drag to place, drag an output port to an input port to connect.

**Node palette**

| Node | What it does |
| --- | --- |
| ▶ Manual / ⚡ Webhook Trigger | Starting point of the flow |
| ✦ AI Content (Agnes) | Writes per-platform titles, captions, hashtags into context |
| ⇪ Multi-Upload | Publishes the video (in context) to all platforms |
| ◎ Poll Comments | Fetches new comments, drafts AI replies |
| ✓ Post AI Replies | Sends pending replies to the platforms |
| ? Condition | Branches the flow on a context value (true/false handles) |

**Examples**

```
Auto-reply loop (every 15 min):
  [interval trigger] -> [Poll Comments] -> [? new_replies > 0]
                                        - true -> [Post AI Replies]

One-click publish:
  [manual trigger] -> [AI Content] -> [Multi-Upload]
```

- **Triggers:** `manual` (tap Run), `interval` (runs on a timer — the in-app
  scheduler checks every 30s), or `webhook` (a `POST /api/workflows/webhook/{id}`
  URL that any external system can call; the JSON payload lands in context).
- **Runs** are logged per node (success / failed / skipped + ms) under
  *Executions* in the editor.

---

## Project structure

```
social-hub/
├── backend/
│   ├── requirements.txt
│   ├── .env.example        # copy to .env, add your keys
│   └── app/
│       ├── main.py         # FastAPI app + router mounting
│       ├── database.py     # SQLite (SQLAlchemy)
│       ├── models.py       # User, ConnectedAccount, VideoJob, CommentReply
│       ├── auth/oauth.py   # YouTube / TikTok / Instagram OAuth helpers
│       ├── services/
│       │   ├── agnes_client.py    # Agnes AI (content + comment replies)
│       │   ├── upload_engine.py    # parallel multi-platform upload
│       │   └── comment_engine.py   # poll + reply + post
│       └── routers/
│           ├── accounts.py   # /api/accounts  (OAuth connect/disconnect)
│           ├── uploads.py    # /api/uploads   (preview + publish + status)
│           ├── comments.py   # /api/comments  (poll / pending / approve)
│           └── dashboard.py  # /api/dashboard (aggregate overview)
└── frontend/              # PWA (vanilla JS, no build step)
    ├── index.html
    ├── styles.css
    ├── app.js
    ├── sw.js             # service worker
    └── manifest.json
```

---

## Setup

### 1. Backend

```powershell
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\Activate.ps1
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt

copy .env.example .env
# edit .env -> add AGNES_API_KEY + platform keys (see below)

uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000` — the PWA is served by the same server.

### 2. Get your keys (one-time)

| Platform | Where | Env vars |
| --- | --- | --- |
| **Agnes AI** | Agnes dashboard / your host | `AGNES_API_KEY`, `AGNES_API_BASE` |
| **YouTube** | Google Cloud Console → OAuth client (Web) + enable *YouTube Data API* | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` |
| **TikTok** | TikTok for Developers → create app | `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` |
| **Instagram** | Meta for Developers → app (Graph API) | `INSTAGRAM_CLIENT_ID`, `INSTAGRAM_CLIENT_SECRET` |

> **TikTok & Instagram** require your app to be in **Production / approved**
> (with your OAuth redirect URI registered) for real uploads to work.
> In dev they'll return a helpful error, and the YouTube flow stays fully
> functional so you can build & test the whole pipeline.

Set `SOCIAL_HUB_BASE_URL` to wherever the backend is reachable
(`http://localhost:8000` locally, or your deployed URL) — it's used as the
OAuth redirect.

### 3. Use it on your phone

- On the same Wi‑Fi as your PC, open the backend URL in your phone browser:
  `http://YOUR-PC-IP:8000`
- PWA: **Add to Home Screen** (Chrome/Safari) → it installs like a native app.
- Or deploy the backend somewhere public (Render / Railway / a VPS) and point
  the PWA at that URL.

---

## How the AI flows

1. **Upload** → you pick file + title + description + platforms.
2. Tap **"Generate AI Content"** → Agnes returns platform‑specific content;
   you can **edit any field**.
3. Tap **"Publish Now"** → the video fans out to each platform in parallel
   using that platform's tailored content. Job status polls live.
4. **Comments** → "Poll & Generate" pulls new comments from all connected
   accounts, Agnes drafts a reply each. Approve → posted to the platform.
   (Set `AUTO_POST_REPLIES=1` to post automatically without approval.)

---

## API quick reference

```
GET  /api/health
GET  /api/accounts/status
POST /api/accounts/connect/{youtube|tiktok|instagram}
GET  /api/accounts/callback/{platform}
DEL  /api/accounts/disconnect/{platform}

POST /api/uploads/preview-content   # {video_title, video_description, platforms}
POST /api/uploads/publish           # multipart: video + content(json) + platforms
GET  /api/uploads/status/{job_id}
GET  /api/uploads/history

POST /api/comments/poll
GET  /api/comments/pending
POST /api/comments/{id}/approve
GET  /api/comments/history

GET  /api/dashboard/overview

GET  /api/workflows                     # list
POST /api/workflows                     # create {name, trigger_type, interval_minutes, active, nodes, edges}
GET  /api/workflows/{id}
PUT  /api/workflows/{id}               # update
DEL  /api/workflows/{id}
POST /api/workflows/{id}/run           # trigger manually now
GET  /api/workflows/{id}/runs          # execution history (per-node results)
GET  /api/workflows/node-types         # palette of available nodes
POST /api/workflows/webhook/{id}       # webhook trigger (JSON payload -> context)
```

---

## Deploy for 24/7 (so it keeps running when your PC is off)

The app is fully self-contained: one FastAPI service that also serves the PWA.
It's ready for **Cloud Run** (recommended) or any Docker host.

```powershell
# build the image (from the repo root)
docker build -f backend/Dockerfile -t social-hub .
```

> [!NOTE]
> Interval workflows run **in-process** (`app/services/scheduler.py`). On a
> stateless platform like Cloud Run, set **min-instances = 1** so a container
> is always warm and the timer keeps firing. Webhook + manual triggers work
> regardless.

### Cloud Run (Google)

```powershell
# 1. push the image to Artifact Registry
gcloud artifacts repositories create social-hub-repo --repo-type=docker
docker tag social-hub gcr.io/YOUR_PROJECT/social-hub
docker push gcr.io/YOUR_PROJECT/social-hub

# 2. deploy (attach a persistent disk so uploads survive redeploys)
gcloud run deploy social-hub \
  --image gcr.io/YOUR_PROJECT/social-hub \
  --region us-central1 \
  --allow-unauthenticated \
  --min-instances 1 \
  --add-cloudsql-instances "" \
  --env-var SOCIAL_HUB_FRONTEND_DIR=/app/frontend \
  --env-var SOCIAL_HUB_UPLOAD_DIR=/app/uploads \
  --set-secrets AGNES_API_KEY=agnes:secret:latest,GOOGLE_CLIENT_ID=google:secret:latest
# set your secrets first:
#   gcloud secrets create agnes --data-file=<(echo your-agnes-key)  (example)
```

After deploy you get a public URL like `https://social-hub-XXXX.a.run.app`.
Put that URL into `SOCIAL_HUB_BASE_URL` (env var) so the OAuth redirects work,
then open the URL on your phone and **Add to Home Screen**.

> [!IMPORTANT]
> SQLite data (connected accounts, workflows, run history) lives in the
> container's filesystem. To make it survive redeploys, attach a **Persistent
> Disk** mounted at `/app/uploads` (and point `SOCIAL_HUB_DB` at it) — or
> upgrade to a managed Postgres and change `DATABASE_URL` in `database.py`.

### Render (alternative, blueprint)

`render.yaml` is included: Render builds the Docker image and runs it as a
web service. Set your secret env vars in Render's dashboard and attach a disk
for `/app/uploads`.
```

---

## Security notes (production)

- Tokens are stored in SQLite in plaintext here. For real deployment,
  encrypt `access_token`/`refresh_token` at rest (e.g. `cryptography` Fernet)
  and keep `.env` out of version control.
- Add real user auth (the PWA currently assumes a single local user `id=1`).
- Rate‑limit the `/uploads/publish` and `/comments/*` endpoints.
