# API Keys — Kaise Milegi (Step by Step, Sab Free)

## 1) `AGNES_API_KEY` — Agnes AI
- Apne Agnes AI account/dashboard se **API Keys** section me jao
- "Create API Key" dabaao → key copy karo
- Yeh sabse zaroori hai (AI replies/content iske bina nahi chalega)

## 2) `GOOGLE_CLIENT_ID` + `GOOGLE_CLIENT_SECRET` (YouTube ke liye)
1. [console.cloud.google.com](https://console.cloud.google.com) kholo (Google account se login)
2. Upar left par **project** select karo → "New Project" (naam: `social-hub`)
3. Left menu: **APIs & Services → Enabled APIs** → "YouTube Data API v3" dhundho → **Enable**
4. Left menu: **OAuth client ID** (Credentials) → **Create Client ID → Web application**
5. **Authorized redirect URIs** me yeh likho:
   - `http://localhost:8000/api/accounts/callback/youtube`
   - (phone use kar rahe ho to sirf yahi kaafi hai)
   - Cloud par deploy kiya hai to add karo: `https://<tumhara-URL>.onrender.com/api/accounts/callback/youtube`
6. Ban jayega to **Client ID** + **Client email** milega → "Show client secret" daba ke secret bhi note karo
7. Client ID jaisa hota hai: `1234567890-abc123....apps.googleusercontent.com`

## 3) `TIKTOK_CLIENT_KEY` + `TIKTOK_CLIENT_SECRET`
1. [developers.tiktok.com](https://developers.tiktok.com) kholo → TikTok account se login
2. **Create App** (Developer) → naam: `social-hub`, category choose karo
3. **Basic Information** page me:
   - **Client Key** (top par visible hai)
   - **Client Secret** ("Reveal" daba ke)
4. **App Keys** ya **Redirect URI** section me add karo:
   - `http://localhost:8000/api/accounts/callback/tiktok`
5. **Scopes** section me add karo: `user.info.basic`, `video.publish`
6. ⚠️ Note: TikTok app **dev mode** me sirf aapke apne linked accounts par test hoti hai. Real users ke liye "Production" approval lani padti hai (free, 1-3 din lag sakte hain).

## 4) `INSTAGRAM_CLIENT_ID` + `INSTAGRAM_CLIENT_SECRET`
1. [developers.facebook.com](https://developers.facebook.com) kholo → Facebook account se login
2. **Create App** → type: **Other** (development mode chalega)
3. App dashboard me left menu: **Instagram → Add Instagram Basic Display / Content Publishing**
   (agar nahi mil to "Facebook Login" + Instagram product add karo)
4. **Settings** tab me:
   - **App ID** = yahi `INSTAGRAM_CLIENT_ID`
   - **App Secret** = `INSTAGRAM_CLIENT_SECRET`
5. Redirect URI add karo: `http://localhost:8000/api/accounts/callback/instagram`
6. ⚠️ Instagram ke liye aapka account **Business ya Creator** type ka hona chahiye
   (Instagram app me: Settings → Account type → Switch to Professional).
   Normal personal account par Content Publishing permission nahi aati.

## 5) `SOCIAL_HUB_BASE_URL` — kya likhna hai
- **Phone par host** kar rahe ho → `http://localhost:8000`
- **PC par chala rahe ho, phone se access karna hai** → `http://<PC-ka-IP>:8000`
  (PC ka IP: PowerShell me `ipconfig` → IPv4 Address)
- **Cloud (Render) par deploy** kiya ho → `https://<tumhari-service>.onrender.com`

## 6) `AUTO_POST_REPLIES` — 0 ya 1
- `0` = AI replies **draft** me save hongi, aap **Approve** karke post karo (safe, recommended)
- `1` = AI replies **khud chali jayengi** kisi ke permission ke bina (automation mode)
- Shuru me `0` hi rakho.

---

### Order of work
1. Pehle **Agnes key** bharni (bina iske app khul rahi hai par AI features dead hain)
2. Phir **kitne platforms** use karne hain wahi keys bharo — teeno ke liye sab nahi chahiye
3. Har console me **redirect URI** wohi likho jo `.env` ke `SOCIAL_HUB_BASE_URL` se match karta hai
   — warna "redirect_uri_mismatch" error aayega (sabse common galti)
