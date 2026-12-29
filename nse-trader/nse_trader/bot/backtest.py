"""Backtests on historical candles, with the same strategy code and risk limits.

  orb   intraday stock trades, simulated bar by bar on the stock's own 5-minute
        candles: entry at the signal bar's close, stop/target checked on each
        later bar (if both are inside one bar the STOP is assumed first), exit
        at the square-off time. Fairly close to reality, before slippage.
  btst  APPROXIMATE. There is no historical option-premium data here, so the
        option is modelled from the underlying: premium = spot x
        atm_premium_pct, P&L = delta (0.5) x underlying move, minus an
        overnight time-decay of theta_pct of the premium. Real fills, IV
        changes and spreads can make live results much worse.

Charges (Rs 20 per order + taxes) and slippage are deducted from every trade.
The per-trade size, the daily trade cap and the daily loss halt are applied
in time order, as the live bot would.
"""

from collections import defaultdict
from datetime import timedelta
from pathlib import Path

from .. import store
from ..candles import session_bars
from ..clock import parse_hhmm
from . import charges
from .broker import BrokerError
from .groww_broker import rows_to_bars
from .riskgate import RiskGate
from .strategies.base import Signal
from .strategies.btst import evaluate as btst_evaluate
from .strategies.orb import OpeningRangeBreakout
from .strategies import trend
from .strategies.gap import evaluate as gap_evaluate

STEP = timedelta(minutes=5)
DISCLAIMER = ("Backtest results are not a forecast. BTST option results are modelled from underlying "
              "candles (delta 0.5, flat time decay) and are only a rough guide.")


class FileData:
    """Candles from files: <dir>/<SYMBOL>-5m.json and <SYMBOL>-1d.json (Groww output or row lists)."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.now = None

    def _load(self, symbol, suffix):
        path = self.folder / ("%s-%s.json" % (symbol, suffix))
        payload = store.read_json(path)
        if payload is None:
            raise BrokerError("no file %s" % path)
        return rows_to_bars(payload)

    def candles(self, exchange, segment, symbol, start, end, interval_min):
        bars = self._load(symbol, "1d" if interval_min >= 1440 else "5m")
        return [b for b in bars if start <= b.start <= end]

    def ltp(self, instruments):
        out = {}
        for _, _, sym in instruments:
            try:
                bars = self._load(sym, "5m")
            except BrokerError:
                continue
            done = [b for b in bars if self.now is None or b.start + STEP <= self.now]
            if done:
                out[sym] = done[-1].close
        return out

    def day_change_pct(self, exchange, segment, symbol):
        raise BrokerError("no live quotes offline")

    def option_contract(self, underlying, option_type, spot, now):
        raise BrokerError("no option chain offline")


def fetch_history(broker, symbol, days, now, exchange="NSE", segment="CASH", with_daily=True):
    """(5-minute bars, daily bars) for the last `days` calendar days, fetched a week at a time."""
    end = now
    start = end - timedelta(days=days)
    intraday, chunk = {}, start
    while chunk < end:
        stop = min(chunk + timedelta(days=7), end)
        for bar in broker.candles(exchange, segment, symbol, chunk, stop, 5):
            intraday[bar.start] = bar  # chunk edges overlap: keep one copy per bar
        chunk = stop
    daily = []
    if with_daily:
        try:
            daily = broker.candles(exchange, segment, symbol, start - timedelta(days=60), end, 1440)
        except BrokerError:
            daily = []  # the trend filter then runs on the market half only
    return [intraday[k] for k in sorted(intraday)], daily


# -- simulation helpers --------------------------------------------------------

def _trade(symbol, strategy, side, entry, exit_, qty, kind, day, why, slip_pct):
    sign = 1 if side == "BUY" else -1
    slip = (entry + exit_) * slip_pct / 100.0 * qty
    gross = round(sign * (exit_ - entry) * qty - slip, 2)
    cost = charges.round_trip(kind, side, entry, exit_, qty)
    return {"day": day, "symbol": symbol, "strategy": strategy, "side": side, "entry": round(entry, 2),
            "exit": round(exit_, 2), "qty": qty, "gross_inr": gross, "charges_inr": cost,
            "net_inr": round(gross - cost, 2), "exit_reason": why}


def _walk(bars, side, stop, target, last_time):
    """First exit on later bars: (price, reason). Stop wins when both are in one bar."""
    long_ = side == "BUY"
    for b in bars:
        if long_ and b.open <= stop or not long_ and b.open >= stop:
            return b.open, "gap through stop"
        if long_ and b.low <= stop or not long_ and b.high >= stop:
            return stop, "stop"
        if long_ and b.high >= target or not long_ and b.low <= target:
            return target, "target"
        if (b.start + STEP).time() >= last_time:
            return b.close, "time exit"
    return (bars[-1].close, "end of data") if bars else (None, "no bars")


def _walk_trailing(bars, side, entry, stop, last_time, breakeven_at_r=1.0, trail_by_r=1.0):
    """Exit with no fixed target: the stop moves to entry at +1R, then trails trail_by_r
    risk units behind the best price. Each bar checks the stop first (worst case), then
    lets the bar's extreme move the stop for the next bar."""
    long_ = side == "BUY"
    r = abs(entry - stop)
    best = entry
    for b in bars:
        if long_ and b.open <= stop or not long_ and b.open >= stop:
            return b.open, "gap through stop"
        if long_ and b.low <= stop or not long_ and b.high >= stop:
            return stop, "trailing stop" if (stop - entry) * (1 if long_ else -1) >= 0 else "stop"
        if (b.start + STEP).time() >= last_time:
            return b.close, "time exit"
        best = max(best, b.high) if long_ else min(best, b.low)
        move = (best - entry) if long_ else (entry - best)
        if r > 0 and move >= breakeven_at_r * r:
            trailed = best - trail_by_r * r if long_ else best + trail_by_r * r
            new = max(entry, trailed) if long_ else min(entry, trailed)
            stop = max(stop, new) if long_ else min(stop, new)
    return (bars[-1].close, "end of data") if bars else (None, "no bars")


