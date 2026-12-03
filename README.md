# AutoClip + MoneyPrinterTurbo All-in-One

Zero-code GUI for clipping long videos, generating 60s+ AI Shorts (with 3-word yellow-highlight captions), and uploading to YouTube Shorts, TikTok, Instagram Reels, and Facebook Reels.

## Quick Start (3 Commands)

1. Clone this repo:
   ```bash
   git clone https://github.com/Toya62/autoclip-autopilot.git
   cd autoclip-autopilot
   ```

2. Run the 1-click installer (installs Python 3.11, FFmpeg, AutoClip, and MoneyPrinterTurbo):
   ```bash
   ./setup.sh
   ```

3. Start both GUIs:
   ```bash
   ./start.sh
   ```
   - **AutoClip Control Center:** `http://localhost:8502` (clipping, AI Shorts, Video Library & 1-click uploads)
   - **MoneyPrinterTurbo Studio:** `http://localhost:8501` (full AI video generator with 3-word yellow captions)

## Adding Your Own Keys (No Coding Needed)

- In **MoneyPrinterTurbo (`localhost:8501`)**, open the **Basic Settings** sidebar to paste your free **Pixabay API key** and **Gemini / Ollama** settings.
- For **YouTube / TikTok / Meta uploads**, place your OAuth client JSONs in `~/Library/Application Support/AutoClip/` and check status in the **Health & Auth** tab on `localhost:8502`.
