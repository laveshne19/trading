---
name: nse-signal
description: >-
  Entry timer for NSE intraday on Groww. Pulls today's 5-minute candles from
  Groww, builds the 15-minute opening range (09:15 to 09:30) and calls the
  entry on the first CLOSED 5-minute bar beyond it: above the high is a long
  view (buy a call / buy the stock), below the low is a short view (buy a put
  / short the stock intraday). Also a level break at a price the user names,
  and an optional VWAP filter for stocks. Says forming, waiting (and how
  far), triggered with time and price, or expired. Use when the user says
  "has Nifty broken out", "check the opening range", "is it time to enter",
  "watch Bank Nifty", "entry signal", "check my watchlist", or after
  /nse-scan, before /nse-order.
argument-hint: "[SYMBOL] [--direction long|short|both]"
---

# nse-signal

A price poking through the range mid-bar is not an entry. A bar that CLOSES
through it is. The signal time is that bar's close: the 10:05 bar closes at
10:10.

## Steps

1. Fetch today's 5-minute candles from Groww:
   - Index: `fetch_historical_candle_data(company_name="Nifty 50", segment="INDEX", interval_in_minutes=5, last_n_days=1)`
   - Stock: `fetch_historical_candle_data(company_name="<name>", segment="CASH", interval_in_minutes=5, last_n_days=1)`

   `last_n_days=1` returns today once the market is open. Check the candles'
   dates are today before going on.

2. Save the tool's JSON output as it came to
   `nse-trader/data/candles/<SYMBOL>.json` (the whole output, or just the
   `candles` list: both are read).

3. Run the check:

```bash
python3 nse-trader/nse.py signal --candles nse-trader/data/candles/NIFTY.json --symbol NIFTY --write
python3 nse-trader/nse.py signal --candles nse-trader/data/candles/RELIANCE.json --symbol RELIANCE --require-vwap --write
python3 nse-trader/nse.py signal --candles ... --symbol NIFTY --setup level --level-high 25800 --direction long --write
```

   `--direction long|short|both` (default both). `--or-minutes 30` for a
   30-minute range. `--now "YYYY-MM-DD HH:MM"` to replay a past day.

4. Tell the user in one line:
   - **forming**: the range is not complete (before 09:30).
   - **waiting**: how far price is from each side.
   - **triggered**: direction, the bar's close time and price, the range.
   - **expired**: no break before `no_entries_after`; no trade today on this name.

5. Waiting: check again after the next 5-minute bar closes. Only set up a
   repeating check (`/loop 5m /nse-signal NIFTY`) if the user asks for one.

6. Triggered: hand off to `nse-order` straight away. Prices move; the plan
   should be made on fresh numbers.

## Notes

- Index candles have no volume, so VWAP is only for stocks.
- Bars from 15:30 onward (the closing session) are ignored.
- A wide opening range means a wide stop. `nse-order` will refuse a trade
  whose stop costs more than the per-trade max loss even at 1 lot. That
  refusal is the rule doing its job.
