---
name: nse-order
description: >-
  Turns a triggered NSE signal into one ticket the user places in the Groww
  app. Picks the option strike (ATM by default), gets the premium, delta and
  lot size from Groww, sets the stop and target on the premium (or on the
  share price for MIS stocks), sizes whole lots to the per-trade max loss,
  checks margin with Groww's calculator, runs the risk gate (entry window,
  square-off time, daily loss, trades per day, expiry-day cutoff, options
  selling off), shows the ticket in Groww's own words, records the user's yes
  word for word, then records the fill. Groww's connector cannot place
  orders: the user does. Use when the user says "take the trade", "buy the
  call", "buy the put", "size it", "make the order", "how many lots",
  "place it", "I'm in at", "got filled", or right after /nse-signal triggers.
---

# nse-order

One trade, from signal to fill. Four gates, in order, every time:

1. The plan fits (a stop, a target at your reward:risk, at least 1 lot within max loss).
2. `risk` PASSes this exact order today.
3. The user types yes for this ticket. Record their words exactly.
4. The user places it in the Groww app. Nothing is sent from here.

## Options (index or stock): a call for a long view, a put for a short view

1. Strike from the signal price:

```bash
python3 nse-trader/nse.py strike --underlying NIFTY --spot 25579.5 --direction short
```

   ATM by default; `--moneyness itm1` for a bit more delta, `otm1` is cheaper
   but needs a bigger move. Stocks need `--step` (look at the chain).

2. From Groww: the contract's LTP (`get_ltp(["nifty 22 dec 25600 PE"], "FNO", "fno")`,
   which gives the exact trading symbol like `NIFTY26D2225600PE`), the delta
   (`get_greeks_for_fno_contract`, or `get_greeks_for_fno_symbol` for the whole chain),
   the lot size and expiry (`get_open_interest_analysis` metrics). Without a
   delta the plan uses 0.5 and says so.

3. Plan and size:

```bash
python3 nse-trader/nse.py plan --kind OPT --symbol NIFTY26D2225600PE --strike 25600 --option-type PE \
  --premium 95 --delta 0.48 --lot-size 65 --expiry 2026-12-22 --write
```

   Stop rule on the underlying: `--stop or-mid` (default: the range
   midpoint), `or-far` (the other side of the range), `price:X`, `pct:X`.
   The premium stop is delta x the underlying's stop distance, capped at
   `max_option_stop_pct` (40%) of the premium. `--rr 2` for a 2R target.

## Intraday stocks (MIS) and futures

```bash
python3 nse-trader/nse.py plan --kind EQ --symbol RELIANCE --stop price:1240 --rr 2 --write
python3 nse-trader/nse.py plan --kind FUT --symbol NIFTY26DECFUT --lot-size 65 --expiry 2026-12-29 --write
```

   Short views sell first and buy back by the square-off time (MIS only).
   Futures are off until the user sets `allow.futures true`.

   Margin: Groww `calculate_equity_margin(trading_symbol, qty, product="MIS",
   transaction_type, order_type="LIMIT", price)` or `calculate_fno_margin(...)`.
   Pass the figure to the risk check.

## If the plan refuses

"No size fits: 1 lot risks Rs X at the stop" means the stop is too far for
the max loss. Tell the user that. Options: skip the trade, a tighter stop
that still makes sense (the range midpoint, a recent 5-minute swing), or a
cheaper contract. Never raise the max loss to make a trade fit unless the
user asks for that change in their rules, as a rule change, not for this one
trade.

## Risk, ticket, yes

```bash
python3 nse-trader/nse.py risk --write [--margin-required 61800]
python3 nse-trader/nse.py ticket show
```

On BLOCK: give the reasons and stop. On PASS: show the ticket text as
printed, then ask: "Do you want to place this? Reply yes to approve this exact
ticket." Then:

```bash
python3 nse-trader/nse.py ticket approve --reply "<the user's words, exactly>"
```

The approve step re-runs the risk check at that moment. A clear no ("no",
"skip", "yes but not now") is logged and that ticket is closed for good: a
new plan is needed to revisit it. Anything in between ("ok", "sure",
"hmm") logs nothing: ask once more, plainly, for a yes or a no.

## After they place it

Ask for the fill price from the Groww order book (or read it with
`get_order_details` if they give you the Groww order id), then:

```bash
python3 nse-trader/nse.py ticket fill --price 95.5 [--qty 65]
```

Remind them to put in the stop-loss order shown on the ticket right away.
If the limit never filled: `ticket cancel`. Then hand off to `nse-monitor`.
