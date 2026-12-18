#!/bin/bash
# Run from any directory. launchd uses the Mac's local time.
set -eu
cd "$(dirname "$0")/.."
label=local.marketlab.dailycheck
domain="gui/$(id -u)"
plist="$HOME/Library/LaunchAgents/$label.plist"
case "${1:-}" in
  run)
    .venv/bin/python -m unittest discover -s tests -p test_daily_check.py
    shift
    exec .venv/bin/python -m lab.daily_check "$@"
    ;;
  disable)
    launchctl bootout "$domain/$label" || true
    if [ -f "$plist" ]; then mv "$plist" "$plist.disabled"; fi
    ;;
  enable|preview)
    if [ "${2:-}" != "--repair" ] && [ -n "${2:-}" ]; then exit 2; fi
    mkdir -p data/reports/daily-check
    draft="data/reports/daily-check/$label.plist"
    .venv/bin/python - "$draft" "$label" "${2:-}" <<'PY'
import plistlib,sys
from pathlib import Path
root=Path.cwd()
draft,label,mode=sys.argv[1:]
log=str(root/'data/reports/daily-check/schedule.log')
config=dict(Label=label, WorkingDirectory=str(root),
            ProgramArguments=['/bin/bash',str(root/'macos/daily-check.sh'),'run']+([mode] if mode else []),
            StartCalendarInterval=[dict(Weekday=i,Hour=19,Minute=30) for i in range(1,6)],
            StandardOutPath=log,StandardErrorPath=log)
Path(draft).write_bytes(plistlib.dumps(config))
PY
    plutil -lint "$draft"
    if [ "$1" = preview ]; then exit 0; fi
    mkdir -p "$HOME/Library/LaunchAgents"
    if launchctl print "$domain/$label" >/dev/null 2>&1; then launchctl bootout "$domain/$label"; fi
    cp "$draft" "$plist"
    launchctl bootstrap "$domain" "$plist"
    launchctl print "$domain/$label"
    ;;
  *) echo 'Usage: bash macos/daily-check.sh run|enable|preview [--repair] or disable'; exit 2 ;;
esac
