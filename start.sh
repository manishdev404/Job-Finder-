#!/bin/bash
# One command to run Job Radar on Linux/macOS (start.bat is the Windows one).
# The first run installs everything; after that it starts straight away.
# Two servers run together: the Python API (data, crawler, scoring) on :8765
# and the Next.js web app in web/ on :3000, which is the page you open.
# Scan and match happen from the web page. While it is open it also scans and
# emails new openings every 2 hours (auto_email in config.yaml).
# Ctrl+C stops both.
#
#   ./start.sh         the web app
#   ./start.sh scan    only the crawler, in this terminal: no web page, no
#                      emails. Other jobradar commands work too.
#
# Needs Python 3 and Node.js 20.9 or newer.
cd "$(dirname "$0")" || exit 1
URL=http://127.0.0.1:3000        # the Next.js page
API=http://127.0.0.1:8765        # the Python server behind it
VENV=.venv-linux                 # not .venv: that one may be a Windows venv
STAMP=$VENV/.installed           # newer than requirements.txt = up to date

open_page() { { xdg-open "$URL" || open "$URL"; } >/dev/null 2>&1; }

if [ $# -eq 0 ] && curl -fs -m 3 "$URL/api/state" >/dev/null; then
  echo "Job Radar is already running - opening $URL"
  open_page
  exit 0
fi

[ -f config.yaml ] || { echo "config.yaml is missing: cp config.example.yaml config.yaml, then edit it."; exit 1; }

if [ ! -f "$STAMP" ] || [ requirements.txt -nt "$STAMP" ]; then
  echo "Installing (first run only, takes a few minutes)..."
  python3 -m venv "$VENV" && "$VENV/bin/python" -m pip install -q -r requirements.txt || exit 1
  touch "$STAMP"
fi

. ./load-env.sh
export PYTHONIOENCODING=utf-8

[ $# -gt 0 ] && exec "$VENV/bin/python" -m jobradar.main "$@"

command -v npm >/dev/null || { echo "Node.js is missing: install Node.js 20.9 or newer (https://nodejs.org)."; exit 1; }
if [ ! -d web/node_modules ] || [ web/package-lock.json -nt web/node_modules/.package-lock.json ]; then
  echo "Installing the web app (first run only)..."
  (cd web && npm ci --no-audit --no-fund) || exit 1
fi
# Build again whenever a source file is newer than the last build.
if [ ! -f web/.next/BUILD_ID ] || [ -n "$(find web/app web/components web/lib web/public \
     web/package.json web/next.config.ts -newer web/.next/BUILD_ID -print -quit 2>/dev/null)" ]; then
  echo "Building the web app..."
  (cd web && npm run -s build) || exit 1
fi

# The API in the background; stopping this script stops it too.
"$VENV/bin/python" -m uvicorn jobradar.web.server:app --host 127.0.0.1 --port 8765 &
API_PID=$!
trap 'kill $API_PID 2>/dev/null' EXIT
trap 'exit 130' INT TERM

# Open the page once both answer (the page reaches the API through /api).
( for _ in $(seq 60); do
    curl -fs -m 2 "$URL/api/state" >/dev/null && { open_page; break; }
    sleep 1
  done ) &

echo "Job Radar: $URL  (API on $API; Ctrl+C stops it)"
(cd web && npx next start -H 127.0.0.1 -p 3000)
