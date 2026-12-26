#!/usr/bin/env bash
# Sends the bot's end-of-day status to the phone (ntfy) after each run.
cd "$(dirname "$0")/.." || exit 0
TOPIC="$(grep -E '^NTFY_TOPIC=' .env 2>/dev/null | cut -d= -f2- | tr -d '[:space:]')"
[ -n "$TOPIC" ] || exit 0
SUMMARY="$(.venv/bin/python nse.py bot status 2>&1 | head -c 3500)"
curl -fsS -m 10 -H "Title: nse-trader day summary" -d "$SUMMARY" "https://ntfy.sh/$TOPIC" >/dev/null || true
