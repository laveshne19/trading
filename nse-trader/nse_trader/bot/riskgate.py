"""The bot's risk gate: every new entry passes here; exits are never blocked.

Uses the user's own limits from config.bot (defaults: Rs 3,000 a trade,
Rs 5,000 a day, 5 entries a day) and reuses the toolkit's journal summary, so
trades entered by hand in the same journal count against the same limits.

Rules:
  * rupee risk = |entry - stop| x quantity must be <= max_loss_per_trade_inr.
    Overnight option trades assume a gap through the stop: risk per unit is
    at least overnight_risk_pct of the premium.
  * once realised + open P&L for the day reaches -max_daily_loss_inr, no new
    entries for the rest of the day (persisted, survives a restart). A new
    trade is also sized down so it cannot take the day past the limit.
  * at most max_trades_per_day entries; entries only inside the windows.
  * the stop may only be tightened: see `tightens()`.
"""

import math
from dataclasses import dataclass, field
from datetime import timedelta

from ..clock import parse_hhmm, today_str
from .state import kill_status

KIND_ALLOW = {"EQ": "equity_intraday", "FUT": "futures"}


@dataclass
class Decision:
    ok: bool
    qty: int = 0
    reasons: list = field(default_factory=list)
    risk_inr: float = 0.0


def tightens(side, old_stop, new_stop):
    """True only when new_stop is strictly closer to the price than old_stop.
    side is the ENTRY side: a long (BUY) stop may only rise, a short one only fall."""
    if old_stop is None or new_stop is None:
        return False
    return new_stop > old_stop + 1e-9 if side == "BUY" else new_stop < old_stop - 1e-9


