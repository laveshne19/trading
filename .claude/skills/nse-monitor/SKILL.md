---
name: nse-monitor
description: >-
  Watches open NSE intraday trades from the journal against live Groww prices:
  STOP HIT, TARGET HIT, SQUARE OFF SOON (10 minutes before your flat-by
  time), SQUARE OFF NOW, or HOLD, with open P&L. Records the exit and the
  gross P&L when the user closes the trade in Groww. Use when the user says
  "how's my trade", "check my position", "watch my stop", "has it hit the
  target", "should I exit", "I'm out at", "close the trade", "square off",
  "end of day", or right after /nse-order records a fill.
argument-hint: "[--every 1m]"
---

# nse-monitor

Getting out matters more than getting in. Every open trade ends by its stop,
its target or the flat-by time, whichever comes first. No holding overnight
on an intraday ticket.

## Check

1. Open trades: `python3 nse-trader/nse.py ticket log` (those marked OPEN).
2. Their prices from Groww, in one call: `get_ltp(["nifty 22 dec 25600 PE", ...], "FNO", "fno")`
   or `get_ltp(["RELIANCE"], "CASH", "Stocks")`. Use the trading symbol in the
   result (e.g. `NIFTY26D2225600PE`) to match the journal.
3. Run:

```bash
python3 nse-trader/nse.py monitor --ltp NIFTY26D2225600PE=118.5 --ltp RELIANCE=1233.2
```

4. Tell the user:
   - **STOP HIT**: "Stop hit on X at Y. Your stop-loss order in Groww should
     have filled; check the order book. If it did not, exit now."
   - **TARGET HIT**: "Target hit on X at Y. Exit now in Groww (or trail the
     stop to entry if you want to let it run; that is a new decision)."
   - **SQUARE OFF SOON / NOW**: "Time is up at your flat-by. Exit X now."
     Groww's own auto square-off comes later and charges extra.
   - **HOLD**: one line with LTP and open P&L. No commentary.

5. Cross-check with Groww `get_my_trading_positions_today` once in a while:
   the journal only knows what the user reported. Do not work out P&L from
   positions alone (Groww's note says not to).

## Repeat

Only on request: `/loop 1m /nse-monitor` while a trade is open. Stop the
loop when nothing is open.

## Record the exit

When the user says they are out (or the SL filled):

```bash
python3 nse-trader/nse.py ticket exit --price 117 --reason target   # or stop / time / manual
python3 nse-trader/nse.py day show
```

The P&L is gross. Charges come off it. If the day's loss reaches
`max_daily_loss_inr`, the risk gate blocks new entries for the rest of the
day: say so and stop looking for trades.
