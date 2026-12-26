---
name: nse-scan
description: >-
  Morning scan for NSE intraday and F&O on Groww. Reads Nifty and Bank Nifty
  spot, PCR, ATM strike, lot size, the current weekly expiry and where the
  biggest call and put OI sit; then Groww's F&O gainers, losers and most
  traded, and the technical screener (near breakout, RSI, MACD) for liquid
  large caps. Ends with a watchlist of 1 to 5 names and the view for each
  (long, short or stand aside). Use when the user says "what should I trade
  today", "scan the market", "morning scan", "Nifty view", "option chain",
  "where is the OI", "PCR", "F&O movers", "build my watchlist", or at the
  start of the trading day before /nse-signal.
---

# nse-scan

A scan narrows the day to a few names worth watching. It is not a signal.
The entry comes later, from the opening range, in `nse-signal`.

## Index view (options)

For each of NIFTY and BANKNIFTY (and FINNIFTY or SENSEX if the user trades
them):

1. Groww `get_open_interest_analysis(symbol, view="oi_analysis")`. Note the
   spot, ATM strike, lot size, PCR, the expiry in the note (Nifty weeklies
   expire on Tuesday), the strike with the most call OI (resistance) and the
   most put OI (support).
2. Groww `get_historical_technical_indicators` on the index, daily candles
   (`interval_in_minutes=1440`, `start_offset="3M"`, `segment="INDEX"`,
   indicators `ema`, `rsi`, `supertrend`, `atr`). The daily ATR says how far
   the index usually moves in a day; a stop wider than half of it is a big ask.

Read it to the user in a few lines: spot, the OI walls, PCR, trend, and the
expiry date. On expiry day say clearly that option premiums decay fast and the
rules stop new option buys after 13:00.

## Stocks (intraday MIS, stock options)

1. Groww `fetch_curated_fno(["GAINERS","LOSERS","TOP_TRADED"], interval="ONE_DAY", size=10)`
   after the open, or the previous day's list before it.
2. Groww `fetch_technical_screener` limited to Nifty 100
   (`index` GIDXNIFTY100), sorted by volume: near breakout, MACD crossovers,
   RSI extremes.
3. Keep only liquid names: Nifty 100, F&O-listed, tight spreads
   (`get_quotes_and_depth` shows the bid/ask).

## The watchlist

Agree 1 to 5 names with the user. For each, write one line: the instrument
(index option, stock MIS, stock option), the view (long, short, or wait for
the opening range to decide), and any event today (results, ex-date, RBI
policy, budget). Skip any name with results due today unless the user wants it.

No ticket comes out of a scan. Next: `nse-signal` from 09:30.
