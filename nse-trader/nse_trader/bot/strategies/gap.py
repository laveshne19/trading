"""Opening gap: news overnight shows up as a gap at 09:15. Ride it when it holds.

At 09:20, once the first 5-minute bar has closed, an index that opened more
than gap_pct away from yesterday's close and is still trading beyond its open
(the gap is not being filled) gets an ATM option in the gap's direction: a PUT
on a gap down, a CALL on a gap up. A crisis overnight means a gap down that
keeps falling; this is the trade for that morning.

The overnight news mood (research.json, from headlines and US futures) can
only veto: a CALL is skipped on a risk-off morning, a PUT on a risk-on one.
There is no fixed target: the trailing stop lets a big day run.
"""

from datetime import datetime, timedelta

from ... import store
from ...clock import parse_hhmm
from ...plan import round_tick
from ..broker import BrokerError
from .base import Signal, Strategy

MOOD_MAX_AGE_H = 14


def evaluate(underlying, bars, prev_close, g_cfg, mood=None):
    """(setup or None, reason). Pure, so the backtest reuses it."""
    if not bars or not prev_close:
        return None, "%s: no opening bar or previous close yet" % underlying
    open_ = bars[0].open
    last = bars[-1].close
    gap = (open_ - prev_close) / prev_close * 100.0
    limit = float(g_cfg["gap_pct"])
    if gap <= -limit and last < open_ and last < prev_close:
        view, opt = "short", "PE"
    elif gap >= limit and last > open_ and last > prev_close:
        view, opt = "long", "CE"
    else:
        return None, "%s: gap %+.2f%%, no clean continuation" % (underlying, gap)
    if (mood == "risk_off" and view == "long") or (mood == "risk_on" and view == "short"):
        return None, "%s: gap %+.2f%% but the overnight mood is %s" % (underlying, gap, mood)
    why = "%s gapped %+.2f%% and is holding beyond its open (%.2f -> %.2f)%s" % (
        underlying, gap, open_, last, "; overnight mood %s" % mood if mood else "")
    return {"view": view, "option_type": opt, "spot": last, "gap_pct": round(gap, 2)}, why


def current_mood(now, research=None):
    """'risk_off', 'risk_on' or None from the research file, if it is recent."""
    data = research if research is not None else store.read_json("research.json", None)
    mood = (data or {}).get("mood") or {}
    try:
        at = datetime.strptime(mood.get("at", ""), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    if now.replace(tzinfo=None) - at > timedelta(hours=MOOD_MAX_AGE_H):
        return None
    return mood.get("label") if mood.get("label") in ("risk_off", "risk_on") else None


class OpeningGap(Strategy):
    name = "gap"

    def wants_scan(self, now):
        g = self.bot["gap"]
        return parse_hhmm(g["entry_from"]) <= now.time() <= parse_hhmm(g["entry_to"])

    def to_signal(self, underlying, setup, contract, why):
        g, tick = self.bot["gap"], self.cfg["tick_size"]
        premium = float(contract["ltp"])
        if not self.cfg["min_option_premium"] <= premium <= g["max_premium_inr"]:
            return None, "%s premium %.2f outside limits" % (contract["symbol"], premium)
        stop = round_tick(premium * (1 - g["premium_stop_pct"] / 100.0), tick, "down")
        target = round_tick(premium * (1 + g["target_pct"] / 100.0), tick, "up")
        return Signal(strategy=self.name, underlying=underlying, symbol=contract["symbol"], exchange="NSE",
                      segment="FNO", kind="OPT", side="BUY", entry=premium, stop=stop, target=target,
                      reason="Opening gap %s: %s" % (contract["option_type"], why),
                      lot_size=int(contract["lot_size"]), product="NRML", hold="intraday",
                      expiry=contract.get("expiry"), meta={"view": setup["view"], "spot": setup["spot"],
                                                           "gap_pct": setup["gap_pct"]}), ""

    def scan(self, ctx):
        out, self.notes, self.candidates = [], [], []
        mood = current_mood(ctx.now)
        for underlying in self.bot["gap"].get("watchlist", []):
            try:
                daily = ctx.daily(underlying)
                setup, why = evaluate(underlying, ctx.bars(underlying), daily[-1].close if daily else None,
                                      self.bot["gap"], mood)
                if not setup:
                    self.notes.append(why)
                    continue
                self.candidates.append(why)
                contract = ctx.option(underlying, setup["option_type"], setup["spot"])
                signal, reject = self.to_signal(underlying, setup, contract, why)
            except BrokerError as exc:
                signal, reject = None, "%s: data error %s" % (underlying, exc)
            if signal:
                out.append(signal)
            else:
                self.notes.append(reject)
        return out
