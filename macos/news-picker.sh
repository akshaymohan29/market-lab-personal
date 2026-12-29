#!/bin/bash
# Keep the two daily news scans running independently of the dashboard.
set -eu
cd "$(dirname "$0")/.."
label=local.marketlab.newspicker
domain="gui/$(id -u)"
plist="$HOME/Library/LaunchAgents/$label.plist"
case "${1:-}" in
  run) exec .venv/bin/python -m lab.news_picker ;;
  disable)
    if launchctl print "$domain/$label" >/dev/null 2>&1; then launchctl bootout "$domain/$label"; fi
    if [ -f "$plist" ]; then mv "$plist" "$plist.disabled"; fi
    ;;
  enable|preview)
    mkdir -p data/reports/news-picker
    draft="data/reports/news-picker/$label.plist"
    .venv/bin/python - "$draft" "$label" <<'PY'
import plistlib
import sys
from pathlib import Path
from lab.news_picker import HOURS
root = Path.cwd()
draft, label = sys.argv[1:]
log = str(root / "data/reports/news-picker/schedule.log")
options = dict(Label=label, WorkingDirectory=str(root), RunAtLoad=True,
               ProgramArguments=[str(root / ".venv/bin/python"), "-m", "lab.news_picker", "--due"],
               StartCalendarInterval=[dict(Hour=h, Minute=0) for h in HOURS],
               StandardOutPath=log, StandardErrorPath=log)
Path(draft).write_bytes(plistlib.dumps(options))
PY
    plutil -lint "$draft"
    if [ "$1" = preview ]; then exit 0; fi
    mkdir -p "$HOME/Library/LaunchAgents"
    if launchctl print "$domain/$label" >/dev/null 2>&1; then launchctl bootout "$domain/$label"; fi
    cp "$draft" "$plist"
    launchctl bootstrap "$domain" "$plist"
    launchctl print "$domain/$label"
    ;;
  *) echo 'Usage: bash macos/news-picker.sh run|enable|preview|disable'; exit 2 ;;
esac
