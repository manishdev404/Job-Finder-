#!/bin/bash
# One timed crawl on Linux. The systemd timer that ./timer.sh sets up starts
# this at 12:30, 2:30, 4:30 ... (every 2 hours on the half hour). It reads
# every company's board, scores what is new, emails openings that are new
# since the last email (none: no email), then exits. Between slots nothing of
# Job Radar runs, and systemd ends anything this leaves behind, such as a
# headless browser.
#
# A one-line start/end note per slot goes to jobradar.log; the crawl's full
# output to logs/timed-crawl.log, replaced each slot so it never grows.
cd "$(dirname "$0")" || exit 1
PY=.venv-linux/bin/python
OUT=logs/timed-crawl.log
log() { echo "$(date '+%F %T') timed crawl: $*" >> jobradar.log; }

[ -x "$PY" ] || { log "no Python environment in .venv-linux - run ./start.sh once to install it"; exit 1; }

# One crawl at a time, also against one started with ./timer.sh now.
exec 9> .timed-crawl.lock
flock -n 9 || { log "the last crawl is still running; skipping this slot"; exit 0; }

# The web app (./start.sh) scans and emails on its own 2-hour timer: leave it to that.
if curl -s -m 3 -o /dev/null http://127.0.0.1:8765/; then
  log "the web app is running and scans by itself; skipping this slot"
  exit 0
fi

# After the lid opens, Wi-Fi takes a moment to come back: wait up to 10 minutes.
# Greenhouse is one of the boards the crawl reads anyway, so no new site is contacted.
tries=0
until curl -s -m 5 -o /dev/null https://boards-api.greenhouse.io/; do
  tries=$((tries + 1))
  [ "$tries" -ge 60 ] && { log "no internet for 10 minutes; skipping this slot"; exit 0; }
  sleep 10
done

# The web app's timer reads this as "a round started now", so opening the app
# during or just after this crawl does not start a second one.
printf '{"last": %s}\n' "$(date +%s)" > .auto_email.json

. ./load-env.sh
export PYTHONIOENCODING=utf-8
mkdir -p logs
started=$(date +%s)
log "started"
{
  echo "=== $(date '+%F %T') scan of every board"
  "$PY" -m jobradar.main scan --full
  echo "=== $(date '+%F %T') email of new openings"
  "$PY" -m jobradar.main digest --new-only
  echo "=== $(date '+%F %T') done"
} > "$OUT" 2>&1
found=$(grep '^all batches:' "$OUT" | tail -1)
mailed=$(grep -E '^(Sent to|Nothing to report)' "$OUT" | tail -1)
log "done in $(( ($(date +%s) - started) / 60 )) min. ${found:-scan gave no summary, see $OUT}. ${mailed}"
