"""BTST options: buy near today's close, sell tomorrow between 09:15 and 09:45.

Candidates are scanned from 15:00; entries only 15:15-15:25. A CALL when the
underlying closes in the top range_pct of the day's range, above VWAP, above
its 20-day EMA with the daily supertrend not down; a PUT for the mirror
image. The option must be liquid (open interest and volume floors).

Exit next morning: the target from 09:15, else a time exit by 09:45. The
risk gate sizes on overnight_risk_pct of the premium (a gap can jump the
stop), capped at the per-trade loss limit. The intraday stop order is a DAY
order: it expires at the close and is placed again at 09:15 next morning.
"""

from ...candles import Bar, vwap
from ...clock import parse_hhmm
from ...plan import round_tick
from ..broker import BrokerError
from ..indicators import ema, range_position, supertrend_up
from .base import Signal, Strategy


def evaluate(underlying, bars, daily, b_cfg):
    """(setup dict or None, reason). Pure: no broker calls, so backtests reuse it."""
    if len(bars) < 12:
        return None, "%s: only %d bars today" % (underlying, len(bars))
    spot = bars[-1].close
    pos = range_position(bars)
    vw = vwap(bars)
    today = Bar(bars[0].start, bars[0].open, max(b.high for b in bars), min(b.low for b in bars), spot, 0.0)
    closes = [d.close for d in daily] + [spot]
    trend_ema = ema(closes, int(b_cfg["ema_days"]))
    st = supertrend_up(list(daily) + [today])
    if trend_ema is None:
        return None, "%s: need %s daily bars for the EMA" % (underlying, b_cfg["ema_days"])
    edge = float(b_cfg["range_pct"])
    vw_note = "VWAP %.2f" % vw if vw is not None else "no volume (index): VWAP not checked"
    if pos >= 100 - edge and (vw is None or spot > vw) and spot > trend_ema and st is not False:
        return {"view": "long", "option_type": "CE", "spot": spot}, \
            "%s closes at %.0f%% of range, above EMA%s %.2f, %s" % (underlying, pos, b_cfg["ema_days"], trend_ema, vw_note)
    if pos <= edge and (vw is None or spot < vw) and spot < trend_ema and st is not True:
        return {"view": "short", "option_type": "PE", "spot": spot}, \
            "%s closes at %.0f%% of range, below EMA%s %.2f, %s" % (underlying, pos, b_cfg["ema_days"], trend_ema, vw_note)
    return None, "%s: no BTST setup (range %.0f%%)" % (underlying, pos)


class BTSTOptions(Strategy):
    name = "btst"

    def wants_scan(self, now):
        b = self.bot["btst"]
        return parse_hhmm(b["scan_from"]) <= now.time() <= parse_hhmm(b["entry_to"])

    def in_entry_window(self, now):
        b = self.bot["btst"]
        return parse_hhmm(b["entry_from"]) <= now.time() <= parse_hhmm(b["entry_to"])

    def to_signal(self, underlying, setup, contract, why):
        b, tick = self.bot["btst"], self.cfg["tick_size"]
        premium = float(contract["ltp"])
        if contract["oi"] < b["min_oi"] or contract["volume"] < b["min_volume"]:
            return None, "%s %s illiquid (OI %.0f, volume %.0f)" % (underlying, contract["symbol"],
                                                                   contract["oi"], contract["volume"])
        if not self.cfg["min_option_premium"] <= premium <= b["max_premium_inr"]:
            return None, "%s premium %.2f outside %.2f-%s" % (contract["symbol"], premium,
                                                              self.cfg["min_option_premium"], b["max_premium_inr"])
        stop = round_tick(premium * (1 - b["premium_stop_pct"] / 100.0), tick, "down")
        target = round_tick(premium * (1 + b["target_pct"] / 100.0), tick, "up")
        return Signal(strategy=self.name, underlying=underlying, symbol=contract["symbol"], exchange="NSE",
                      segment="FNO", kind="OPT", side="BUY", entry=premium, stop=stop, target=target,
                      reason="BTST %s: %s" % (contract["option_type"], why), lot_size=int(contract["lot_size"]),
                      product="NRML", hold="overnight", expiry=contract.get("expiry"),
                      meta={"view": setup["view"], "spot": setup["spot"], "strike": contract.get("strike")}), ""

    def scan(self, ctx):
        out, self.notes, self.candidates = [], [], []
        for underlying in self.bot.get("btst_watchlist", []):
            try:
                setup, why = evaluate(underlying, ctx.bars(underlying), ctx.daily(underlying), self.bot["btst"])
                if not setup:
                    self.notes.append(why)
                    continue
                self.candidates.append(why)
                if not self.in_entry_window(ctx.now):
                    continue
                contract = ctx.option(underlying, setup["option_type"], setup["spot"])
                signal, reject = self.to_signal(underlying, setup, contract, why)
            except BrokerError as exc:
                signal, reject = None, "%s: data error %s" % (underlying, exc)
            if signal:
                out.append(signal)
            else:
                self.notes.append(reject)
        return out
