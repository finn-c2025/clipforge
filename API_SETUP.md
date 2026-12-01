# Free API Setup & Audit Guide (YouTube Shorts + TikTok)

ClipForge uses **100% free official APIs**. Here is how to get your free credentials and pass each platform's free compliance review when you're ready to publish publicly.

---

## 1. Free GitHub Pages Hosting for Policy Templates
Both Google and TikTok require public URLs for a Privacy Policy and Terms of Service during app verification. Ready-made templates are included in `docs/privacy.html` and `docs/terms.html`:
1. Push this project to a GitHub repository.
2. Go to **Repo Settings → Pages → Source: Deploy from branch → `main` / `/docs`**.
3. Your live URLs will be:
   - `https://<your-username>.github.io/<repo-name>/privacy.html`
   - `https://<your-username>.github.io/<repo-name>/terms.html`

---

## 2. YouTube Data API v3 (Free — 10,000 Units / Day)
- **Quota:** Each upload (`videos.insert`) costs `1,600` units = **6 Shorts/day for free**.
- **Important:** While your Google Cloud app is in **Testing** mode (before audit), uploaded videos are automatically locked to **Private** by Google. You can still upload them automatically and flip them to Public in YouTube Studio, or pass the free audit below.

### Setup Steps
1. Open [Google Cloud Console](https://console.cloud.google.com/) and create a new project (e.g., `ClipForge`).
2. Go to **APIs & Services → Library**, search for **YouTube Data API v3**, and click **Enable**.
3. Go to **Google Auth Platform / OAuth consent screen**:
   - Choose **External**.
   - Add your email under **Test Users**.
   - Add scopes: `.../auth/youtube.upload` and `.../auth/youtube.readonly`.
4. Go to **Clients / Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Web application** (or Desktop app).
   - Authorized redirect URI: `http://localhost:8000/api/auth/youtube/callback`
5. Download the JSON file (`client_secrets.json`) and upload it in ClipForge's **Publish & Accounts** tab.

### Passing the Free YouTube API Audit (For Public Auto-Uploads)
1. In Google Cloud Console, switch your OAuth Consent Screen from *Testing* to *Production* and submit for **OAuth App Verification** (using your GitHub Pages privacy/terms URLs and a 60-second screen recording showing ClipForge connecting and uploading a clip).
2. Submit the free **YouTube API Compliance Audit** form if your app will be used by external users (for personal single-channel use, OAuth verification + Compliance form allows public uploads).

---

## 3. TikTok Content Posting API (Free)
- **Inbox Draft Mode (Immediate):** Uploads clips directly to your TikTok mobile app's **Inbox / Drafts** so you can add trending audio and tap Post. Works in Sandbox/Unaudited mode for test users!
- **Direct Post Mode (Public Auto-Post):** Requires TikTok's free App Review.

### Setup Steps
1. Sign into the [TikTok for Developers Portal](https://developers.tiktok.com/).
2. Create an app and add the **Login Kit** and **Content Posting API** products.
3. Request scopes: `user.info.basic`, `video.upload`, `video.publish`.
4. Set Redirect URI to: `http://localhost:8000/api/auth/tiktok/callback`.
5. Copy your **Client Key** and **Client Secret** into ClipForge's **Publish & Accounts** tab.
6. For personal testing before approval, add your TikTok account under **Sandbox → Target Users** in the TikTok Developer Portal.
7. When ready for full Direct Post, submit your GitHub Pages privacy/terms URLs and a short demo video in TikTok's **Submit for Review** screen.
