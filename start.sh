#!/bin/sh
# Traderie — one-command start (macOS / Linux). Double-click equivalent:
# open a terminal in this folder and run:  ./start.sh
set -e
cd "$(dirname "$0")"

echo "=== Traderie Royale High dashboard ==="

# 1) Find Python 3.12+
PY=$(command -v python3 || command -v python || true)
if [ -z "$PY" ]; then
  echo ""
  echo "ERROR: Python was not found."
  echo "Please install Python 3.12 or newer from https://www.python.org/downloads/"
  echo "On macOS you can also run:  brew install python"
  echo "Then run ./start.sh again."
  exit 1
fi
if ! "$PY" -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"; then
  echo "ERROR: Python 3.12 or newer is required (found: $("$PY" --version))."
  echo "Please install it from https://www.python.org/downloads/ and run ./start.sh again."
  exit 1
fi

# 2) Virtual environment + dependencies (first run only; later runs are instant)
if [ ! -x .venv/bin/python ]; then
  echo "First run: creating environment (this takes a minute)..."
  "$PY" -m venv .venv
fi
.venv/bin/python -m ensurepip --upgrade >/dev/null 2>&1 || true
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -e .

# 3) Browser: prefer installed Google Chrome; otherwise bundled Chromium.
CHROME_FOUND=""
command -v google-chrome >/dev/null 2>&1 && CHROME_FOUND=1
command -v google-chrome-stable >/dev/null 2>&1 && CHROME_FOUND=1
[ -d "/Applications/Google Chrome.app" ] && CHROME_FOUND=1
if [ -n "$CHROME_FOUND" ]; then
  echo "Using installed Google Chrome."
else
  echo "Google Chrome not found — installing bundled Chromium browser (first run only)..."
  .venv/bin/python -m playwright install chromium
  export PLAYWRIGHT_BROWSER=chromium
  echo "Using bundled Chromium. (Installing Google Chrome later also works.)"
fi

# 4) Settings file (only created once)
[ -f .env ] || cp .env.example .env

# 5) Already running?
if .venv/bin/python -c "import socket; s=socket.socket(); s.settimeout(0.5); raise SystemExit(0 if s.connect_ex(('127.0.0.1', 8795)) == 0 else 1)"; then
  echo "Dashboard is already running — opening http://127.0.0.1:8795/"
  (command -v xdg-open >/dev/null 2>&1 && xdg-open http://127.0.0.1:8795/) || (command -v open >/dev/null 2>&1 && open http://127.0.0.1:8795/) || true
  exit 0
fi

# 6) Start dashboard + open browser. Keep the terminal window open while using it.
(sleep 2; (command -v xdg-open >/dev/null 2>&1 && xdg-open http://127.0.0.1:8795/) || (command -v open >/dev/null 2>&1 && open http://127.0.0.1:8795/) || true) &
echo ""
echo "Dashboard starting at http://127.0.0.1:8795/"
echo "KEEP THIS WINDOW OPEN while you use Traderie. Press Ctrl+C to stop."
echo ""
exec .venv/bin/python scripts/dashboard.py --port 8795
