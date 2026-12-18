#!/bin/bash
# Starts the dashboard at http://localhost:8810 (and opens it). If it is already running, just opens it.
cd "$(dirname "$0")"
URL=http://localhost:8810
opener=$(command -v open || command -v xdg-open || echo true)
if curl -s -m 2 -o /dev/null "$URL/api/status"; then
  if [[ "${1:-}" == --upstox ]]; then
    echo "Market Lab is already running. Stop its server before starting with an Upstox token."
    exit 1
  fi
  echo "Already running: $URL"
  "$opener" "$URL"
  exit 0
fi
[ -x .venv/bin/python ] || { echo "Run ./install.sh first."; exit 1; }
if [[ "${1:-}" == --upstox && -z "${UPSTOX_ACCESS_TOKEN:-}" ]]; then
  IFS= read -r -s -p "Upstox Analytics Token: " UPSTOX_ACCESS_TOKEN || exit 1
  printf '\n'
  if [[ -z "$UPSTOX_ACCESS_TOKEN" ]]; then
    echo "No token entered."
    exit 1
  fi
  export UPSTOX_ACCESS_TOKEN
fi
( sleep 4; "$opener" "$URL" ) >/dev/null 2>&1 &
exec .venv/bin/python -u app.py
