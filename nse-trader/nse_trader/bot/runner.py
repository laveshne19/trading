"""The bot loop: reconcile on start, then one tick every poll_seconds in market hours.

Each tick, in this order:
  1. kill switch: 'flatten' closes everything; 'stop' blocks new orders
  2. open positions: stop filled? stop still there? exits (target, 15:10
     square-off for intraday, 09:45 time exit for BTST), then trailing stops
  3. daily loss check (realised + open); a breach halts new entries for the day
  4. strategies scan; signals go through the crude filter and the risk gate;
     passing ones are entered with an immediate stop
"""

import time
from datetime import datetime

from .. import store
from ..clock import MARKET_CLOSE, MARKET_OPEN, now_ist, parse_hhmm, today_str
from . import manual
from . import strategies as strategy_registry
from .broker import BrokerError
from .context import MarketContext
from .creds import get_logger
from .orders import OrderManager
from .riskgate import RiskGate, tightens
from .state import BotState, kill_status, strategies_off
from .strategies.crude import allows as crude_allows
from .strategies import trend


class Bot:
    def __init__(self, broker, cfg, mode="paper", strategies=None, clock=None, sleep=time.sleep):
        self.broker, self.cfg, self.mode = broker, cfg, mode
        self.bot = cfg["bot"]
        self.state = BotState(mode)
        self.gate = RiskGate(cfg)
        self.om = OrderManager(broker, self.state, cfg, sleep=sleep)
        self.strategies = strategies if strategies is not None else strategy_registry.build(cfg)
        self.clock = clock or (lambda: now_ist())
        self.sleep = sleep
        self.log = get_logger()
        self._seen = set()
        self._cache = {}

    # -- calendar -----------------------------------------------------------
    def trading_day(self, now):
        day = today_str(now)
        if now.weekday() >= 5:
            return False, "weekend"
        if day in [str(h)[:10] for h in self.bot.get("holidays", [])]:
            return False, "holiday in bot.holidays"
        session = store.read_json("session.json", {}) or {}
        if session.get("date") == day and session.get("trading_day") is False:
            return False, "session.json says not a trading day"
        return True, ""

    def _note(self, now, event, key, **fields):
        """Journal a decision once per day per key, so a 20-second loop does not flood the file."""
        k = (today_str(now), event, key)
        if k in self._seen:
            return
        self._seen.add(k)
        self.state.log(now.strftime("%Y-%m-%d %H:%M:%S"), event, **fields)
        self.log.info("%s %s %s", event, key, fields.get("why", ""))

    # -- startup ------------------------------------------------------------
    def reconcile(self, now):
        """Match saved positions with the broker; re-place missing stops; report strays."""
        report = {"closed_outside": [], "protected": [], "unmanaged": []}
        try:
            held = {p["symbol"]: p for p in self.broker.positions()}
        except BrokerError as exc:
            self.state.log(now.strftime("%Y-%m-%d %H:%M:%S"), "reconcile_error", error=str(exc))
            return report
        for pos in self.state.open_positions():
            net = held.get(pos["symbol"], {}).get("net_qty", 0)
            if net == 0:
                sid = pos.get("stop_order_id")
                try:
                    st = self.broker.order_status(sid, segment=pos["segment"]) if sid else {"status": None}
                except BrokerError:
                    st = {"status": None}
                price = st.get("avg_price") or self._ltp(pos) or pos["stop"]
                reason = "stop hit" if st["status"] == "COMPLETE" else "flat at broker (closed outside the bot)"
                self.om._close(pos, float(price), reason, now)
                report["closed_outside"].append(pos["symbol"])
            else:
                self.om.sync(pos, self._ltp(pos), now)
                report["protected"].append(pos["symbol"])
        mine = {p["symbol"] for p in self.state.positions.values()}
        for sym, p in held.items():
            if sym not in mine:
                report["unmanaged"].append(sym)
                self._note(now, "unmanaged_position", sym, symbol=sym, net_qty=p["net_qty"],
                           why="not opened by the bot: left alone")
        return report

    def _ltp(self, pos):
        try:
            return self.broker.ltp([(pos["exchange"], pos["segment"], pos["symbol"])]).get(pos["symbol"])
        except BrokerError:
            return None

    # -- one tick -----------------------------------------------------------
    def tick(self, now=None):
        now = now or self.clock()
        out = {"at": now.strftime("%Y-%m-%d %H:%M"), "entered": [], "exited": [], "skipped": []}
        ok, why = self.trading_day(now)
        if not ok:
            return dict(out, idle=why)
        if not MARKET_OPEN <= now.time() < MARKET_CLOSE:
            return dict(out, idle="market closed")
        kill = kill_status()
        if kill == "flatten":
            out["exited"] = self.flatten(now, "kill switch (flatten)")
            return dict(out, idle="kill switch: flattened")

        open_pnl, open_risk = self.manage_positions(now, out)
        open_risk = self.process_manual(now, out, open_pnl, open_risk)
        day = today_str(now)
        _, day_pnl = self.gate.day_loss(self.state, day, open_pnl)
        if day_pnl <= -self.bot["max_daily_loss_inr"]:
            if day not in self.state.halted:
                self.log.warning("no new trades today: day P&L Rs %.0f reached the daily loss limit", day_pnl)
            self.state.halt(day, "day P&L Rs %.0f reached the daily loss limit" % day_pnl)
        if kill:
            return dict(out, idle="kill switch: no new orders")
        if day in self.state.halted:
            return dict(out, idle="halted: %s" % self.state.halted[day])
        self.scan_and_enter(now, out, open_pnl, open_risk)
        return out

    def manage_positions(self, now, out):
        positions = self.state.open_positions()
        prices = {}
        if positions:
            try:
                prices = self.broker.ltp([(p["exchange"], p["segment"], p["symbol"]) for p in positions])
            except BrokerError as exc:
                self._note(now, "ltp_error", str(exc)[:60], error=str(exc))
        open_pnl = open_risk = 0.0
        for pos in positions:
            ltp = prices.get(pos["symbol"])
            pos = self.om.sync(pos, ltp, now)
            if pos["status"] == "open":
                reason = self.exit_reason(pos, ltp, now)
                if reason:
                    pos = self.om.exit(pos, reason, now)
                elif ltp is not None:
                    self.om.trail(pos, ltp, now)
            if pos["status"] == "closed":
                out["exited"].append({"symbol": pos["symbol"], "reason": pos["exit_reason"], "pnl_inr": pos["pnl_inr"]})
                continue
            sign = 1 if pos["side"] == "BUY" else -1
            if ltp is not None:
                open_pnl += sign * (ltp - pos["entry_price"]) * pos["qty"]
            open_risk += max(sign * (pos["entry_price"] - pos["stop"]), 0) * pos["qty"]
        return open_pnl, open_risk

    def exit_reason(self, pos, ltp, now):
        long_ = pos["side"] == "BUY"
        target_hit = ltp is not None and ((long_ and ltp >= pos["target"]) or (not long_ and ltp <= pos["target"]))
        if self.bot.get("let_profits_run"):
            target_hit = False  # the trailing stop takes profits, so a winner is never capped
        t = now.time()
        if pos["hold"] == "overnight":
            opened = datetime.strptime(pos["opened_at"][:10], "%Y-%m-%d").date()
            if opened >= now.date():
                return None  # entry day: only the stop can close it
            b = self.bot["btst"]
            if t >= parse_hhmm(b["exit_by"]):
                return "BTST time exit %s" % b["exit_by"]
            if t >= parse_hhmm(b["exit_from"]) and target_hit:
                return "target %.2f hit" % pos["target"]
            return None
        opened_day = (pos.get("opened_at") or "")[:10]
        if opened_day and opened_day < now.strftime("%Y-%m-%d"):
            return "intraday trade left open from %s: closing now" % opened_day
        if t >= parse_hhmm(self.bot["square_off"]):
            return "intraday square-off %s" % self.bot["square_off"]
        if target_hit:
            return "target %.2f hit" % pos["target"]
        return None

    def scan_and_enter(self, now, out, open_pnl, open_risk):
        if len(self._cache) > 2000:
            self._cache.clear()
        ctx = MarketContext(self.broker, self.cfg, now, self._cache)
        crude = ctx.crude_change()
        margin = None
        switched_off = strategies_off()
        for strat in self.strategies:
            if strat.name in switched_off or not strat.wants_scan(now):
                continue
            try:
                signals = strat.scan(ctx)
            except (BrokerError, ValueError) as exc:
                self._note(now, "scan_error", strat.name, strategy=strat.name, error=str(exc))
                continue
            for note in getattr(strat, "candidates", []):
                self._note(now, "candidate", note, strategy=strat.name, why=note)
            for sig in signals:
                key = "%s:%s" % (sig.strategy, sig.symbol)
                ok, note = crude_allows(sig, crude, self.bot["crude"])
                if not ok:
                    self._note(now, "rejected", key, signal=sig.to_dict(), why=note)
                    out["skipped"].append({"symbol": sig.symbol, "why": note})
                    continue
                if note:
                    sig.reason += "; " + note
                ok, note = self.trend_check(ctx, sig)
                if not ok:
                    self._note(now, "rejected", key, signal=sig.to_dict(), why=note)
                    out["skipped"].append({"symbol": sig.symbol, "why": note})
                    continue
                if note:
                    sig.reason += "; " + note
                if margin is None:
                    try:
                        margin = self.broker.available_margin()
                    except BrokerError:
                        margin = None
                decision = self.gate.check(sig, now, self.state, open_pnl, open_risk, margin)
                if not decision.ok:
                    why = "; ".join(decision.reasons)
                    self._note(now, "rejected", key, signal=sig.to_dict(), why=why)
                    out["skipped"].append({"symbol": sig.symbol, "why": why})
                    continue
                pos = self.om.enter(sig, decision.qty, now)
                if pos and pos["status"] in ("open", "closed"):
                    out["entered"].append({"symbol": sig.symbol, "qty": pos["qty"], "entry": pos.get("entry_price"),
                                           "stop": pos["stop"], "target": pos["target"], "reason": sig.reason})
                    if pos["status"] == "open":
                        open_risk += decision.risk_inr

    def trend_check(self, ctx, sig):
        """Trend filter on the signal's underlying and on Nifty. Data errors fail open."""
        cfg = self.bot.get("trend_filter") or {}
        if not cfg.get("enabled"):
            return True, ""
        try:
            closes = [b.close for b in ctx.daily(sig.underlying)]
            price = ctx.ltp(sig.underlying)
        except (BrokerError, ValueError):
            closes, price = [], None
        market = cfg.get("market_symbol", "NIFTY")
        try:
            prev = ctx.daily(market)
            market_pct = trend.market_change_pct(prev[-1].close if prev else None, ctx.ltp(market))
        except (BrokerError, ValueError, IndexError):
            market_pct = None
        return trend.allows(sig.meta.get("view"), closes, price, market_pct, cfg)

    # -- dashboard requests -------------------------------------------------
    def process_manual(self, now, out, open_pnl, open_risk):
        """Carry out queued dashboard requests. Exits always run; buys pass the risk gate."""
        stamp = now.strftime("%Y-%m-%d %H:%M:%S")
        for req in manual.take_pending(self.mode, now.timestamp()):
            action, rid = req.get("action"), req.get("id")
            if req.get("stale"):
                self.state.log(stamp, "manual_dropped", request=rid, action=action, why="older than 2 minutes")
                continue
            try:
                req = dict(manual.validate(req), id=rid)
            except ValueError as exc:
                self.state.log(stamp, "manual_rejected", request=rid, action=action, why=str(exc))
                continue
            if action == "buy":
                open_risk = self._manual_buy(req, now, out, open_pnl, open_risk)
                continue
            pos = self.state.positions.get(req["tag"])
            if not pos or pos.get("status") != "open":
                self.state.log(stamp, "manual_rejected", request=rid, action=action, why="no open bot position with that id")
                continue
            if action == "exit":
                pos = self.om.exit(pos, "manual exit from the dashboard", now)
                if pos["status"] == "closed":
                    out["exited"].append({"symbol": pos["symbol"], "reason": pos["exit_reason"], "pnl_inr": pos["pnl_inr"]})
            elif action == "stop_to_cost":
                if not tightens(pos["side"], pos["stop"], pos["entry_price"]):
                    self.state.log(stamp, "manual_rejected", request=rid, action=action,
                                   why="stop is already at or past cost")
                elif self.om.set_stop(pos, round(pos["entry_price"], 2), now):
                    self.state.log(stamp, "manual_stop_to_cost", id=pos["tag"], stop=pos["stop"])
        return open_risk

    def _manual_buy(self, req, now, out, open_pnl, open_risk):
        stamp = now.strftime("%Y-%m-%d %H:%M:%S")
        probe = manual.to_signal(req, 0, 1)
        try:
            entry = self.broker.ltp([(probe.exchange, probe.segment, probe.symbol)]).get(probe.symbol)
        except BrokerError as exc:
            entry = None
            self.state.log(stamp, "manual_rejected", request=req["id"], symbol=req["symbol"], why="no price: %s" % exc)
        if not entry:
            return open_risk
        lot = manual.lot_size_for(self.broker, req["symbol"]) or req["qty"]
        if req["qty"] % lot:
            self.state.log(stamp, "manual_rejected", request=req["id"], symbol=req["symbol"],
                           why="qty %d is not a whole number of lots (lot %d)" % (req["qty"], lot))
            return open_risk
        sig = manual.to_signal(req, entry, lot)
        try:
            margin = self.broker.available_margin()
        except BrokerError:
            margin = None
        decision = self.gate.check(sig, now, self.state, open_pnl, open_risk, margin)
        qty = min(decision.qty, req["qty"])
        if not decision.ok or qty <= 0:
            why = "; ".join(decision.reasons) or "no size fits the limits"
            self.state.log(stamp, "manual_rejected", request=req["id"], symbol=req["symbol"], why=why)
            out["skipped"].append({"symbol": req["symbol"], "why": why})
            return open_risk
        pos = self.om.enter(sig, qty, now)
        if pos and pos["status"] in ("open", "closed"):
            out["entered"].append({"symbol": sig.symbol, "qty": pos["qty"], "entry": pos.get("entry_price"),
                                   "stop": pos["stop"], "target": pos["target"], "reason": sig.reason})
            if pos["status"] == "open":
                open_risk += self.gate.unit_risk(sig) * qty
        return open_risk

    # -- commands -----------------------------------------------------------
    def flatten(self, now=None, reason="flatten command"):
        now = now or self.clock()
        done = []
        for pos in self.state.open_positions():
            pos = self.om.exit(pos, reason, now)
            done.append({"symbol": pos["symbol"], "status": pos["status"], "pnl_inr": pos.get("pnl_inr")})
        return done

    def status(self, now=None):
        now = now or self.clock()
        day = today_str(now)
        summary = self.state.day_summary(day)
        return {
            "mode": self.mode, "broker": self.broker.name, "day": day,
            "kill_switch": kill_status(), "halted": self.state.halted.get(day),
            "entries_today": summary["entries"], "max_trades_per_day": self.bot["max_trades_per_day"],
            "realised_pnl_inr": summary["realised_pnl_inr"],
            "max_loss_per_trade_inr": self.bot["max_loss_per_trade_inr"],
            "max_daily_loss_inr": self.bot["max_daily_loss_inr"],
            "open_positions": [{k: p.get(k) for k in ("symbol", "side", "qty", "entry_price", "stop", "target",
                                                      "hold", "strategy", "stop_order_id")}
                               for p in self.state.open_positions()],
        }

    def run(self, until=None):
        """Loop through the trading day. Returns when the market closes (or `until`)."""
        now = self.clock()
        ok, why = self.trading_day(now)
        if not ok:
            self.log.warning("not trading today: %s", why)
            return "not a trading day: %s" % why
        self.reconcile(now)
        close = datetime.combine(now.date(), MARKET_CLOSE)
        while True:
            now = self.clock()
            if (until and now >= until) or now >= close:
                return "market closed"
            if now.time() < MARKET_OPEN:
                wait = (datetime.combine(now.date(), MARKET_OPEN) - now).total_seconds()
                self.sleep(min(max(wait, 1), 60))
                continue
            try:
                result = self.tick(now)
                for e in result["entered"] + result["exited"]:
                    self.log.warning("%s", e)
            except Exception as exc:  # keep running; the stops are at the exchange
                self.state.log(now.strftime("%Y-%m-%d %H:%M:%S"), "tick_error", error=str(exc))
                self.log.error("tick error: %s", exc)
            self.sleep(max(int(self.bot["poll_seconds"]), 5))

