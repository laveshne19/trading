"""Placing entries, their protective stops, trailing, and exits.

The hard rule behind this file: a position never sits without an
exchange-side stop. Right after an entry fills, a stop order goes in
(SL-M for stocks and futures; SL with a limit buffer for options, because
NSE does not accept SL-M on options). If that stop cannot be placed, the
position is closed at market at once. The stop is only ever moved closer to
the price (see riskgate.tightens); nothing here widens or removes it except
an exit, which cancels the stop and closes the position in the same step.
"""

import time
from datetime import datetime

from .. import journal
from ..clock import today_str
from ..plan import round_tick
from . import charges
from .broker import (CANCELLED, COMPLETE, DONE_STATUSES, LIMIT, MARKET, OPEN, REJECTED, SL, SL_M,
                     BrokerError)
from .riskgate import tightens
from .state import set_kill, tag_for


def _stamp(now):
    return now.strftime("%Y-%m-%d %H:%M:%S")


class OrderManager:
    def __init__(self, broker, state, cfg, sleep=time.sleep):
        self.broker, self.state, self.cfg = broker, state, cfg
        self.bot = cfg["bot"]
        self.sleep = sleep
        self.tick = cfg["tick_size"]

    # -- helpers ------------------------------------------------------------
    def _wait_fill(self, order_id, segment):
        """Poll until the order is done or the timeout passes. Returns the last status."""
        deadline = max(int(self.bot["fill_timeout_sec"]), 1)
        st = self.broker.order_status(order_id, segment=segment)
        for _ in range(deadline):
            if st["status"] in DONE_STATUSES:
                break
            self.sleep(1)
            st = self.broker.order_status(order_id, segment=segment)
        return st

    @staticmethod
    def exit_side(pos):
        return "SELL" if pos["side"] == "BUY" else "BUY"

    def _stop_order(self, pos, trigger):
        """(order_type, limit price) for a stop at `trigger`."""
        if pos["kind"] != "OPT":
            return SL_M, None
        buf = self.bot["option_stop_limit_buffer_pct"] / 100.0
        if self.exit_side(pos) == "SELL":
            return SL, max(round_tick(trigger * (1 - buf), self.tick, "down"), self.tick)
        return SL, round_tick(trigger * (1 + buf), self.tick, "up")

    def _send(self, pos, tag, side, qty, order_type, price=None, trigger=None):
        self.state.remember_tag(tag, "sending")
        r = self.broker.place_order(symbol=pos["symbol"], exchange=pos["exchange"], segment=pos["segment"],
                                    product=pos["product"], side=side, qty=qty, order_type=order_type,
                                    price=price, trigger=trigger, tag=tag)
        self.state.remember_tag(tag, r["order_id"])
        return r

    # -- entry --------------------------------------------------------------
    def enter(self, sig, qty, now):
        """Place the entry, wait for the fill, then protect it. Returns the position or None."""
        day = today_str(now)
        tag = tag_for(day, sig.strategy, sig.symbol, "E")
        if tag in self.state.positions:
            return None  # already traded this setup today
        pos = dict(sig.to_dict(), tag=tag, qty=int(qty), planned_entry=sig.entry, status="pending",
                   opened_at=_stamp(now), initial_risk=abs(sig.entry - sig.stop), stop_seq=0, exit_seq=0)
        order_type, price = self.entry_order(sig)
        self.state.log(_stamp(now), "approved", id=tag, reason=sig.reason, order={
            "symbol": sig.symbol, "underlying": sig.underlying, "kind": sig.kind, "side": sig.side,
            "qty": int(qty), "lot_size": sig.lot_size, "entry": sig.entry, "stop": sig.stop,
            "target": sig.target, "hold": sig.hold, "strategy": sig.strategy})
        try:
            # a restart after the send but before the save finds the order by its tag
            existing = self.broker.order_by_tag(tag, segment=sig.segment)
            if existing:
                r = {"order_id": existing["order_id"]}
            else:
                r = self._send(pos, tag, sig.side, qty, order_type, price=price)
            pos["entry_order_id"] = r["order_id"]
            st = self._wait_fill(r["order_id"], sig.segment)
            if st["status"] not in DONE_STATUSES:
                self.broker.cancel_order(r["order_id"], segment=sig.segment)
                st = self.broker.order_status(r["order_id"], segment=sig.segment)
        except BrokerError as exc:
            self.state.log(_stamp(now), "declined", id=tag, reply="entry failed: %s" % exc)
            pos.update(status="failed", note=str(exc))
            self.state.put(pos)
            return None
        filled = int(st.get("filled_qty") or 0)
        if filled <= 0:
            self.state.log(_stamp(now), "declined", id=tag, reply="entry not filled (%s)" % st["status"])
            pos.update(status="unfilled")
            self.state.put(pos)
            return None
        fill = float(st.get("avg_price") or sig.entry)
        pos.update(status="open", qty=filled, entry_price=fill)
        # measure risk and target from the real fill, not the planned price, so slippage
        # cannot leave a trade with a target nearer than its stop
        risk = abs(fill - pos["stop"])
        if risk > 0:
            sign = 1 if pos["side"] == "BUY" else -1
            pos["initial_risk"] = round(risk, 4)
            pos["target"] = round_tick(fill + sign * self.bot["min_reward_risk"] * risk, self.tick,
                                       "up" if sign > 0 else "down")
        self.state.put(pos)
        self.state.log(_stamp(now), "filled", id=tag, price=fill, qty=filled)
        self.protect(pos, now)
        return pos

    def entry_order(self, sig):
        """Always a limit, never a chase. Options bid a little under the live premium
        (the user's rule: a lower limit fills most of the time and buys cheaper); stocks
        bid at the signal price, so a fast move past it is skipped rather than chased."""
        buy = sig.side == "BUY"
        if sig.kind == "OPT":
            discount = float(self.bot.get("option_entry_discount_pct", 0.0))
            return LIMIT, round_tick(sig.entry * (1 - discount / 100.0), self.tick, "down" if buy else "up")
        if self.bot.get("stock_entry", "limit") == "market":
            return MARKET, None
        return LIMIT, round_tick(sig.entry, self.tick, "up" if buy else "down")

    def lock_stop(self, pos, ltp):
        """For option buys: once the premium is up profit_lock.at_pct, a stop that keeps
        profit_lock.keep_pct. None when the rule does not apply yet."""
        lock = self.bot.get("profit_lock") or {}
        if pos.get("kind") != "OPT" or pos["side"] != "BUY" or not lock:
            return None
        entry = pos["entry_price"]
        if entry <= 0 or (ltp - entry) / entry * 100.0 < float(lock.get("at_pct", 0)):
            return None
        return round_tick(entry * (1 + float(lock.get("keep_pct", 0)) / 100.0), self.tick, "down")

    # -- the protective stop --------------------------------------------------
    def protect(self, pos, now, ltp=None):
        """Place the stop. If that fails (or the price is already through it), exit at market."""
        trigger = pos["stop"]
        long_ = pos["side"] == "BUY"
        if ltp is not None and ((long_ and ltp <= trigger) or (not long_ and ltp >= trigger)):
            return self.exit(pos, "price already through the stop %.2f" % trigger, now)
        pos["stop_seq"] = pos.get("stop_seq", 0) + 1
        tag = tag_for(today_str(now), pos["strategy"], pos["symbol"], "S", pos["stop_seq"])
        order_type, price = self._stop_order(pos, trigger)
        try:
            r = self._send(pos, tag, self.exit_side(pos), pos["qty"], order_type, price=price, trigger=trigger)
            if r.get("status") == REJECTED:
                raise BrokerError("stop order rejected")
        except BrokerError as exc:
            self.state.log(_stamp(now), "stop_failed", id=pos["tag"], error=str(exc))
            pos["stop_order_id"] = None
            self.state.put(pos)
            return self.exit(pos, "stop order could not be placed: %s" % exc, now, cancel_stop=False)
        pos.update(stop_order_id=r["order_id"], stop_tag=tag, stop_type=order_type, stop_breach_since=None)
        self.state.put(pos)
        self.state.log(_stamp(now), "stop_placed", id=pos["tag"], trigger=trigger, order_type=order_type,
                       order_id=r["order_id"])
        return pos

    def trail(self, pos, ltp, now):
        """Move the stop toward the price once the trade is in profit. Never away from it."""
        r = pos.get("initial_risk") or 0
        if r <= 0 or not pos.get("stop_order_id"):
            return False
        t = self.bot["trail"]
        long_ = pos["side"] == "BUY"
        entry = pos["entry_price"]
        move = (ltp - entry) if long_ else (entry - ltp)
        locked = self.lock_stop(pos, ltp)
        if move < t["breakeven_at_r"] * r and locked is None:
            return False
        if move >= t["breakeven_at_r"] * r:
            trailed = ltp - t["trail_by_r"] * r if long_ else ltp + t["trail_by_r"] * r
            new = max(entry, trailed) if long_ else min(entry, trailed)
        else:
            new = locked
        if locked is not None:
            new = max(new, locked)
        new = round_tick(new, self.tick, "down" if long_ else "up")
        if not tightens(pos["side"], pos["stop"], new):
            return False
        order_type, price = self._stop_order(pos, new)
        try:
            self.broker.modify_order(pos["stop_order_id"], segment=pos["segment"], order_type=order_type,
                                     qty=pos["qty"], price=price, trigger=new)
        except BrokerError as exc:
            self.state.log(_stamp(now), "stop_modify_failed", id=pos["tag"], error=str(exc), kept=pos["stop"])
            return False
        self.state.log(_stamp(now), "stop_tightened", id=pos["tag"], old=pos["stop"], new=new, ltp=ltp)
        pos["stop"] = new
        self.state.put(pos)
        return True

    def set_stop(self, pos, new_stop, now):
        """Any manual or strategy stop change goes through here: widening is refused."""
        if not tightens(pos["side"], pos["stop"], new_stop):
            self.state.log(_stamp(now), "stop_widen_refused", id=pos["tag"], current=pos["stop"], asked=new_stop)
            return False
        order_type, price = self._stop_order(pos, new_stop)
        try:
            self.broker.modify_order(pos["stop_order_id"], segment=pos["segment"], order_type=order_type,
                                     qty=pos["qty"], price=price, trigger=new_stop)
        except BrokerError as exc:
            self.state.log(_stamp(now), "stop_modify_failed", id=pos["tag"], error=str(exc), kept=pos["stop"])
            return False
        pos["stop"] = new_stop
        self.state.put(pos)
        return True

    def sync(self, pos, ltp, now):
        """Each tick: did the stop fill? Is it still there? Did an option stop trigger but not fill?"""
        sid = pos.get("stop_order_id")
        if not sid:
            return self.protect(pos, now, ltp)
        try:
            st = self.broker.order_status(sid, segment=pos["segment"])
        except BrokerError as exc:
            self.state.log(_stamp(now), "stop_status_error", id=pos["tag"], error=str(exc))
            return pos
        if st["status"] == COMPLETE:
            return self._close(pos, float(st.get("avg_price") or pos["stop"]), "stop hit", now)
        if st["status"] in (CANCELLED, REJECTED):
            # a DAY stop expires at the close (BTST overnight) or was removed outside the bot: put it back
            self.state.log(_stamp(now), "stop_missing", id=pos["tag"], status=st["status"])
            return self.protect(pos, now, ltp)
        long_ = pos["side"] == "BUY"
        breached = ltp is not None and ((long_ and ltp <= pos["stop"]) or (not long_ and ltp >= pos["stop"]))
        if breached and (pos.get("stop_type") == SL or st["status"] == OPEN):
            since = pos.get("stop_breach_since")
            if not since:
                pos["stop_breach_since"] = _stamp(now)
                self.state.put(pos)
            elif (now - _parse(since)).total_seconds() >= self.bot["option_stop_grace_sec"]:
                return self.exit(pos, "stop triggered but not filled within %ss" % self.bot["option_stop_grace_sec"], now)
        return pos

    # -- exits --------------------------------------------------------------
    def exit(self, pos, reason, now, cancel_stop=True):
        """Cancel the stop and close at market. On failure the stop is put back."""
        sid = pos.get("stop_order_id")
        if cancel_stop and sid:
            try:
                self.broker.cancel_order(sid, segment=pos["segment"])
            except BrokerError:
                try:
                    st = self.broker.order_status(sid, segment=pos["segment"])
                except BrokerError:
                    st = {"status": "UNKNOWN"}  # the broker no longer knows the stop: close at market anyway
                    self.state.log(_stamp(now), "stop_unknown", id=pos["tag"], order_id=sid)
                if st["status"] == COMPLETE:
                    return self._close(pos, float(st.get("avg_price") or pos["stop"]), "stop hit", now)
        pos["exit_seq"] = pos.get("exit_seq", 0) + 1
        tag = tag_for(today_str(now), pos["strategy"], pos["symbol"], "X", pos["exit_seq"])
        try:
            r = self._send(pos, tag, self.exit_side(pos), pos["qty"], MARKET)
            st = self._wait_fill(r["order_id"], pos["segment"])
            if st["status"] != COMPLETE:
                raise BrokerError("exit order %s" % st["status"])
        except BrokerError as exc:
            self.state.log(_stamp(now), "exit_failed", id=pos["tag"], reason=reason, error=str(exc))
            pos["stop_order_id"] = None
            self.state.put(pos)
            if cancel_stop:
                self.protect(pos, now)  # never leave it naked
            else:
                set_kill("stop")  # stop failed AND exit failed: no new orders until a human looks
                self.state.log(_stamp(now), "UNPROTECTED_POSITION", id=pos["tag"], symbol=pos["symbol"])
            return pos
        return self._close(pos, float(st.get("avg_price")), reason, now)

    def _close(self, pos, price, reason, now):
        gross = journal.pnl(pos, pos["entry_price"], price, pos["qty"])
        cost = charges.round_trip(pos["kind"], pos["side"], pos["entry_price"], price, pos["qty"])
        net = round(gross - cost, 2)
        pos.update(status="closed", exit_price=price, exit_reason=reason, closed_at=_stamp(now),
                   gross_pnl_inr=gross, charges_inr=cost, pnl_inr=net)
        self.state.put(pos)
        self.state.log(_stamp(now), "exited", id=pos["tag"], price=price, reason=reason, pnl_inr=net,
                       gross_pnl_inr=gross, charges_inr=cost)
        return pos


def _parse(stamp):
    return datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
