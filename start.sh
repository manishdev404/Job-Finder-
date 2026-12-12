#!/bin/bash
# One command to run Job Radar on Linux/macOS (start.bat is the Windows one).
# The first run installs everything; after that it starts straight away.
# Scan, match and apply all happen from the web page. While it is open it also
# scans and emails new openings every 2 hours (auto_email in config.yaml).
# Ctrl+C stops it.
cd "$(dirname "$0")" || exit 1
URL=http://127.0.0.1:8765
VENV=.venv-linux                 # not .venv: that one may be a Windows venv
STAMP=$VENV/.installed           # newer than requirements.txt = up to date

open_page() { { xdg-open "$URL" || open "$URL"; } >/dev/null 2>&1; }

if curl -fs -m 3 "$URL/api/state" >/dev/null; then
  echo "Job Radar is already running - opening $URL"
  open_page
  exit 0
fi

[ -f config.yaml ] || { echo "config.yaml is missing: cp config.example.yaml config.yaml, then edit it."; exit 1; }

if [ ! -f "$STAMP" ] || [ requirements.txt -nt "$STAMP" ]; then
  echo "Installing (first run only, takes a few minutes)..."
  python3 -m venv "$VENV" && "$VENV/bin/python" -m pip install -q -r requirements.txt || exit 1
  "$VENV/bin/python" -m playwright install chromium ||
    echo "Warning: the browser for auto-apply did not install; everything else works."
  touch "$STAMP"
fi

. ./load-env.sh
export PYTHONIOENCODING=utf-8

# Open the page once the server answers.
( for _ in $(seq 60); do
    curl -fs -m 2 "$URL/api/state" >/dev/null && { open_page; break; }
    sleep 1
  done ) &

echo "Job Radar: $URL  (Ctrl+C stops it)"
exec "$VENV/bin/python" -m uvicorn jobradar.web.server:app --host 127.0.0.1 --port 8765
