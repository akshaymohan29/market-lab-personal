#!/bin/bash
# Starts the dashboard at http://localhost:8810 (and opens it). If it is already running, just opens it.
usage() {
  echo "Usage: bash run.sh [--upstox]"
  echo "  --upstox  Prompt for an Upstox Analytics Token unless UPSTOX_ACCESS_TOKEN is set."
  echo "  --upstock is also accepted."
}
if (( $# > 1 )); then
  usage >&2
  exit 2
fi
upstox=0
case "${1:-}" in
  "") ;;
  --upstox|--upstock) upstox=1 ;;
  --help|-h) usage; exit 0 ;;
  *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
esac
cd "$(dirname "$0")"
URL=http://localhost:8810
opener=$(command -v open || command -v xdg-open || echo true)
if curl -s -m 2 -o /dev/null "$URL/api/status"; then
  if (( upstox )); then
    echo "Market Lab is already running. Press Ctrl+C in its server Terminal, then run: bash run.sh --upstox"
    exit 1
  fi
  echo "Already running: $URL"
  "$opener" "$URL"
  exit 0
fi
[ -x .venv/bin/python ] || { echo "Run ./install.sh first."; exit 1; }
if (( upstox )); then
  if [[ -n "${UPSTOX_ACCESS_TOKEN:-}" ]]; then
    echo "Using UPSTOX_ACCESS_TOKEN from this shell."
  else
    IFS= read -r -s -p "Upstox Analytics Token (input hidden): " UPSTOX_ACCESS_TOKEN || exit 1
    printf '\n'
    if [[ -z "$UPSTOX_ACCESS_TOKEN" ]]; then
      echo "No token entered."
      exit 1
    fi
    export UPSTOX_ACCESS_TOKEN
  fi
fi
( sleep 4; "$opener" "$URL" ) >/dev/null 2>&1 &
exec .venv/bin/python -u app.py
