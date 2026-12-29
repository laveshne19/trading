"""Small indicator helpers on Bar lists (nse_trader.candles.Bar)."""


def ema(values, period):
    if len(values) < period:
        return None
    k = 2.0 / (period + 1)
    out = sum(values[:period]) / period
    for v in values[period:]:
        out = v * k + out * (1 - k)
    return out


def supertrend_up(bars, period=10, mult=3.0):
    """True if the last bar is in a supertrend uptrend, False if down, None if too few bars."""
    if len(bars) < period + 2:
        return None
    trs, up_trend = [], True
    final_upper = final_lower = None
    atr_v = None
    for i in range(1, len(bars)):
        a, b = bars[i - 1], bars[i]
        trs.append(max(b.high - b.low, abs(b.high - a.close), abs(b.low - a.close)))
        if len(trs) < period:
            continue
        atr_v = sum(trs[:period]) / period if atr_v is None else (atr_v * (period - 1) + trs[-1]) / period
        mid = (b.high + b.low) / 2
        upper, lower = mid + mult * atr_v, mid - mult * atr_v
        if final_upper is None:
            final_upper, final_lower = upper, lower
            up_trend = b.close >= mid
            continue
        final_upper = upper if upper < final_upper or a.close > final_upper else final_upper
        final_lower = lower if lower > final_lower or a.close < final_lower else final_lower
        if up_trend and b.close < final_lower:
            up_trend = False
        elif not up_trend and b.close > final_upper:
            up_trend = True
    return up_trend if final_upper is not None else None


def range_position(bars):
    """Where the last close sits in the day's high-low range, 0 (low) to 100 (high)."""
    if not bars:
        return None
    hi, lo = max(b.high for b in bars), min(b.low for b in bars)
    if hi <= lo:
        return 50.0
    return (bars[-1].close - lo) / (hi - lo) * 100.0
