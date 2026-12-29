#!/usr/bin/env bash
# Runs inside the nse-bot container (Hostinger Docker manager).
# Starts the bot in PAPER mode every weekday at 09:05 IST and lets it run to
# the close. Waits quietly until Groww keys are set in the project environment.
set -u
export TZ=Asia/Kolkata PYTHONUNBUFFERED=1
CODE=/opt/code/nse-trader
cd "$CODE" || exit 1
[ -e data ] || ln -s /data data
: > data/last_run.log  # fresh log on every start, so old errors do not linger on the dashboard

# Hostinger caps each environment value at 256 characters and Groww keys are
# longer, so a key can be split into NAME_1, NAME_2, ... and is joined here.
join_parts() {  # var name
  local name=$1 joined="" i part
  [ -n "${!name:-}" ] && return 0
  for i in 1 2 3 4 5 6; do
    part="${name}_$i"
    joined+="$(printf '%s' "${!part:-}" | tr -d '[:space:]')"
  done
  [ -n "$joined" ] && export "$name=$joined"
  return 0
}
# Keys can also live in /data/groww.env (KEY=VALUE lines, written once from the
# VPS terminal). Read as plain text, never executed. Values already set win.
if [ -f /data/groww.env ]; then
  while IFS='=' read -r k v; do
    case "$k" in GROWW_API_KEY|GROWW_TOTP_SECRET|GROWW_ACCESS_TOKEN|GROWW_API_SECRET|BLUESMINDS_API_KEY) ;; *) continue ;; esac
    v="$(printf '%s' "$v" | tr -d '[:space:]')"
    [ -n "$v" ] && [ -z "${!k:-}" ] && export "$k=$v"
  done < /data/groww.env
fi
join_parts GROWW_API_KEY
join_parts GROWW_ACCESS_TOKEN
join_parts GROWW_TOTP_SECRET

push() {  # title, body
  [ -n "${NTFY_TOPIC:-}" ] || return 0
  curl -fsS -m 10 -H "Title: $1" -d "$2" "https://ntfy.sh/$NTFY_TOPIC" >/dev/null 2>&1 || true
}

have_creds() {
  [ -n "${GROWW_ACCESS_TOKEN:-}" ] && return 0
  [ -n "${GROWW_API_KEY:-}" ] && { [ -n "${GROWW_TOTP_SECRET:-}" ] || [ -n "${GROWW_API_SECRET:-}" ]; }
}

# Dashboard (needs DASHBOARD_PASSWORD); restarts itself if it stops. Trade buttons only over HTTPS.
( while true; do python -m nse_trader.bot.dashboard; sleep 10; done ) &


# Backtests for the dashboard, once a day, when Groww market data works (needs the Trading API subscription).
run_backtests() {
  local day; day=$(date +%F)-$(git rev-parse --short HEAD 2>/dev/null || echo x)
  [ -f "data/backtest_${day}.done" ] && return 0
  python nse.py bot backtest --strategy orb --days 60 > data/backtest_orb.json.tmp 2> data/backtest_orb.err \
    && sed -n '/^{/,$p' data/backtest_orb.json.tmp > data/backtest_orb.json || echo "BACKTEST orb exit $?"
  python nse.py bot backtest --strategy btst --days 120 > data/backtest_btst.json.tmp 2> data/backtest_btst.err \
    && sed -n '/^{/,$p' data/backtest_btst.json.tmp > data/backtest_btst.json || echo "BACKTEST btst exit $?"
  python nse.py bot backtest --strategy gap --days 120 --lot-size NIFTY=65 --lot-size BANKNIFTY=30 \
    > data/backtest_gap.json.tmp 2> data/backtest_gap.err \
    && sed -n '/^{/,$p' data/backtest_gap.json.tmp > data/backtest_gap.json || echo "BACKTEST gap exit $?"
  [ -s data/backtest_orb.json ] && grep -q '"trades"' data/backtest_orb.json && touch "data/backtest_${day}.done"
  for k in orb btst gap; do  # one-line summary in the log (results only, no trade list)
    echo "BACKTEST $k: $(python -c "import json,sys;d=json.load(open('data/backtest_$k.json'));print({x:d.get(x) for x in ('days','trades','win_rate_pct','avg_win_inr','avg_loss_inr','net_pnl_inr','max_drawdown_inr','charges_inr','symbols')})" 2>&1 | head -c 900)"
    echo "BACKTEST $k errors: $(tail -n 3 data/backtest_$k.err 2>/dev/null | head -c 600) | files: $(ls data/ | grep -i backtest | tr '\n' ' ') | tmp: $(head -c 300 data/backtest_$k.json.tmp 2>/dev/null)"
  done
  return 0
}
have_creds && ( run_backtests ) &

