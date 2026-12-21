# NSE day trader for Groww

Intraday trading on NSE, run with Claude and your Groww account: index and
stock options (buying calls and puts), intraday stocks (MIS), and futures if
you switch them on.

It's an Indian-market version of the
[day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) flow
(scan, entry, exit plan, size, risk check, ticket, alerts), rebuilt for NSE
hours, rupees, lot sizes, weekly expiries and Groww's data.

## What it does and doesn't do

- **It doesn't place orders.** Groww's Claude connector can read prices,
  candles, option chains, greeks, OI, margin and positions, but it has no
  order tool. You place every order in the Groww app, from a ticket that
  spells out exactly what to type.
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

## Tests

```bash
python3 -m unittest discover -s nse-trader/tests -v
```

Offline tests on real Groww 5-minute candles for Nifty 50 and Reliance from
21 Dec 2026.

## Files

Your data stays in `nse-trader/data/`, which git ignores (set
`NSE_TRADER_DATA` to keep it somewhere else): config, today's session, saved
candles, the current signal/plan/order/risk verdict, and `journal.json`, the
record of every approval, fill and exit.
