#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AUTOPILOT_DIR="$ROOT_DIR/autoclip-autopilot"
AUTOCLIP_DIR="$ROOT_DIR/autoclip"
MPT_DIR="$ROOT_DIR/MoneyPrinterTurbo"

echo "==> Installing AutoClip + MoneyPrinterTurbo into: $ROOT_DIR"

# 1. Basic tools (macOS Homebrew)
if command -v brew >/dev/null 2>&1; then
  command -v ffmpeg >/dev/null 2>&1 || brew install ffmpeg
  command -v uv >/dev/null 2>&1 || brew install uv
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

# 2. Clone sibling repos if missing
if [ ! -d "$AUTOCLIP_DIR" ]; then
  git clone https://github.com/zhouxiaoka/autoclip.git "$AUTOCLIP_DIR"
fi

if [ ! -d "$MPT_DIR" ]; then
  git clone https://github.com/Toya62/MoneyPrinterTurbo.git "$MPT_DIR"
fi

# 3. Setup AutoClip + Autopilot Python 3.11 venv
if [ ! -d "$AUTOCLIP_DIR/.venv" ]; then
  uv venv --python 3.11 "$AUTOCLIP_DIR/.venv"
fi
uv pip install --python "$AUTOCLIP_DIR/.venv/bin/python" -r "$AUTOPILOT_DIR/requirements.txt"
if [ -f "$AUTOCLIP_DIR/requirements.txt" ]; then
  uv pip install --python "$AUTOCLIP_DIR/.venv/bin/python" -r "$AUTOCLIP_DIR/requirements.txt" || true
fi

# 4. Setup MoneyPrinterTurbo Python 3.11 venv
if [ ! -d "$MPT_DIR/.venv" ]; then
  uv venv --python 3.11 "$MPT_DIR/.venv"
fi
uv pip install --python "$MPT_DIR/.venv/bin/python" -r "$MPT_DIR/requirements.txt"

# 5. Create default MoneyPrinterTurbo config.toml (no secrets)
if [ ! -f "$MPT_DIR/config.toml" ] && [ -f "$MPT_DIR/config.example.toml" ]; then
  cp "$MPT_DIR/config.example.toml" "$MPT_DIR/config.toml"
  "$MPT_DIR/.venv/bin/python" - "$MPT_DIR/config.toml" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
txt = p.read_text(encoding="utf-8")
replacements = {
    'subtitle_provider = "edge"': 'subtitle_provider = "whisper"',
    'model_size = "large-v3"': 'model_size = "small"',
}
for old, new in replacements.items():
    txt = txt.replace(old, new)
p.write_text(txt, encoding="utf-8")
PY
fi

echo ""
echo "Setup complete! Run: ./start.sh"
