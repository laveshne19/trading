"""Trend filter: trade only with the market and with the stock's own daily trend.

The 23 Dec paper day showed the gap: the bot bought Axis, BPCL, Sun Pharma and
Dr Reddy's on opening-range breaks while Nifty was falling, and three of them
stopped out. The trades that worked that day (Maruti, IndiGo puts) were shorts
in stocks already below their 20-day average, on a down day for the index.

Rules, both must pass:
- stock: a long needs the price above its daily EMA, a short needs it below
- market: a long is blocked when Nifty is down more than threshold_pct on the
  day, a short when Nifty is up more than threshold_pct

Missing data never blocks a trade by itself; the note says which half ran.
"""

from ..indicators import ema


def stock_view(daily_closes, price, ema_days):
    """'long' if price is above the daily EMA, 'short' if below, None without data."""
    level = ema(list(daily_closes), int(ema_days))
    if level is None or price is None:
        return None, None
    return ("long" if price > level else "short"), level


def market_change_pct(prev_close, price):
    if not prev_close or price is None:
        return None
    return (price - prev_close) / prev_close * 100.0


def allows(view, daily_closes, price, market_pct, cfg):
    """(ok, note) for a signal with this view ('long' or 'short')."""
    if not cfg.get("enabled", True) or view not in ("long", "short"):
        return True, ""
    notes = []
    trend, level = stock_view(daily_closes, price, cfg.get("ema_days", 20))
    if trend is not None:
        if trend != view:
            return False, "%s view fights the daily trend (price %.2f %s %d-day EMA %.2f)" % (
                view, price, "below" if trend == "short" else "above", cfg.get("ema_days", 20), level)
        notes.append("with the daily trend")
    limit = float(cfg.get("market_threshold_pct", 0.25))
    if market_pct is not None:
        if view == "long" and market_pct <= -limit:
            return False, "Nifty %+.2f%% today: no longs on a falling market" % market_pct
        if view == "short" and market_pct >= limit:
            return False, "Nifty %+.2f%% today: no shorts on a rising market" % market_pct
        notes.append("Nifty %+.2f%%" % market_pct)
    return True, ", ".join(notes)
