#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AUTOPILOT_DIR="$ROOT_DIR/autoclip-autopilot"
MPT_DIR="$ROOT_DIR/MoneyPrinterTurbo"

if [ ! -d "$MPT_DIR/.venv" ] || [ ! -d "$AUTOPILOT_DIR" ]; then
  echo "Run ./setup.sh first."
  exit 1
fi

FFMPEG_AUTOCLIP="/Applications/AutoClip Desktop.app/Contents/Resources/resources/ffmpeg"
if [ -d "$FFMPEG_AUTOCLIP" ]; then
  export PATH="$FFMPEG_AUTOCLIP:$PATH"
fi

cleanup() {
  echo ""
  echo "Stopping servers..."
  kill "${MPT_PID:-}" "${DASH_PID:-}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting MoneyPrinterTurbo WebUI on http://localhost:8501 ..."
(cd "$MPT_DIR" && "$MPT_DIR/.venv/bin/streamlit" run webui/Main.py --server.port 8501 --server.headless true) &
MPT_PID=$!

echo "Starting AutoClip Control Center on http://localhost:8502 ..."
(cd "$AUTOPILOT_DIR" && "$MPT_DIR/.venv/bin/streamlit" run dashboard.py --server.port 8502 --server.headless true) &
DASH_PID=$!

sleep 3
if command -v open >/dev/null 2>&1; then
  open "http://localhost:8502"
  open "http://localhost:8501"
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://localhost:8502" || true
fi

echo "Running! Press Ctrl+C to stop both."
wait
