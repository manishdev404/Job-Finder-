#!/bin/bash
# Linux: crawl every company at 12:30, 2:30, 4:30 ... (every 2 hours on the
# half hour, day and night) while you are logged in, with no page and no
# terminal. A systemd timer keeps the time, so nothing of Job Radar runs
# between slots: at each one it starts timed-crawl.sh, which crawls, emails
# what is new and exits. A slot missed while the laptop was asleep or off runs
# once when it is back.
#
#   ./timer.sh on       set it up (once; it stays on after restarts)
#   ./timer.sh off      take it away again
#   ./timer.sh status   the next slot and how the last crawls went
#   ./timer.sh now      crawl now, outside the schedule
#   ./timer.sh log      the last crawl's output
set -euo pipefail
cd "$(dirname "$0")"
DIR="$(pwd)"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
NAME=jobradar-crawl

on() {
  [ -x .venv-linux/bin/python ] || { echo "Run ./start.sh once first: it installs what the crawler needs."; exit 1; }
  [ -f config.yaml ] || { echo "config.yaml is missing: cp config.example.yaml config.yaml, then edit it."; exit 1; }
  mkdir -p "$UNITS"
  # systemd reads % in a unit as a specifier: double any in the folder's path.
  local exe="${DIR//%/%%}/timed-crawl.sh"

  # Run through bash, not as a program: an editor or a checkout that saves
  # timed-crawl.sh again drops its executable bit, and systemd would then
  # refuse the slot ("203/EXEC ... Permission denied").
  cat > "$UNITS/$NAME.service" <<EOF
[Unit]
Description=Job Radar: crawl every company, score and email what is new

[Service]
Type=oneshot
ExecStart=/bin/bash "$exe"
# In the background at low priority, so the laptop stays as quick as before.
Nice=10
IOSchedulingClass=idle
# A crawl takes about 20 minutes; one that hangs is stopped before the next slot.
TimeoutStartSec=110min
EOF

  cat > "$UNITS/$NAME.timer" <<EOF
[Unit]
Description=Job Radar: crawl at 12:30, 2:30, 4:30 ... (every 2 hours on the half hour)

[Timer]
OnCalendar=*-*-* 00/2:30:00
# A slot missed while the laptop was off runs once when it is back on.
Persistent=true
AccuracySec=1min

[Install]
WantedBy=timers.target
EOF

  systemctl --user daemon-reload
  systemctl --user enable --now "$NAME.timer"
  echo "On. Job Radar now crawls every 2 hours on the half hour while you are logged in."
  status
}

off() {
  systemctl --user disable --now "$NAME.timer" 2>/dev/null || true
  systemctl --user stop "$NAME.service" 2>/dev/null || true
  rm -f "$UNITS/$NAME.service" "$UNITS/$NAME.timer"
  systemctl --user daemon-reload
  echo "Off. No more timed crawls; ./timer.sh on brings them back."
}

status() {
  systemctl --user list-timers "$NAME.timer" --all --no-pager
  # A oneshot service is "activating" for as long as its crawl runs, never "active".
  if [ "$(systemctl --user is-active "$NAME.service" 2>/dev/null)" = activating ]; then
    local batch
    batch=$(grep -o 'batch [0-9]*/[0-9]*' logs/timed-crawl.log 2>/dev/null | tail -1)
    echo; echo "A crawl is running now${batch:+, at $batch} (./timer.sh log shows more)."
  fi
  echo; echo "Last crawls:"
  grep 'timed crawl:' jobradar.log 2>/dev/null | tail -n 6 || echo "  none yet"
}

now() {
  systemctl --user start --no-block "$NAME.service" \
    || { echo "The timer is not set up: run ./timer.sh on first."; exit 1; }
  echo "Crawling in the background. ./timer.sh log shows its progress."
}

log() {
  [ -f logs/timed-crawl.log ] || { echo "No timed crawl has run yet."; exit 0; }
  tail -n 40 logs/timed-crawl.log
}

case "${1:-}" in
  on|off|status|now|log) "$1" ;;
  *) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
