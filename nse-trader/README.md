# NSE day trader for Groww

Intraday trading on NSE, run with Claude and your Groww account: index and
stock options (buying calls and puts), intraday stocks (MIS), and futures if
you switch them on.

It's an Indian-market version of the
[day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) flow
(scan, entry, exit plan, size, risk check, ticket, alerts), rebuilt for NSE
hours, rupees, lot sizes, weekly expiries and Groww's data.

## What it does and doesn't do

- **The ticket flow doesn't place orders.** Groww's Claude connector can read
  prices, candles, option chains, greeks, OI, margin and positions, but it has
  no order tool. You place every order in the Groww app, from a ticket that
  spells out exactly what to type. The separate auto-trading bot (below) can
  place orders through Groww's own Trade API, but only once you switch it on.
- **No trade without your yes.** Each ticket needs a risk-check PASS from that
  day and an explicit yes from you, recorded word for word.
- **Most intraday F&O traders lose money.** SEBI's studies put it at about 9
  in 10. The rules here keep each loss and each day's losses small. They
  don't make trades win.

## The flow

```
morning     day start      Groww calendar + margin recorded
            nse-scan       Nifty/Bank Nifty OI, PCR, expiry; F&O movers
09:30 on    nse-signal     15-min opening range breaks on a closed 5-min bar
on trigger  nse-order      strike -> plan -> size -> risk -> ticket -> your yes
            (you place it in Groww, then tell Claude the fill)
while open  nse-monitor    stop / target / square-off by 15:10
end of day  day show       trades, gross P&L, rules held
```

In Claude Code, from this repo, just say "start my trading day" or use
`/nse-trader`. The five skills live in `.claude/skills/`.

## Commands

Run them from the repo root. They need Python 3.8+ and nothing else to install.

```bash
python3 nse-trader/nse.py config init                    # your rules, data/config.json
python3 nse-trader/nse.py config set max_loss_per_trade_inr 1000
python3 nse-trader/nse.py day start --trading-day yes --available-margin 156160 --clear-cash 0
python3 nse-trader/nse.py signal --candles nse-trader/data/candles/NIFTY.json --symbol NIFTY --write
python3 nse-trader/nse.py strike --underlying NIFTY --spot 25579.5 --direction short
python3 nse-trader/nse.py plan --kind OPT --symbol NIFTY26D2225600PE --premium 95 --delta 0.48 \
    --lot-size 65 --expiry 2026-12-22 --stop price:25610 --write
python3 nse-trader/nse.py risk --write
python3 nse-trader/nse.py ticket show
python3 nse-trader/nse.py ticket approve --reply "yes"
python3 nse-trader/nse.py ticket fill --price 95.5
python3 nse-trader/nse.py monitor --ltp NIFTY26D2225600PE=118
python3 nse-trader/nse.py ticket exit --price 117 --reason target
python3 nse-trader/nse.py day show
python3 nse-trader/nse.py ticket log
```

`--now "YYYY-MM-DD HH:MM"` pins the clock (IST) to replay a past day.

## Default rules

| rule | default |
| --- | --- |
| capital | Rs 1,50,000 |
| max loss per trade / per day | Rs 1,500 / Rs 3,000 |
| trades per day | 3 |
| min reward:risk | 1.5 |
| new entries | 09:30 to 14:30 IST |
| square off by | 15:10 IST |
| options buying / intraday stocks | on |
| futures / options selling | off |
| no new option buys on expiry day after | 13:00 |
| option stop cap | 40% of premium |

Set your own with `config set`. A trade whose stop costs more than your max
loss even at 1 lot is refused, not shrunk.

## Auto-trading bot

`python3 nse-trader/nse.py bot ...` trades by itself through Groww's official
Trade API (`pip install growwapi` on the machine that runs it). It is **paper
trading by default**: simulated fills on real Groww prices, with slippage and
Rs 20/order + taxes taken off.

**No bot guarantees a profit.** These strategies lose on many days. The rules
only cap how much: they cannot make a trade win.

Setup:

