#!/usr/bin/env bash
# Runs inside the nse-bot container (Hostinger Docker manager).
# Starts the bot in PAPER mode every weekday at 09:05 IST and lets it run to
# the close. Waits quietly until Groww keys are set in the project environment.
set -u
export TZ=Asia/Kolkata PYTHONUNBUFFERED=1
CODE=/opt/code/nse-trader
cd "$CODE" || exit 1
[ -e data ] || ln -s /data data

push() {  # title, body
  [ -n "${NTFY_TOPIC:-}" ] || return 0
  curl -fsS -m 10 -H "Title: $1" -d "$2" "https://ntfy.sh/$NTFY_TOPIC" >/dev/null 2>&1 || true
}

have_creds() {
  [ -n "${GROWW_ACCESS_TOKEN:-}" ] && return 0
  [ -n "${GROWW_API_KEY:-}" ] && { [ -n "${GROWW_TOTP_SECRET:-}" ] || [ -n "${GROWW_API_SECRET:-}" ]; }
}

push "nse-bot started" "Paper mode. $(have_creds && echo 'Groww keys found.' || echo 'Waiting for Groww keys in the Docker project environment.')"
ran_on="" warned_on="" tries=0
while true; do
  day=$(date +%F); dow=$(date +%u); hhmm=$(date +%H%M)
  if [ "$dow" -le 5 ] && [ "$hhmm" -ge 0905 ] && [ "$hhmm" -lt 1530 ] && [ "$ran_on" != "$day" ]; then
    if ! have_creds; then
      if [ "$warned_on" != "$day" ]; then
        echo "$(date) no Groww keys yet, not trading today"
        push "nse-bot idle" "No Groww keys set, so no paper trading today."
        warned_on="$day"
      fi
    else
      echo "$(date) starting the trading day (paper)"
      python nse.py bot run; code=$?
      if [ $code -eq 0 ] || [ $tries -ge 3 ]; then
        ran_on="$day"; tries=0
        push "nse-trader day summary" "$(python nse.py bot status 2>&1 | head -c 3500)"
      else
        tries=$((tries + 1))
        echo "$(date) bot exited with $code, retry $tries of 3 in 2 minutes"
        push "nse-bot error" "Bot stopped with code $code. Retry $tries of 3. Check the project logs."
        sleep 120
      fi
    fi
  fi
  sleep 30
done