def _apply_day_limits(trades, cfg):
    """Keep trades in time order within the trade cap and the daily loss halt."""
    bot, kept = cfg["bot"], []
    by_day = defaultdict(list)
    for t in trades:
        by_day[t["day"]].append(t)
    for day in sorted(by_day):
        pnl = 0.0
        for t in sorted(by_day[day], key=lambda x: x.get("at", "")):
            if len([k for k in kept if k["day"] == day]) >= bot["max_trades_per_day"]:
                break
            if pnl <= -bot["max_daily_loss_inr"]:
                break
            kept.append(t)
            pnl += t["net_inr"]
    return kept


def _market_pct_at(market, day, now):
    """Nifty % change vs the previous session's close, at `now` on `day`. None without data."""
    if not market:
        return None
    bars, daily = market
    prev = [d for d in daily if d.start.date() < day]
    upto = [b for b in session_bars(bars, day) if b.start + STEP <= now]
    if not prev or not upto:
        return None
    return trend.market_change_pct(prev[-1].close, upto[-1].close)


def backtest_orb(cfg, bars_by_symbol, daily_by_symbol=None, market=None):
    """daily_by_symbol and market (Nifty 5-minute bars, daily bars) switch on the trend filter."""
    strat, gate, bot = OpeningRangeBreakout(cfg), RiskGate(cfg), cfg["bot"]
    tcfg = bot.get("trend_filter") or {}
    slip, square = bot["paper"]["slippage_pct"], parse_hhmm(bot["square_off"])
    trades = []
    for symbol, bars in bars_by_symbol.items():
        for day in sorted({b.start.date() for b in bars}):
            todays = session_bars(bars, day)
            for i, bar in enumerate(todays):
                now = bar.start + STEP
                if not strat.wants_scan(now):
                    continue
                sig, _ = strat.evaluate(symbol, todays[:i + 1], now)
                if not sig:
                    continue
                if tcfg.get("enabled") and (daily_by_symbol or market):
                    closes = [d.close for d in (daily_by_symbol or {}).get(symbol, []) if d.start.date() < day]
                    ok, _ = trend.allows(sig.meta.get("view"), closes, bar.close,
                                         _market_pct_at(market, day, now), tcfg)
                    if not ok:
                        continue
                qty, _ = gate.size(sig, bot["max_loss_per_trade_inr"])
                if qty <= 0:
                    break
                if bot.get("let_profits_run"):
                    exit_, why = _walk_trailing(todays[i + 1:], sig.side, sig.entry, sig.stop, square,
                                                bot["trail"]["breakeven_at_r"], bot["trail"]["trail_by_r"])
                else:
                    exit_, why = _walk(todays[i + 1:], sig.side, sig.stop, sig.target, square)
                if exit_ is not None:
                    t = _trade(symbol, "orb", sig.side, sig.entry, exit_, qty, "EQ", day.isoformat(), why, slip)
                    t["at"] = now.strftime("%H:%M")
                    trades.append(t)
                break
    return _apply_day_limits(trades, cfg)


