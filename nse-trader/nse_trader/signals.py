"""Entry signals on closed bars: opening-range breakout and level break.

A wick through the level is not a signal. A bar that CLOSES beyond it is,
and the signal time is that bar's close (the 10:05 bar closes at 10:10).
Long and short both work: a short signal on an index is taken by buying a
put, on a stock by an intraday (MIS) short sale.
"""

from dataclasses import asdict, dataclass
from datetime import timedelta
from typing import Optional

from .candles import closed_bars, interval_minutes, opening_range, session_bars, vwap
from .clock import parse_hhmm

LONG = "long"
SHORT = "short"


@dataclass
class Signal:
    symbol: str
    setup: str
    status: str  # triggered | waiting | expired | forming | no_data
    direction: Optional[str] = None
    time: Optional[str] = None
    price: Optional[float] = None
    level_high: Optional[float] = None
    level_low: Optional[float] = None
    or_mid: Optional[float] = None
    last_close: Optional[float] = None
    vwap: Optional[float] = None
    note: str = ""

    def to_dict(self):
        return asdict(self)


def _fmt(dt):
    return dt.strftime("%Y-%m-%d %H:%M")


def _vwap_ok(direction, bar, session):
    """VWAP as it stood when this bar closed, not the whole day's."""
    level = vwap([b for b in session if b.start <= bar.start])
    if level is None:
        return True, None
    return (bar.close > level if direction == LONG else bar.close < level), level


def _first_break(bars, step, high, low, directions, window_from, window_to, vwap_session=None):
    """First closed bar beyond a level inside the entry window. With
    vwap_session, a break on the wrong side of VWAP is skipped and the scan goes on."""
    rejected = None
    for bar in bars:
        closes_at = bar.start + timedelta(minutes=step)
        if closes_at.time() < window_from:
            continue
        if closes_at.time() > window_to:
            return None, "expired", rejected
        for direction, broke in ((LONG, high is not None and bar.close > high),
                                 (SHORT, low is not None and bar.close < low)):
            if direction not in directions or not broke:
                continue
            if vwap_session is not None:
                ok, level = _vwap_ok(direction, bar, vwap_session)
                if not ok:
                    rejected = "a break at %s closed on the wrong side of VWAP %.2f" % (_fmt(closes_at), level)
                    continue
            return (direction, bar, closes_at), None, rejected
    return None, None, rejected


def check(bars, symbol, now, cfg, setup="orb", directions=(LONG, SHORT),
          level_high=None, level_low=None, or_minutes=15, require_vwap=False):
    day = now.date()
    todays = session_bars(bars, day)
    if not todays:
        return Signal(symbol, setup, "no_data", note="no bars for %s" % day)
    step = interval_minutes(todays)
    done = closed_bars(todays, now, step)
    if not done:
        return Signal(symbol, setup, "forming", note="no closed bar yet")

    sig = Signal(symbol, setup, "waiting", last_close=done[-1].close, vwap=vwap(done))
    if setup == "orb":
        try:
            rng = opening_range(done, or_minutes)
        except ValueError as exc:
            sig.status, sig.note = "forming", str(exc)
            return sig
        sig.level_high, sig.level_low, sig.or_mid = rng.high, rng.low, rng.mid
        after = [b for b in done if b.start >= rng.ends]
    elif setup == "level":
        if level_high is None and level_low is None:
            raise ValueError("level setup needs --level-high and/or --level-low")
        sig.level_high, sig.level_low = level_high, level_low
        after = done
        directions = tuple(d for d in directions
                           if (d == LONG and level_high is not None) or (d == SHORT and level_low is not None))
    else:
        raise ValueError("unknown setup %r (orb or level)" % setup)

    hit, reason, rejected = _first_break(after, step, sig.level_high, sig.level_low, directions,
                                         parse_hhmm(cfg["no_entries_before"]), parse_hhmm(cfg["no_entries_after"]),
                                         vwap_session=done if require_vwap else None)
    if hit:
        direction, bar, closes_at = hit
        sig.status, sig.direction, sig.time, sig.price = "triggered", direction, _fmt(closes_at), bar.close
        if rejected:
            sig.note = "earlier, " + rejected
        return sig
    if reason == "expired" or now.time() > parse_hhmm(cfg["no_entries_after"]):
        sig.status, sig.note = "expired", "no break before %s" % cfg["no_entries_after"]
        return sig
    if rejected:
        sig.note = "broke out, but " + rejected
        return sig
    parts = []
    if LONG in directions and sig.level_high is not None:
        parts.append("%.2f below the high %.2f" % (sig.level_high - sig.last_close, sig.level_high))
    if SHORT in directions and sig.level_low is not None:
        parts.append("%.2f above the low %.2f" % (sig.last_close - sig.level_low, sig.level_low))
    sig.note = "; ".join(parts)
    return sig
