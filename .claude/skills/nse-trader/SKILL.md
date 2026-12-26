---
name: nse-trader
description: >-
  Daily NSE day-trading playbook for a Groww account: intraday stocks (MIS),
  index and stock options (buying calls and puts), and futures if switched
  on. Runs the whole day in order: morning check of Groww's calendar and
  margin, the scan, the entry signal, the stop/target/size, the risk gate,
  a ticket the user places in the Groww app, then watching stop, target and
  square-off until flat. Groww's connector cannot place orders, so nothing
  here buys or sells: the user does, after typing yes. Use when the user says
  "start my trading day", "let's trade today", "run the day trader", "daily
  trades", "trade Nifty options today", "F&O intraday", "set my trading
  rules", "how did I do today", or asks to use the day trader on Groww.
argument-hint: "[start | rules | status | wrap up]"
---

# nse-trader

The day, start to finish, on NSE through Groww. Every step is a command in
`nse-trader/nse.py` (run from the repo root) plus a Groww connector call for
the data. The other skills do one step each; this one runs them in order.

Three facts to keep straight with the user, every day:

1. **Groww's connector has no order tool.** Claude reads prices, candles,
   option chains, greeks, OI, margin and positions. The user places, modifies
   and exits every order in the Groww app. Never say an order was placed.
2. **Every trade needs the user's yes, for that exact ticket.** No yes, no
   trade. A risk BLOCK is final for that ticket; do not talk around it.
3. **Most intraday F&O traders lose money** (SEBI's own studies put it at
   about 9 in 10). The rules here keep each loss small. They do not make a
   trade win. Say so plainly once a day, not on every message.

## Before the first day: the rules

If `nse-trader/data/config.json` does not exist:

```bash
python3 nse-trader/nse.py config init
python3 nse-trader/nse.py config show
```

Ask the user, in plain words, for each number and set it with
`config set KEY VALUE`:

- `capital_inr`: the money set aside for this. Only money they can afford to lose.
- `max_loss_per_trade_inr` (default 1500) and `max_daily_loss_inr` (3000).
- `max_trades_per_day` (3), `min_reward_risk` (1.5).
- `no_entries_before` "09:30", `no_entries_after` "14:30", `flat_by` "15:10" (IST).
- `allow.options_buy` (true), `allow.equity_intraday` (true), `allow.futures`
  (false), `allow.options_sell` (false: a naked short option has unlimited
  risk; leave it off unless they insist and understand it).
- `blocked`: names they never want to trade.

## The day

**1. Morning (before 09:15).** Call Groww `resolve_market_time_and_calendar`
and `get_available_margin_details`. Record what they said:

```bash
python3 nse-trader/nse.py day start --trading-day yes --available-margin <option_buy_balance_available> --clear-cash <clear_cash>
```

Use `option_buy_balance_available` for an options day, `mis_balance_available`
for a stocks day. If Groww says it is not a trading day, stop there. If clear
cash is negative, tell the user once: Groww is likely charging interest on
the debit.

Then check `get_my_trading_positions_today` for anything already open.

**2. Scan** with the `nse-scan` skill: index view (Nifty / Bank Nifty spot,
PCR, OI walls, expiry) and a short stock list from Groww's F&O movers and
technical screener. Agree a watchlist of 1 to 5 names with the user.

**3. Signal** with `nse-signal`, from 09:30: the 15-minute opening range
breaks on a closed 5-minute bar. Re-check every 5 minutes while waiting
(use `/loop 5m` only if the user asks for it).

**4. Order** with `nse-order` once a signal triggers: strike, plan, size,
risk check, ticket, the user's yes, then the user places it in Groww and
tells you the fill.

**5. Watch** with `nse-monitor`: LTPs from Groww against stop, target and
the square-off time. Tell the user the moment something hits. Record the exit.

**6. Wrap up** after the last exit:

```bash
python3 nse-trader/nse.py day show
python3 nse-trader/nse.py ticket log
```

Give the day in three lines: trades, gross P&L, and whether the rules held.
Charges (brokerage, STT, exchange fees, GST, stamp duty) come off the gross;
Groww's contract note has the exact figure.

## The clock

The commands read the container clock and convert to IST. Groww's
`result_timestamp` is the authority: if they disagree by more than a minute,
pass `--now "YYYY-MM-DD HH:MM"` with Groww's time.

## Files

Everything lives in `nse-trader/data/` (ignored by git): `config.json`,
`session.json`, `candles/`, `signal.json`, `plan.json`, `order.json`,
`risk.json`, `journal.json`. The journal is the record of every yes, fill and
exit.