def backtest_btst(cfg, data_by_symbol, atm_premium_pct=1.0, delta=0.5, theta_pct=5.0, lot_sizes=None):
    """data_by_symbol: {symbol: (5-minute bars, daily bars)}."""
    gate, bot = RiskGate(cfg), cfg["bot"]
    b = bot["btst"]
    entry_t, exit_by = parse_hhmm(b["entry_from"]), parse_hhmm(b["exit_by"])
    slip, trades = bot["paper"]["slippage_pct"], []
    for symbol, (bars, daily) in data_by_symbol.items():
        days = sorted({x.start.date() for x in bars})
        for day, nxt in zip(days, days[1:]):
            upto = [x for x in session_bars(bars, day) if (x.start + STEP).time() <= entry_t]
            setup, _ = btst_evaluate(symbol, upto, [d for d in daily if d.start.date() < day], b)
            if not setup:
                continue
            spot = setup["spot"]
            premium = round(spot * atm_premium_pct / 100.0, 2)
            sign = 1 if setup["view"] == "long" else -1
            stop_p = premium * (1 - b["premium_stop_pct"] / 100.0)
            target_p = premium * (1 + b["target_pct"] / 100.0)
            sig = Signal("btst", symbol, symbol, "NSE", "FNO", "OPT", "BUY", premium, stop_p, target_p, "",
                         lot_size=(lot_sizes or {}).get(symbol, 1), hold="overnight")
            qty, _ = gate.size(sig, bot["max_loss_per_trade_inr"])
            if qty <= 0:
                continue
            decay = premium * theta_pct / 100.0
            # translate premium levels into underlying levels for the next morning's bars
            u_stop = spot + sign * (stop_p - premium + decay) / delta
            u_target = spot + sign * (target_p - premium + decay) / delta
            morning = [x for x in session_bars(bars, nxt) if x.start.time() < exit_by]
            side_u = "BUY" if sign > 0 else "SELL"
            u_exit, why = _walk(morning, side_u, u_stop, u_target, exit_by)
            if u_exit is None:
                continue
            exit_p = max(premium + sign * delta * (u_exit - spot) - decay, 0.05)
            t = _trade(symbol, "btst", "BUY", premium, exit_p, qty, "OPT", day.isoformat(), why, slip)
            t["at"] = "15:15"
            t["option"] = "CE" if sign > 0 else "PE"
            trades.append(t)
    return _apply_day_limits(trades, cfg)


def backtest_gap(cfg, data_by_symbol, atm_premium_pct=0.5, delta=0.5, decay_pct=3.0, lot_sizes=None):
    """Opening-gap trades on the indices. The option premium is modelled from the index
    move (no old option prices on Groww), so read this as a guide, not a fill record."""
    gate, bot = RiskGate(cfg), cfg["bot"]
    g = bot["gap"]
    entry_from, entry_to = parse_hhmm(g["entry_from"]), parse_hhmm(g["entry_to"])
    square, slip, trades = parse_hhmm(bot["square_off"]), bot["paper"]["slippage_pct"], []
    for symbol, (bars, daily) in data_by_symbol.items():
        for day in sorted({x.start.date() for x in bars}):
            prev = [d for d in daily if d.start.date() < day]
            todays = session_bars(bars, day)
            if not prev or not todays:
                continue
            for i, bar in enumerate(todays):
                now = bar.start + STEP
                if now.time() < entry_from:
                    continue
                if now.time() > entry_to:
                    break
                setup, _ = gap_evaluate(symbol, todays[:i + 1], prev[-1].close, g)
                if not setup:
                    continue
                spot, sign = setup["spot"], (1 if setup["view"] == "long" else -1)
                premium = round(spot * atm_premium_pct / 100.0, 2)
                stop_p = premium * (1 - g["premium_stop_pct"] / 100.0)
                sig = Signal("gap", symbol, symbol, "NSE", "FNO", "OPT", "BUY", premium, stop_p,
                             premium * (1 + g["target_pct"] / 100.0), "", lot_size=(lot_sizes or {}).get(symbol, 1))
                qty, _ = gate.size(sig, bot["max_loss_per_trade_inr"])
                if qty <= 0:
                    break
                u_stop = spot + sign * (stop_p - premium) / delta
                side_u = "BUY" if sign > 0 else "SELL"
                u_exit, why = _walk_trailing(todays[i + 1:], side_u, spot, u_stop, square,
                                             bot["trail"]["breakeven_at_r"], bot["trail"]["trail_by_r"])
                if u_exit is not None:
                    exit_p = max(premium + sign * (u_exit - spot) * delta - premium * decay_pct / 100.0, 0.05)
                    t = _trade(symbol, "gap", "BUY", premium, round(exit_p, 2), qty, "OPT", day.isoformat(),
                               "%s (gap %+.2f%%)" % (why, setup["gap_pct"]), slip)
                    t["at"] = now.strftime("%H:%M")
                    trades.append(t)
                break
    return _apply_day_limits(trades, cfg)


def report(trades):
    wins = [t["net_inr"] for t in trades if t["net_inr"] > 0]
    losses = [t["net_inr"] for t in trades if t["net_inr"] <= 0]
    equity = peak = max_dd = 0.0
    for t in sorted(trades, key=lambda x: (x["day"], x.get("at", ""))):
        equity += t["net_inr"]
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    n = len(trades)
    return {
        "trades": n,
        "win_rate_pct": round(100.0 * len(wins) / n, 1) if n else 0.0,
        "avg_win_inr": round(sum(wins) / len(wins), 2) if wins else 0.0,
        "avg_loss_inr": round(sum(losses) / len(losses), 2) if losses else 0.0,
        "gross_pnl_inr": round(sum(t["gross_inr"] for t in trades), 2),
        "charges_inr": round(sum(t["charges_inr"] for t in trades), 2),
        "net_pnl_inr": round(sum(t["net_inr"] for t in trades), 2),
        "max_drawdown_inr": round(max_dd, 2),
        "note": DISCLAIMER,
    }

