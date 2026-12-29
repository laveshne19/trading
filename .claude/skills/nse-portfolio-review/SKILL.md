---
name: nse-portfolio-review
description: Researches every open F&O position in the user's Groww account and gives a HOLD, EXIT or BOOK PROFIT decision for each, with the exact stop, target and time stop, then scans Groww for fresh F&O setups. Uses price trend, momentum, greeks (theta burn, delta, IV), OI and PCR once the market is open, support and resistance from recent daily candles, and the user's risk rules. Use when the user says "check my F&O positions", "what should I do with my trades", "review my portfolio", "should I hold or exit", "my open options", "today's decisions", or at the start of every trading day before 09:15 and again during the day.
---

# NSE portfolio review (open F&O positions)

Treat the money as your own. Every call below must be backed by numbers you
fetched today, never by memory. Groww's connector cannot place or cancel
orders: the user does that in the Groww app. Never say an order was placed.

## 1. Facts first (run in parallel)

- `resolve_market_time_and_calendar`: trading day? market open? minutes to 09:15 / 15:30.
- `get_my_trading_positions_today` with net and carry-forward columns.
- `get_available_margin_details`: F&O balance, clear cash (warn if negative).
- The user's rules: `python3 nse-trader/nse.py config show`. If data/config.json
  is missing, rebuild it from the user's memory note on their trading rules.

## 2. For each open position

Fetch, in parallel across positions:
- spot: `get_ltp` (CASH) for the underlying
- 60 daily candles: `fetch_historical_candle_data` interval 1440
- daily `get_historical_technical_indicators`: ema, rsi, macd, supertrend, atr, adx
- `get_greeks_for_fno_contract`: delta, theta, IV, vega
- after 09:15 only: `get_open_interest_analysis` (PCR, biggest call/put OI = resistance/support)
  and 5-minute candles for today's opening range

Work out and show:
- days to expiry, theta x qty = rupees lost per day if price stands still
- break-even at expiry (strike + premium for calls, strike - premium for puts)
- nearest resistance / support from the last 20 daily highs and lows
- trend: supertrend side, ADX strength, +DI vs -DI, MACD histogram turning
- P&L vs the user's max loss per trade. A position already past it gets EXIT
  unless there is a clear, numbered reason to hold with a tight stop

Decision for each, one of:
- **HOLD**: with a stop on the underlying (and the matching premium), a target,
  and a time stop (date by which the move must happen)
- **EXIT**: say when (at open, or after the first 5 to 15 minutes once the spread settles)
  and the price to accept
- **BOOK PROFIT / TRAIL**: the trail level

Tell the user to put the stop into Groww as a stop-loss or GTT order straight
away, so it works even when Claude is not connected.

## 3. Portfolio view

- Net direction (how many bullish vs bearish bets), total theta per day,
  hedges in place, total rupees at risk if every stop hits.
- Compare with the daily loss limit.

## 4. Fresh trades

- `fetch_curated_fno` GAINERS, LOSERS, TOP_TRADED (ONE_DAY before open, 15 minutes after)
- `fetch_market_movers_and_trending_stocks_funds` STOCKS_IN_NEWS, VOLUME_SHOCKERS
- daily indicators on the 10 best names, plus Nifty and Bank Nifty
- Build a watchlist (long and short side). No entry before 09:30: hand the
  names to /nse-signal for the opening-range break, then /nse-order for strike,
  size and the risk gate. Skip names with RSI under 10 or over 85 (stretched).

## 5. Output

A table: position, P&L, decision, stop, target, time stop, reason in one line.
Then the watchlist. Plain words, no jargon without a one-line meaning.
