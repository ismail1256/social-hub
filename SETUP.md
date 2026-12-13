# Social Hub — Setup Guide (Local + 24/7 Cloud)

## 1) Pehle API keys tohar karein (free)

| Key | Kahan se | Note |
|---|---|---|
| `AGNES_API_KEY` | Agnes AI dashboard | AI comments/content ke liye zaroori |
| `GOOGLE_CLIENT_ID` / `SECRET` | [Google Cloud Console](https://console.cloud.google.com) | OAuth 2.0 Client ID (**Web application**) banayein, YouTube Data API enable karein, redirect URI: `http://localhost:8000/api/accounts/callback/youtube` |
| `TIKTOK_CLIENT_KEY` / `SECRET` | [TikTok for Developers](https://developers.tiktok.com) | App banayein, redirect: `http://localhost:8000/api/accounts/callback/tiktok` (production approval chahiye) |
| `INSTAGRAM_CLIENT_ID` / `SECRET` | [Meta for Developers](https://developers.facebook.com) | Facebook App + Instagram product, redirect: `http://localhost:8000/api/accounts/callback/instagram` (Instagram Business account chahiye) |

> Cloud par deploy karne ke baad, uska public URL (e.g. `https://your-app.run.app`) bhi har platform me redirect URI ke tor par add karein.

## 2) Local run (PC/Windows)

```powershell
cd C:\Users\saad\.gemini\antigravity\scratch\social-hub\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# .env kholein aur keys upar wali table se bharein
uvicorn app.main:app --reload --port 8000
```

Phir phone/PC browser me kholain: **http://localhost:8000**

- Phone se test ke liye: PC aur phone same Wi-Fi par hone pare, `.env` me `SOCIAL_HUB_BASE_URL=http://<PC-ka-IP>:8000` karein aur firewall port 8000 allow karein, phir phone par `http://<PC-ka-IP>:8000` kholain.
- Home screen par "Add to Home Screen" se PWA install ho jayegi (mobile app jaisi).

## 3) 24/7 Cloud deploy (PC band hone par bhi chalega)

### Option A — Google Cloud Run (recommended)

```powershell
cd C:\Users\saad\.gemini\antigravity\scratch\social-hub
gcloud auth login
gcloud run deploy social-hub --source . --region <region> --allow-unauthenticated --timeout 300
gcloud run services update-variables social-hub --region <region> --clear-env-vars
# phir variables set karein (har ek baar me):
gcloud run services update-variables social-hub --region <region> --set-env-vars "SOCIAL_HUB_BASE_URL=https://<SERVICE>.<PROJECT>.run.app,AGNES_API_BASE=https://api.agnes.dev/v1,AGNES_MODEL=agnes-3.0-flash,AUTO_POST_REPLIES=0"
gcloud run services update-secrets social-hub --region <region> --update-secrets "AGNES_API_KEY=<secret>"
gcloud run services update social-hub --region <region> --min-instances 1
```

- `--min-instances 1` se service hamesha rahegi (PC-free 24/7).
- Persistent data ke liye **Persistent Disk** attach karein: `gcloud run services update social-hub --region <region> --attach-disk vol-social-hub --disk-size-gb 10` aur variables me `SOCIAL_HUB_DB=/var/data/social_hub.db`, `SOCIAL_HUB_UPLOAD_DIR=/var/data/uploads`, `SOCIAL_HUB_FRONTEND_DIR=/app/frontend`.
- Budget note: min-instances=1 par free tier se zyada use hoga (~$10–20/month); Render Option B bhi equivalent.

### Option B — Render (easiest, dashboard se)

1. Code ko GitHub par push karein:
   ```powershell
   cd C:\Users\saad\.gemini\antigravity\scratch\social-hub
   git init
   git add .
   git commit -m "social-hub"
   git remote add origin https://github.com/<aapka-user>/social-hub.git
   git push -u origin main
   ```
2. [render.com](https://render.com) par naye account se repo import karein — `render.yaml` khud auto-detect hoga (Docker runtime, healthcheck `/api/health`).
3. Dashboard me **Environment / Secrets** section me keys bharein (`AGNES_API_KEY`, OAuth IDs/secrets, `SOCIAL_HUB_BASE_URL=https://<your-service>.onrender.com`, `SOCIAL_HUB_FRONTEND_DIR=/app/frontend`, `SOCIAL_HUB_UPLOAD_DIR=/app/uploads`).
4. Note: Render free tier 15 min idle par sleep ho jata hai (pehla request slow hota hai). 24/7 ke liye $7/mo paid plan ya Cloud Run min-instances use karein.

## 4) Use flow (deploy hone ke baad)

1. Open `https://your-app...` → **Connect** tab se YouTube / TikTok / Instagram connect karein (OAuth popup).
2. **Upload** tab me video select karein → AI har platform ke liye alag title/description/hashtags likhega → preview check karein → **Publish** → teeno platforms par 1 sath chali jayegi, status live update hoga.
3. **Comments** tab → Poll → AI replies (draft) banengi → Approve karein (ya `.env` me `AUTO_POST_REPLIES=1` karke auto-post on karein).
4. **Automate** tab (n8n-style) → nodes drag karein: `Trigger → AI Content → Upload` ya `Webhook → Poll Comments → Post Replies`, save karein, interval schedule lagayein → har 30s scheduler khud check karta hai.

## 5) Common errors

| Error | Fix |
|---|---|
| `redirect_uri_mismatch` (Google) | Console me registered redirect URI ko `.env` ke `SOCIAL_HUB_BASE_URL` se match karein |
| TikTok 401 / invalid_app | Dev-mode app sirf developers ke accounts par kaam karti hai; production app request karein |
| Instagram permission denied | Instagram **Business/Creator** account + linked Facebook Page chahiye; token `instagram_manage_reels` scope ke sath hona chahiye |
| AI features "no key" error | `AGNES_API_KEY` `.env` me sahi hai? Server restart karein |
| Cloud par DB khali milta hai (redeploy ke baad) | Persistent disk / Postgres set karein (Cloud Run steps dekhein) |
