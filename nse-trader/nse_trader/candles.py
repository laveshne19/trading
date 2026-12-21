"""Reading Groww candles and building the opening range.

Accepts what Groww's fetch_historical_candle_data returns, saved as-is:
the full tool output ({"result": {"candles": [...]}}), the inner result, or
a bare list. Timestamps are IST like "2026-12-21T09:15:00" and mark the
START of each bar. Bars from the 15:30 closing session onward are dropped:
they are the closing auction, not tradeable 5-minute bars.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from .clock import MARKET_CLOSE, MARKET_OPEN, parse_ist


@dataclass(frozen=True)
class Bar:
    start: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float  # 0.0 when Groww has none (indices)


def extract_candles(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        if "candles" in payload:
            return payload["candles"]
        if "result" in payload:
            return extract_candles(payload["result"])
    raise ValueError("no candles found: expected Groww fetch_historical_candle_data output")


def parse_bars(payload):
    bars = []
    for row in extract_candles(payload):
        try:
            bar = Bar(
                start=parse_ist(str(row["timestamp"])),
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=float(row.get("volume") or 0.0),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("bad candle row %r: %s" % (row, exc)) from exc
        if bar.high < bar.low:
            raise ValueError("candle at %s has high below low" % bar.start)
        bars.append(bar)
    bars.sort(key=lambda b: b.start)
    # Groww can repeat a candle across pages: keep the last copy of each start time
    unique = {}
    for bar in bars:
        unique[bar.start] = bar
    return list(unique.values())


def session_bars(bars, day):
    """Regular-session bars (09:15 to before 15:30) for one date."""
    return [b for b in bars if b.start.date() == day and MARKET_OPEN <= b.start.time() < MARKET_CLOSE]


def interval_minutes(bars):
    if len(bars) < 2:
        return 5
    gaps = [int((b.start - a.start).total_seconds() // 60) for a, b in zip(bars, bars[1:])]
    gaps = [g for g in gaps if g > 0]
    if not gaps:
        return 5
    # the most common gap, so one missing candle doesn't read as a 10-minute chart
    return max(set(gaps), key=lambda g: (gaps.count(g), -g))


def closed_bars(bars, now, minutes):
    """Only bars that have finished by `now`."""
    return [b for b in bars if b.start + timedelta(minutes=minutes) <= now]


@dataclass(frozen=True)
class OpeningRange:
    high: float
    low: float
    minutes: int
    ends: datetime

    @property
    def mid(self):
        return round((self.high + self.low) / 2, 2)


def opening_range(bars, or_minutes=15):
    """High and low of the first `or_minutes` of the session."""
    if not bars:
        raise ValueError("no session bars")
    first = bars[0].start
    if first.time() != MARKET_OPEN:
        raise ValueError("session data starts at %s, not 09:15" % first.time())
    ends = first + timedelta(minutes=or_minutes)
    inside = [b for b in bars if b.start < ends]
    step = interval_minutes(bars)
    if len(inside) * step < or_minutes:
        raise ValueError("opening range still forming: %d of %d minutes" % (len(inside) * step, or_minutes))
    return OpeningRange(
        high=max(b.high for b in inside),
        low=min(b.low for b in inside),
        minutes=or_minutes,
        ends=ends,
    )


def vwap(bars):
    """Session VWAP from typical price; None when there is no volume (indices)."""
    vol = sum(b.volume for b in bars)
    if vol <= 0:
        return None
    return round(sum((b.high + b.low + b.close) / 3 * b.volume for b in bars) / vol, 2)