class RiskGate:
    def __init__(self, cfg):
        self.cfg = cfg
        self.bot = cfg["bot"]

    # -- sizing -------------------------------------------------------------
    def unit_risk(self, sig):
        risk = abs(sig.entry - sig.stop)
        if sig.hold == "overnight" and sig.kind == "OPT":
            risk = max(risk, sig.entry * self.bot["btst"]["overnight_risk_pct"] / 100.0)
        return risk

    def size(self, sig, room_inr, available_margin=None, open_value=0.0):
        """Whole lots inside every limit. Returns (qty, decided_by)."""
        lot = max(int(sig.lot_size or 1), 1)
        unit = self.unit_risk(sig)
        if unit <= 0:
            return 0, "zero risk distance"
        by = {"loss limit": math.floor(min(self.bot["max_loss_per_trade_inr"], room_inr) / (unit * lot) + 1e-9)}
        cap = self.bot.get("max_open_value_inr")
        if cap:
            by["capital limit"] = math.floor(max(cap - open_value, 0) / (sig.entry * lot) + 1e-9)
        if sig.kind == "OPT" and sig.side == "BUY":
            budget = self.bot["capital_inr"] * self.cfg["max_capital_per_trade_pct"] / 100.0
            by["capital per trade"] = math.floor(budget / (sig.entry * lot) + 1e-9)
            if available_margin is not None:
                by["available margin"] = math.floor(available_margin / (sig.entry * lot) + 1e-9)
        else:
            by["max order value"] = math.floor(self.cfg["max_order_value_inr"] / (sig.entry * lot) + 1e-9)
        if sig.kind in ("OPT", "FUT"):
            by["max lots"] = int(self.cfg["max_lots_per_order"])
        decided = min(by, key=by.get)
        return max(by[decided], 0) * lot, decided

    # -- the gate -----------------------------------------------------------
    def _window_ok(self, sig, now):
        t = now.time()
        if sig.hold == "overnight":
            b = self.bot["btst"]
            return parse_hhmm(b["entry_from"]) <= t <= parse_hhmm(b["entry_to"]), \
                "BTST entries only %s-%s" % (b["entry_from"], b["entry_to"])
        start, end = parse_hhmm(self.bot["intraday_entry_from"]), parse_hhmm(self.bot["intraday_entry_to"])
        square = parse_hhmm(self.bot["square_off"])
        ok = start <= t <= end and (now + timedelta(minutes=15)).time() <= square
        return ok, "intraday entries only %s-%s" % (self.bot["intraday_entry_from"], self.bot["intraday_entry_to"])

    def _allowed(self, sig):
        allow = self.cfg["allow"]
        key = ("options_buy" if sig.side == "BUY" else "options_sell") if sig.kind == "OPT" else KIND_ALLOW[sig.kind]
        return bool(allow.get(key)), key

    def day_loss(self, state, day, open_pnl):
        summary = state.day_summary(day)
        return summary, summary["realised_pnl_inr"] + open_pnl

    def check(self, sig, now, state, open_pnl=0.0, open_risk=0.0, available_margin=None):
        day = today_str(now)
        blocks = []
        kill = kill_status()
        if kill:
            blocks.append("kill switch is on (%s)" % kill)
        if day in state.halted:
            blocks.append("trading halted today: %s" % state.halted[day])
        ok, why = self._window_ok(sig, now)
        if not ok:
            blocks.append("outside the entry window: %s" % why)
        ok, key = self._allowed(sig)
        if not ok:
            blocks.append("%s is switched off (allow.%s)" % (sig.kind, key))
        if sig.side == "BUY" and sig.stop >= sig.entry or sig.side == "SELL" and sig.stop <= sig.entry:
            blocks.append("stop %.2f is on the wrong side of entry %.2f" % (sig.stop, sig.entry))
        risk = abs(sig.entry - sig.stop)
        rr = abs(sig.target - sig.entry) / risk if risk else 0
        if rr + 1e-9 < self.bot["min_reward_risk"]:
            blocks.append("reward:risk %.2f is under %.2f" % (rr, self.bot["min_reward_risk"]))

        summary, day_pnl = self.day_loss(state, day, open_pnl)
        open_today = [p for p in state.open_positions() if str(p.get("opened_at", "")).startswith(day)]
        taken = max(summary["entries"], len(open_today))
        if taken >= self.bot["max_trades_per_day"]:
            blocks.append("already %d entries today, limit %d" % (taken, self.bot["max_trades_per_day"]))
        if day_pnl <= -self.bot["max_daily_loss_inr"]:
            state.halt(day, "day P&L Rs %.0f reached the Rs %s daily loss limit" % (day_pnl, self.bot["max_daily_loss_inr"]))
            blocks.append("daily loss limit reached (Rs %.0f)" % day_pnl)
        lost = -min(summary["realised_pnl_inr"], 0)
        room = self.bot["max_daily_loss_inr"] - lost - open_risk
        if room <= 0:
            blocks.append("no loss room left today (lost Rs %.0f, open risk Rs %.0f)" % (lost, open_risk))
        for p in state.open_positions():
            if p["underlying"] == sig.underlying or p["symbol"] == sig.symbol:
                blocks.append("already in a %s trade" % sig.underlying)
                break

        open_value = sum(float(p.get("entry_price") or p.get("entry") or 0) * int(p.get("qty") or 0)
                         for p in state.open_positions())
        qty, decided = self.size(sig, max(room, 0), available_margin, open_value) if not blocks else (0, "")
        if not blocks and qty <= 0:
            blocks.append("no size fits (%s): one lot risks Rs %.0f, limit Rs %.0f"
                          % (decided, self.unit_risk(sig) * (sig.lot_size or 1),
                             min(self.bot["max_loss_per_trade_inr"], room)))
        risk_inr = round(self.unit_risk(sig) * qty, 2)
        if not blocks and risk_inr > self.bot["max_loss_per_trade_inr"] + 0.01:
            blocks.append("risk Rs %.0f over the per-trade limit" % risk_inr)  # defence in depth
        return Decision(ok=not blocks, qty=qty if not blocks else 0, reasons=blocks, risk_inr=risk_inr)
