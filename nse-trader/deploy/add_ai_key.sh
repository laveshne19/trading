#!/usr/bin/env bash
# Asks for the BluesMinds key (hidden) and saves it for the AI view. Run on the VPS:
#   docker exec -it nse-bot bash /opt/code/nse-trader/deploy/add_ai_key.sh
# Other lines in the file (Groww keys) are kept. The running bot picks it up within a minute.
set -eu
f="${KEY_FILE:-/data/groww.env}"
read -rsp "Paste your BluesMinds key, then press Enter: " k || true
echo
# A browser terminal can wrap a paste in marker codes; drop those and any spaces.
k="$(printf '%s' "$k" | sed -e 's/\x1b\[20[01]~//g' -e 's/\^\[\[20[01]~//g' -e 's/\[20[01]~//g' | tr -d '[:space:][:cntrl:]')"
if [ "${#k}" -lt 20 ]; then
  echo "Nothing saved: that key is too short (${#k} characters). Please run the command again."
  exit 1
fi
touch "$f"; chmod 600 "$f"
sed -i '/^BLUESMINDS_API_KEY=/d' "$f"
if [ -n "$(tail -c1 "$f")" ]; then echo >> "$f"; fi
printf 'BLUESMINDS_API_KEY=%s\n' "$k" >> "$f"
echo "Saved: ${#k} characters. The AI view starts within a few minutes."
