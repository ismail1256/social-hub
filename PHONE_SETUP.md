# Social Hub — PHONE Host Setup Guide (Android)

Aapka phone khud hi server ban jayega. **Termux** (free) ke through Python chalega.
Phone par `http://localhost:8000` se app khul jayegi — mobile-first hai, perfect hai.

## ⚠️ Pehle samajh lo
- Phone ka **screen lock na ho** / power saving off ho — warna server so jayega
- Termux ko **background me chalna hona chahiye** — screen band karna hai to Termux process zinda rehti hai (battery optimization off karna)
- Internet chahiye (APIs + AI ke liye)

## Step 1 — Termux install karo
1. **F-Droid** se `Termux` install karo (Play Store wali purani hai, F-Droid latest):
   - F-Droid app: `https://f-droid.org/packages/com.termux`
   - Ya seedha APK: `https://f-droid.org/packages/com.termux/`
2. Termux kholo aur yeh commands chalao (copy-paste):
   ```bash
   pkg update -y
   pkg install python -y
   ```

## Step 2 — Code phone par le aao
PC se yeh zip: **`social-hub-phone.zip`** (same folder me hai)
- Phone me bhejo (WhatsApp / Drive / cable koi bhi)
- Termux me:
  ```bash
  pkg install unzip -y
  mkdir ~/social-hub
  # zip phone me /storage/emulated/0/Download me ho to:
  cp /storage/emulated/0/Download/social-hub-phone.zip ~
  cd ~/social-hub
  unzip ../social-hub-phone.zip
  ```
  (ya termux-file-editor / Files app se zip extract karke files `~/social-hub/` me rakho)

## Step 3 — Dependencies install karo
```bash
cd ~/social-hub/backend
python -m venv venv
./venv/bin/activate
pip install -r requirements.txt
```
(Dekho `httpx`, `fastapi` etc. install hote hain. Agar `pydantic-core` compile fail ho to `pkg install python-devel` karke dobara pip install.)

## Step 4 — Keys bharo (.env)
```bash
cd ~/social-hub/backend
cp .env.example .env
nano .env
```
Yeh values bharni hain:
```
AGNES_API_KEY=<aapki Agnes API key>
GOOGLE_CLIENT_ID=<Google wali>
GOOGLE_CLIENT_SECRET=<Google wali>
TIKTOK_CLIENT_KEY=<TikTok wali>
TIKTOK_CLIENT_SECRET=<TikTok wali>
INSTAGRAM_CLIENT_ID=<Meta wali>
INSTAGRAM_CLIENT_SECRET=<Meta wali>
SOCIAL_HUB_BASE_URL=http://localhost:8000
AUTO_POST_REPLIES=0
```
- `Ctrl+O` enter (save), `Ctrl+X` (exit)
- Agar keys abhi nahi hain, toh pehle sirf `AGNES_API_KEY` bharnay karo, baqi baad me.

> 🔑 **Important (OAuth redirect):** Jab tak app localhost par hai, OAuth keys me
> redirect URI: `http://localhost:8000/api/accounts/callback/<platform>` register karna
> (Google/TikTok/Meta console me). **Lekin phone se PC ke localhost tak OAuth popup
> phone par hi khulta hai — is liye Connect tab phone ke browser me hi kholna
> chahiye, PC se nahi.**

## Step 5 — Server start karo
```bash
cd ~/social-hub/backend
./venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```
- Agar likhe `Uvicorn running on http://0.0.0.0:8000` = ✅ chalu ho gaya
- Ab phone ke **browser** me kholo: `http://localhost:8000`
- Home screen par "Add to Home screen" se app jaisi icon ban jayegi 📱

## Step 6 — Phone band na ho tab bhi server chale rahe
Termux me server chalate waqt:
- Termux me `Ctrl+Z` daba ke background me dala (ya seedha screen band karo — process zinda rehta hai)
- Phir wapas Termux kholne par `fg` se wapas aa jayega
- Termux settings me **battery optimization off** karo
- Agar phone restart hua to server bhi band ho jayega — dobara Termux khol kar Step 5 ki command chalani paregi

### Auto-start (boot ke baad) — optional:
```bash
pkg install proot-distro -y   # nahi chahiye, skip
```
Seedha method: Termux + `boot` package:
```bash
pkg install termux-boot -y
mkdir -p ~/.termux
cat > ~/.termux/boot.sh << 'EOF'
cd ~/social-hub/backend && ./venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 > /dev/null 2>&1 &
EOF
```
Ab phone restart hone ke baad server **khud** chalu ho jayega. 🚀

## Network access (doosri devices se)
- Phone ke Wi-Fi par judi doosri device se: `http://<phone-ka-IP>:8000`
- Phone ka IP: `ip a` (Termux me) se `wlan0` ke paas wala IP

## Limitations (honest)
| Cheez | Status |
|---|---|
| Phone chalu hai + Wi-Fi | ✅ App 24/7 chalti hai |
| Phone restart / battery khatam | ❌ App band (boot.sh se restart ke baad auto-start) |
| Real "cloud-like" 24/7 | Render/Cloud Run hi sahi hai (PC-free bhi) |