1. `cp nse-trader/.env.example nse-trader/.env` and fill in your Groww API key
   + TOTP secret (or a daily access token). `.env` is git-ignored; never commit
   it. Paper mode uses these only to read prices.
2. Paper first, for at least a couple of weeks:
   `python3 nse-trader/nse.py bot run` (runs 09:15 to 15:30 IST, then exits).
   `bot run --once` runs a single check. `bot status` shows today's trades and
   P&L; the paper journal is `data/bot/paper/journal.json`.
3. Backtest: `bot backtest --strategy btst --days 60` (or `--strategy orb`).
   Option backtests are modelled from the underlying's candles and are only
   approximate.

Going live needs all three of: `config set bot.live_enabled true`, the `--live`
flag, and credentials in `.env`. Groww also requires your static IP to be
whitelisted for API orders (SEBI retail-algo rules). On each live day you type
a confirmation phrase once (`--yes-live` skips it for a scheduled run):

```bash
python3 nse-trader/nse.py bot run --live
python3 nse-trader/nse.py bot kill            # no new orders
python3 nse-trader/nse.py bot kill --flatten  # running bot closes everything
python3 nse-trader/nse.py bot flatten --live  # close the bot's positions now
python3 nse-trader/nse.py bot kill --off
```

Limits (`bot.*` in `data/config.json`): Rs 3,000 max loss a trade, Rs 5,000 a
day (realised + open; new entries stop for the day once hit), 5 entries a day,
intraday entries 09:30-14:30, intraday square-off 15:10, at most 2 orders a
second. Live trades share `data/journal.json` with your manual tickets, so
both count against the same limits.

How it protects you: every entry is followed at once by a stop order at the
exchange (SL-M for stocks and futures; SL with a limit buffer for options,
which NSE doesn't allow as SL-M). The stop is only ever tightened (to
break-even at 1R, then trailing), never widened or removed. If the stop
can't be placed, the position is closed at market immediately. On restart it
re-reads positions and orders from Groww and never sends the same order twice.

Strategies (`bot.strategies`): `orb` (opening-range breakout on 5-minute
candles, intraday stock trades) and `btst` (options bought 15:15-15:25 when
the stock or index closes at the top or bottom of its range with the daily
trend, sold next morning 09:15-09:45 at the target or by 09:45). Crude oil
acts as a filter: set `bot.crude.trading_symbol` to the current MCX crude
future, and on days crude moves more than 1% the bot skips trades that go
against the usual link (crude down: no shorts on INDIGO, paints and OMCs, no
longs on ONGC/OIL). BTST risk is sized as if the option can gap 50% through
its stop overnight, and its stop is placed again at 09:15 because DAY orders
expire at the close.

## Tests

```bash
python3 -m unittest discover -s nse-trader/tests -v
```

Offline tests on real Groww 5-minute candles for Nifty 50 and Reliance from
21 Dec 2026. The bot tests use a paper broker and a fake Groww client; no
network or credentials needed.

## Files

Your data stays in `nse-trader/data/`, which git ignores (set
`NSE_TRADER_DATA` to keep it somewhere else): config, today's session, saved
candles, the current signal/plan/order/risk verdict, and `journal.json`, the
record of every approval, fill and exit.

### Running it on a server (always on, works from your phone)

The bot should run on a server with a fixed IP, not on a laptop: Groww needs
that IP whitelisted for API orders, and a server keeps running when your
computer is off. On a Linux VPS, as root, run:

```bash
curl -fsSL https://raw.githubusercontent.com/laveshne19/trading/claude/cool-ritchie-0jdanj/nse-trader/deploy/setup_vps.sh | bash
```

It installs the bot under `/opt/trading` for a separate `nsebot` user, in
paper mode, and starts it at 09:05 IST every weekday (systemd timer
`nse-bot.timer`). Then put your keys in `/opt/trading/nse-trader/.env`.

Phone alerts: install the free ntfy app, subscribe to a long random topic and
set `NTFY_TOPIC` in `.env`. You get a push for every fill, exit, stop change,
the daily-loss halt, any failed stop (urgent), and a summary after the close.
