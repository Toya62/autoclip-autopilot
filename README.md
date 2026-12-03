# AutoClip + MoneyPrinterTurbo All-in-One

Zero-code GUI for clipping long videos, generating 60s+ AI Shorts (with 3-word yellow-highlight captions), and uploading to YouTube Shorts, TikTok, Instagram Reels, and Facebook Reels.

## Quick Start — Windows (3 Steps)

1. Install **Git** (if missing) and clone this repo in Command Prompt / PowerShell:
   ```bat
   git clone https://github.com/Toya62/autoclip-autopilot.git
   cd autoclip-autopilot
   ```

2. Double-click **`setup.bat`** (or run `setup.bat`) — installs FFmpeg, `uv`, Python 3.11, AutoClip, and MoneyPrinterTurbo.

3. Double-click **`start.bat`** (or run `start.bat`) — opens both GUIs automatically:
   - **AutoClip Control Center:** `http://localhost:8502` (clipping, AI Shorts, Video Library, 1-click uploads, **Settings & Keys** tab)
   - **MoneyPrinterTurbo Studio:** `http://localhost:8501` (full AI video generator with 3-word yellow captions)

## Quick Start — macOS / Linux (3 Commands)

```bash
git clone https://github.com/Toya62/autoclip-autopilot.git
cd autoclip-autopilot
./setup.sh && ./start.sh
```

## Setting Up Models & API Keys (In GUI — Zero Coding)

Open `http://localhost:8502` -> **Settings & Keys** tab:
1. Choose **Primary LLM Provider** (`ollama` for free unlimited offline AI, or `gemini` for free cloud).
   - For local Ollama: install from `ollama.com` and run `ollama pull qwen2.5:3b`.
2. Paste your free **Pixabay API key** (from `pixabay.com/api/docs/`) and optional **Gemini API key**.
3. Upload your OAuth JSON files (`youtube_client_secret.json`, `tiktok_client.json`, `instagram_client.json`) directly in the same tab.
