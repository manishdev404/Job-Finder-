#!/bin/bash
# Starts the web app: the Python API on :8765 and the Next.js page (web/) on
# :3000, which forwards /api/* to it. Secrets come from .env via load-env.sh,
# shared with run.sh. start.bat runs this on Windows (through Git Bash).
cd "$(dirname "$0")" || exit 1
. ./load-env.sh
export PYTHONIOENCODING=utf-8
UV=./.venv/bin/uvicorn; [ -x "$UV" ] || UV=./.venv/Scripts/uvicorn

command -v npm >/dev/null || { echo "Node.js is missing: install Node.js 20.9 or newer (https://nodejs.org)."; exit 1; }
[ -d web/node_modules ] || (cd web && npm ci --no-audit --no-fund) || exit 1
if [ ! -f web/.next/BUILD_ID ] || [ -n "$(find web/app web/components web/lib web/public \
     web/package.json web/next.config.ts -newer web/.next/BUILD_ID -print -quit 2>/dev/null)" ]; then
  echo "Building the web app..."
  (cd web && npm run -s build) || exit 1
fi

"$UV" jobradar.web.server:app --host 127.0.0.1 --port 8765 "$@" &
API_PID=$!
trap 'kill $API_PID 2>/dev/null' EXIT
trap 'exit 130' INT TERM
cd web && npx next start -H 127.0.0.1 -p 3000
