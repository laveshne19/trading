"""Opening-range breakout on 5-minute candles, traded as an intraday (MIS) stock.

Reuses nse_trader.signals (first 5-min close beyond the 09:15-09:30 range,
on the right side of VWAP) and nse_trader.plan (stop at the range middle,
target at min_reward_risk x the risk). Long on an upside break, MIS short
on a downside break. Only a break from the last few minutes is traded.
"""

from datetime import datetime

from ...plan import make_plan
from ...signals import check as signal_check
from ...clock import parse_hhmm
from ...options import INDEX_STEPS
from ..broker import BrokerError
from .base import Signal, Strategy


class OpeningRangeBreakout(Strategy):
    name = "orb"

    def _signal_cfg(self):
        cfg = dict(self.cfg)
        cfg["no_entries_before"] = self.bot["intraday_entry_from"]
        cfg["no_entries_after"] = self.bot["intraday_entry_to"]
        return cfg

    def wants_scan(self, now):
        return parse_hhmm(self.bot["intraday_entry_from"]) <= now.time() <= parse_hhmm(self.bot["intraday_entry_to"])

    def evaluate(self, symbol, bars, now, ltp=None):
        """A Signal for one stock from today's bars, or (None, why)."""
        sig = signal_check(bars, symbol, now, self._signal_cfg(), setup="orb", require_vwap=True)
        if sig.status != "triggered":
            return None, "%s: %s %s" % (symbol, sig.status, sig.note)
        fired = datetime.strptime(sig.time, "%Y-%m-%d %H:%M")
        if (now - fired).total_seconds() / 60 > self.cfg["max_signal_age_min"]:
            return None, "%s: break at %s is stale" % (symbol, sig.time)
        try:
            plan = make_plan(sig.to_dict(), self.cfg, "EQ", self.bot["min_reward_risk"], "or-mid",
                             entry=ltp if ltp else sig.price, now=now)
        except ValueError as exc:
            return None, "%s: %s" % (symbol, exc)
        view = sig.direction
        return Signal(strategy=self.name, underlying=symbol, symbol=symbol, exchange="NSE", segment="CASH",
                      kind="EQ", side=plan["side"], entry=plan["entry"], stop=plan["stop"], target=plan["target"],
                      reason="ORB %s break at %s (range %.2f-%.2f, VWAP %s)" % (
                          view, sig.time, sig.level_low, sig.level_high, sig.vwap),
                      meta={"view": view, "or_mid": sig.or_mid}), ""

    def scan(self, ctx):
        out = []
        self.notes = []
        for symbol in self.bot.get("orb_watchlist", []):
            if symbol.upper() in INDEX_STEPS:
                self.notes.append("%s: an index cannot be bought as a stock; ORB trades stocks only" % symbol)
                continue
            try:
                bars = ctx.bars(symbol)
                signal, why = self.evaluate(symbol, bars, ctx.now)
                if signal:
                    ltp = ctx.ltp(symbol)
                    signal, why = self.evaluate(symbol, bars, ctx.now, ltp=ltp)
            except BrokerError as exc:
                signal, why = None, "%s: data error %s" % (symbol, exc)
            if signal:
                out.append(signal)
            elif why:
                self.notes.append(why)
        return out