# Market research for the dashboard (movers, overnight picks, crude, news); read-only.
( sleep 20; while true; do python -m nse_trader.bot.research; sleep 60; done ) &

# AI market view for the dashboard; reads research.json only, never trades. Off without BLUESMINDS_API_KEY.
( unset ${!GROWW_@} DASHBOARD_PASSWORD NTFY_TOPIC
  sleep 60; while true; do python -m nse_trader.bot.ai_view; sleep 60; done ) &

push "nse-bot started" "Paper mode. $(have_creds && echo 'Groww keys found.' || echo 'Waiting for Groww keys in the Docker project environment.')"
ran_on="" warned_on="" tries=0
bt_tried=""
while true; do
  day=$(date +%F); dow=$(date +%u); hhmm=$(date +%H%M)
  # Fresh backtests each weekday morning before the open (one try a day; a restart tries again).
  if [ "$dow" -le 5 ] && [ "$hhmm" -ge 0800 ] && [ "$hhmm" -lt 0900 ] && [ "$bt_tried" != "$day" ] && have_creds; then
    bt_tried="$day"; ( run_backtests ) &
  fi
  if [ "$dow" -le 5 ] && [ "$hhmm" -ge 0905 ] && [ "$hhmm" -lt 1530 ] && [ "$ran_on" != "$day" ]; then
    if ! have_creds; then
      if [ "$warned_on" != "$day" ]; then
        echo "$(date) no Groww keys yet, not trading today"
        push "nse-bot idle" "No Groww keys set, so no paper trading today."
        warned_on="$day"
      fi
    else
      # Read-only account check (positions, margin) so the log proves the Groww link works.
      python nse.py bot status --live 2>&1 | head -c 4000 || true
      # Live only when BOT_MODE=live and today is on/after BOT_LIVE_FROM (YYYY-MM-DD).
      mode=paper; run_args=""
      if [ "${BOT_MODE:-paper}" = "live" ] && [ -n "${BOT_LIVE_FROM:-}" ] && [[ ! "$day" < "$BOT_LIVE_FROM" ]]; then
        mode=live; run_args="--live --yes-live"
        python nse.py config set bot.live_enabled true >/dev/null
        # live keeps the user's own limits
        python nse.py config set bot.max_trades_per_day 5 >/dev/null
        python nse.py config set bot.max_daily_loss_inr 5000 >/dev/null
      else
        python nse.py config set bot.live_enabled false >/dev/null
        # Paper test at full speed: same Rs 3000 per-trade risk as live, but a wider
        # watchlist and more trades, so 1-2 days give enough trades to judge. Loss limits stay real.
        python nse.py config set bot.max_trades_per_day 12 >/dev/null
        python nse.py config set bot.strategies '["gap"]' >/dev/null  # ORB and BTST lost money in backtests: off until rebuilt
        python nse.py config set bot.max_daily_loss_inr 5000 >/dev/null
        python nse.py config set bot.orb_watchlist '["RELIANCE","HDFCBANK","ICICIBANK","SBIN","AXISBANK","KOTAKBANK","INFY","TCS","HCLTECH","BAJFINANCE","MARUTI","M&M","TATASTEEL","HINDALCO","LT","ITC","SUNPHARMA","DRREDDY","INDIGO","BPCL","ONGC","ASIANPAINT","TITAN","BHARTIARTL"]' >/dev/null
        python nse.py config set bot.btst_watchlist '["NIFTY","BANKNIFTY","RELIANCE","HDFCBANK","ICICIBANK","SBIN","AXISBANK","INFY","TCS","MARUTI","M&M","TATASTEEL","LT","SUNPHARMA","DIVISLAB","LAURUSLABS","INDIGO","BPCL","HINDPETRO","IOC","ONGC","ASIANPAINT"]' >/dev/null
      fi
      echo "$(date) starting the trading day ($mode)"
      [ "$mode" = live ] && push "nse-bot LIVE" "Bot started in LIVE mode on your Groww account. Limits: Rs 3000/trade, Rs 5000/day, 5 trades."
      python nse.py bot run $run_args 2>&1 | tee -a data/last_run.log; code=${PIPESTATUS[0]}
      tail -n 500 data/last_run.log > data/last_run.tmp && mv data/last_run.tmp data/last_run.log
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
