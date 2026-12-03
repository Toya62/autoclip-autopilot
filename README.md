# AutoClip + MoneyPrinterTurbo All-in-One

Zero-code GUI for clipping long videos, generating 60s+ AI Shorts (with 3-word yellow-highlight captions), and uploading to YouTube Shorts, TikTok, Instagram Reels, and Facebook Reels.

---

## 1. PC Requirements (Mac & Windows)

- **OS:** Windows 10/11 or macOS (Apple Silicon / Intel) or Linux
- **RAM:** 8 GB minimum (16 GB recommended)
- **Free Disk Space:** ~10 GB (for Python, Whisper `small`, Ollama model, and video cache)
- **Pre-install before running setup:**
  - **Git:**
    - Windows: download from [git-scm.com/download/win](https://git-scm.com/download/win) (next -> next -> install)
    - Mac: run `xcode-select --install` in Terminal
  - **Ollama (Recommended — free unlimited local AI, no daily limits):**
    - Download & install from [ollama.com](https://ollama.com)
    - Open Terminal / Command Prompt and run:
      ```bash
      ollama pull qwen2.5:3b
      ```
  *(FFmpeg, Python 3.11, and all Python libraries are installed automatically by `setup.bat` / `setup.sh`.)*

---

## 2. Quick Start (3 Steps)

### Windows
1. Open Command Prompt / PowerShell and run:
   ```bat
   git clone https://github.com/Toya62/autoclip-autopilot.git
   cd autoclip-autopilot
   ```
2. Double-click **`setup.bat`** (wait for install to finish).
3. Double-click **`start.bat`** — opens both GUIs in your browser:
   - **AutoClip Control Center:** `http://localhost:8502`
   - **MoneyPrinterTurbo Studio:** `http://localhost:8501`

### macOS / Linux
```bash
git clone https://github.com/Toya62/autoclip-autopilot.git
cd autoclip-autopilot
./setup.sh && ./start.sh
```

---

## 3. How to Get Your Free API Keys (Step-by-Step)

Open **`http://localhost:8502`** -> **Settings & Keys** tab to paste all keys in the GUI (no code editing).

### A. Pixabay API Key (Required for stock clips — Free, Instant)
1. Create a free account at [pixabay.com](https://pixabay.com).
2. Open [pixabay.com/api/docs/](https://pixabay.com/api/docs/) while logged in.
3. Scroll to **Parameters -> `key`** and copy your API key.
4. Paste into **Pixabay API Key** in **Settings & Keys** -> click **Save Model & API Keys**.

### B. AI Model (Pick `ollama` or `gemini`)
- **Local Ollama (Unlimited, Free):**
  - Set **Primary LLM Provider** to `ollama`, **Local Ollama Model** to `qwen2.5:3b`, click **Save**.
- **Google Gemini (Optional Free Cloud, 20 req/day):**
  1. Open [aistudio.google.com/apikey](https://aistudio.google.com/apikey).
  2. Click **Create API key** and copy it.
  3. Paste into **Gemini API Key** in **Settings & Keys** -> click **Save**.

### C. Voiceover (TTS)
- **No key required!** Works automatically at `$0` using free Edge TTS (`en-US-ChristopherNeural`).

### D. Auto-Upload Credentials (Optional — Skip if uploading manually)
If you only want to download generated `.mp4` videos and post them manually, skip this section. To enable 1-click uploads from `localhost:8502`:
- **YouTube Shorts (`youtube_client_secret.json`):**
  1. Go to [console.cloud.google.com](https://console.cloud.google.com) -> create a project -> enable **YouTube Data API v3**.
  2. Go to **APIs & Services -> Credentials -> Create Credentials -> OAuth client ID -> Desktop app** -> download JSON.
  3. Upload that file in **Settings & Keys -> Upload youtube_client_secret.json**.
- **TikTok (`tiktok_client.json`):**
  1. Create an app at [developers.tiktok.com](https://developers.tiktok.com) with **Content Posting API** (`video.upload` scope).
  2. Save a JSON file containing `{"client_key": "YOUR_KEY", "client_secret": "YOUR_SECRET"}` and upload it in **Settings & Keys -> Upload tiktok_client.json**.
  *(Unaudited TikTok apps post to **Inbox Drafts** (`inbox` mode); open TikTok app to hit Post.)*
- **Instagram / Facebook Reels (`instagram_client.json`):**
  1. Create a Meta app at [developers.facebook.com](https://developers.facebook.com) with `instagram_content_publish` / `pages_manage_posts` permissions.
  2. Upload `instagram_client.json` in **Settings & Keys**.
