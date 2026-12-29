#!/usr/bin/env bash
# One-time setup of the nse-trader bot on a Linux VPS (tested for Rocky Linux /
# RHEL-style and Debian/Ubuntu). Run as root:
#   curl -fsSL https://raw.githubusercontent.com/laveshne19/trading/claude/cool-ritchie-0jdanj/nse-trader/deploy/setup_vps.sh | bash
# It installs into /opt/trading, runs as the unprivileged user "nsebot", and
# starts the bot in PAPER mode every weekday at 09:05 IST until the close.
# It never turns on live trading and never writes your Groww keys.
set -euo pipefail

REPO_URL="https://github.com/laveshne19/trading.git"
BRANCH="claude/cool-ritchie-0jdanj"
APP_DIR="/opt/trading"
BOT_DIR="$APP_DIR/nse-trader"
BOT_USER="nsebot"

[ "$(id -u)" -eq 0 ] || { echo "Run this as root (or with sudo)."; exit 1; }

echo "==> Installing git and Python 3.12"
if command -v dnf >/dev/null 2>&1; then
  dnf install -y git python3.12 python3.12-pip >/dev/null 2>&1 || dnf install -y git python3 python3-pip
elif command -v apt-get >/dev/null 2>&1; then
  apt-get update -y && apt-get install -y git python3 python3-venv python3-pip
fi
PY="$(command -v python3.12 || command -v python3.11 || command -v python3)"
"$PY" -c 'import sys; assert (3,10) <= sys.version_info[:2] < (3,13), sys.version' \
  || { echo "Need Python 3.10-3.12 (Groww's library does not install on 3.13). Found: $($PY -V)"; exit 1; }

echo "==> Creating user $BOT_USER"
id "$BOT_USER" >/dev/null 2>&1 || useradd --system --create-home --shell /bin/bash "$BOT_USER"

echo "==> Getting the code into $APP_DIR"
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" fetch -q origin "$BRANCH" && git -C "$APP_DIR" checkout -q "$BRANCH" && git -C "$APP_DIR" pull -q --ff-only
else
  git clone -q -b "$BRANCH" "$REPO_URL" "$APP_DIR"
fi
chown -R "$BOT_USER:$BOT_USER" "$APP_DIR"

echo "==> Python environment and Groww library"
sudo -u "$BOT_USER" "$PY" -m venv "$BOT_DIR/.venv"
sudo -u "$BOT_USER" "$BOT_DIR/.venv/bin/pip" install -q --upgrade pip
sudo -u "$BOT_USER" "$BOT_DIR/.venv/bin/pip" install -q growwapi

if [ ! -f "$BOT_DIR/.env" ]; then
  cp "$BOT_DIR/.env.example" "$BOT_DIR/.env"
  chown "$BOT_USER:$BOT_USER" "$BOT_DIR/.env"
fi
chmod 600 "$BOT_DIR/.env"

echo "==> systemd service and weekday timer (09:05 IST)"
cat > /etc/systemd/system/nse-bot.service <<UNIT
[Unit]
Description=nse-trader bot (one trading day)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$BOT_USER
WorkingDirectory=$BOT_DIR
Environment=TZ=Asia/Kolkata
Environment=PYTHONUNBUFFERED=1
ExecStart=$BOT_DIR/.venv/bin/python nse.py bot run
ExecStopPost=$BOT_DIR/deploy/daily_summary.sh
Restart=on-failure
RestartSec=30
UNIT

cat > /etc/systemd/system/nse-bot.timer <<UNIT
[Unit]
Description=Start the nse-trader bot every weekday before the open

[Timer]
OnCalendar=Mon..Fri 09:05 Asia/Kolkata
Persistent=false

[Install]
WantedBy=timers.target
UNIT

chmod +x "$BOT_DIR/deploy/"*.sh
systemctl daemon-reload
systemctl enable --now nse-bot.timer

cat <<DONE

Setup finished. The bot is in PAPER mode (no real orders).
Next steps:
  1. Put your Groww key, TOTP secret and phone-alert topic in the .env file:
       nano $BOT_DIR/.env
  2. Check it can read your account (read-only):
       sudo -u $BOT_USER $BOT_DIR/.venv/bin/python $BOT_DIR/nse.py bot status --live
  3. It starts by itself at 09:05 IST on weekdays. To start it now:
       systemctl start nse-bot
     Watch it:   journalctl -u nse-bot -f
     Stop it:    systemctl stop nse-bot
DONE
