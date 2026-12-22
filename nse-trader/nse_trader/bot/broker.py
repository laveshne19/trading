"""The broker interface the bot trades through, plus the paper-trading broker.

Two implementations share one interface:
  PaperBroker  (this file)        simulated fills on real prices, with slippage
                                   and charges. The default.
  GrowwBroker  (groww_broker.py)  the user's Groww account through the official
                                   growwapi SDK. Used for live orders and as the
                                   price source for paper trading.

Order statuses are normalised to OPEN, TRIGGER_PENDING, COMPLETE, CANCELLED
and REJECTED. Instruments are identified by (exchange, segment, symbol).
"""

import threading
import time

from . import charges

OPEN, TRIGGER_PENDING, COMPLETE, CANCELLED, REJECTED = (
    "OPEN", "TRIGGER_PENDING", "COMPLETE", "CANCELLED", "REJECTED")
DONE_STATUSES = (COMPLETE, CANCELLED, REJECTED)
MARKET, LIMIT, SL, SL_M = "MARKET", "LIMIT", "SL", "SL_M"
BUY, SELL = "BUY", "SELL"
CASH, FNO, COMMODITY = "CASH", "FNO", "COMMODITY"
MIS, NRML, CNC = "MIS", "NRML", "CNC"


class BrokerError(Exception):
    """An order or data call failed. The message never carries a credential."""


class RateLimiter:
    """At most `per_sec` calls in any rolling second (exchange threshold is 10/sec)."""

    def __init__(self, per_sec=2, clock=time.monotonic, sleep=time.sleep):
        self.per_sec = max(float(per_sec), 0.1)
        self.clock, self.sleep = clock, sleep
        self._stamps = []
        self._lock = threading.Lock()

    def wait(self):
        with self._lock:
            now = self.clock()
            self._stamps = [t for t in self._stamps if now - t < 1.0]
            if len(self._stamps) >= self.per_sec:
                pause = 1.0 - (now - self._stamps[0])
                if pause > 0:
                    self.sleep(pause)
                now = self.clock()
                self._stamps = [t for t in self._stamps if now - t < 1.0]
            self._stamps.append(now)


class Broker:
    """What the bot needs from a broker. Subclasses implement every method."""

    name = "broker"
    is_live = False

    def place_order(self, *, symbol, exchange, segment, product, side, qty, order_type,
                    price=None, trigger=None, tag):
        """Returns {"order_id", "status"}. Raises BrokerError on failure."""
        raise NotImplementedError

    def modify_order(self, order_id, *, segment, order_type, qty, price=None, trigger=None):
        raise NotImplementedError

    def cancel_order(self, order_id, *, segment):
        raise NotImplementedError

    def order_status(self, order_id, *, segment):
        """Returns {"order_id", "status", "filled_qty", "avg_price"}."""
        raise NotImplementedError

    def order_by_tag(self, tag, *, segment):
        """The order placed with this reference tag, or None. Used so a restart never double-orders."""
        raise NotImplementedError

    def open_orders(self):
        raise NotImplementedError

    def positions(self):
        """List of {"symbol", "segment", "exchange", "product", "net_qty", "avg_price"}."""
        raise NotImplementedError

    def ltp(self, instruments):
        """instruments: [(exchange, segment, symbol)] -> {symbol: price}."""
        raise NotImplementedError

    def candles(self, exchange, segment, symbol, start, end, interval_min):
        """Bars (nse_trader.candles.Bar) between two IST datetimes."""
        raise NotImplementedError

    def day_change_pct(self, exchange, segment, symbol):
        raise NotImplementedError

    def option_contract(self, underlying, option_type, spot, now):
        """Nearest-expiry ATM option: {"symbol", "strike", "expiry", "ltp", "oi", "volume", "lot_size"}."""
        raise NotImplementedError

    def available_margin(self):
        raise NotImplementedError


class PaperBroker(Broker):
    """Simulated fills. Prices come from `data` (any object with the market-data
    methods above, normally a GrowwBroker) or from set_price() in tests.

    MARKET fills at once at LTP plus slippage against you. LIMIT fills when
    marketable. SL / SL_M rest until the LTP crosses the trigger, checked on
    every ltp() or step() call. Each fill books Rs 20 + taxes in `charges_inr`.
    """

    name = "paper"

    def __init__(self, data=None, slippage_pct=0.1, available_margin=150000.0, state_file=None):
        self.data = data
        self.slippage = slippage_pct / 100.0
        self.margin = float(available_margin)
        self.state_file = state_file
        self.prices = {}
        self.orders = {}
        self.by_tag = {}
        self.pos = {}
        self.charges_inr = 0.0
        self.realised_inr = 0.0
        self._next_id = 1
        self._load()

    # -- persistence: paper orders survive between `bot run` processes ------
    def _load(self):
        if not self.state_file:
            return
        from .. import store
        raw = store.read_json(self.state_file, {}) or {}
        self.orders = raw.get("orders", {})
        self.by_tag = {o["tag"]: oid for oid, o in self.orders.items()}
        self.pos = {(p["symbol"], p["product"]): p for p in raw.get("positions", [])}
        self.charges_inr = raw.get("charges_inr", 0.0)
        self.realised_inr = raw.get("realised_inr", 0.0)
        self._next_id = raw.get("next_id", 1)

    def _save(self):
        if not self.state_file:
            return
        from .. import store
        store.write_json(self.state_file, {"orders": self.orders, "positions": list(self.pos.values()),
                                           "charges_inr": round(self.charges_inr, 2),
                                           "realised_inr": round(self.realised_inr, 2),
                                           "next_id": self._next_id})

    # -- prices -------------------------------------------------------------
    def set_price(self, symbol, price):
        self.prices[symbol] = float(price)
        self.step()

    def ltp(self, instruments):
        """Fresh prices from the data source (or the set_price values), then
        resting stops and limits are checked against them."""
        if self.data is not None and instruments:
            for sym, px in self.data.ltp(list(instruments)).items():
                self.prices[sym] = float(px)
        self.step()
        return {s: self.prices[s] for _, _, s in instruments if s in self.prices}

    def candles(self, exchange, segment, symbol, start, end, interval_min):
        if self.data is None:
            raise BrokerError("paper broker has no data source for candles")
        return self.data.candles(exchange, segment, symbol, start, end, interval_min)

    def day_change_pct(self, exchange, segment, symbol):
        if self.data is None:
            raise BrokerError("paper broker has no data source")
        return self.data.day_change_pct(exchange, segment, symbol)

    def option_contract(self, underlying, option_type, spot, now):
        if self.data is None:
            raise BrokerError("paper broker has no data source for option chains")
        return self.data.option_contract(underlying, option_type, spot, now)

    def available_margin(self):
        return self.margin

    # -- orders -------------------------------------------------------------
    def place_order(self, *, symbol, exchange, segment, product, side, qty, order_type,
                    price=None, trigger=None, tag):
        if tag in self.by_tag:
            raise BrokerError("duplicate order reference %s" % tag)
        if qty <= 0:
            raise BrokerError("quantity must be positive")
        if order_type in (SL, SL_M) and trigger is None:
            raise BrokerError("stop order needs a trigger price")
        if order_type in (LIMIT, SL) and price is None:
            raise BrokerError("%s order needs a price" % order_type)
        self._refresh(exchange, segment, symbol)
        oid = "P%06d" % self._next_id
        self._next_id += 1
        self.orders[oid] = {
            "order_id": oid, "tag": tag, "symbol": symbol, "exchange": exchange, "segment": segment,
            "product": product, "side": side, "qty": int(qty), "order_type": order_type,
            "price": price, "trigger": trigger, "status": OPEN if order_type in (MARKET, LIMIT) else TRIGGER_PENDING,
            "filled_qty": 0, "avg_price": None,
        }
        self.by_tag[tag] = oid
        self._try_fill(self.orders[oid])
        self._save()
        return {"order_id": oid, "status": self.orders[oid]["status"]}

    def modify_order(self, order_id, *, segment, order_type, qty, price=None, trigger=None):
        o = self._get(order_id)
        if o["status"] in DONE_STATUSES:
            raise BrokerError("order %s is already %s" % (order_id, o["status"]))
        o.update({"order_type": order_type, "qty": int(qty), "price": price, "trigger": trigger})
        self._try_fill(o)
        self._save()
        return {"order_id": order_id, "status": o["status"]}

    def cancel_order(self, order_id, *, segment):
        o = self._get(order_id)
        if o["status"] in DONE_STATUSES:
            raise BrokerError("order %s is already %s" % (order_id, o["status"]))
        o["status"] = CANCELLED
        self._save()
        return {"order_id": order_id, "status": CANCELLED}

    def order_status(self, order_id, *, segment):
        o = self._get(order_id)
        if o["status"] not in DONE_STATUSES and self._refresh(o["exchange"], o["segment"], o["symbol"]):
            self._try_fill(o)
            self._save()
        return {k: o[k] for k in ("order_id", "status", "filled_qty", "avg_price")}

    def order_by_tag(self, tag, *, segment):
        oid = self.by_tag.get(tag)
        return self.order_status(oid, segment=segment) if oid else None

    def open_orders(self):
        return [dict(o) for o in self.orders.values() if o["status"] not in DONE_STATUSES]

    def positions(self):
        return [dict(p) for p in self.pos.values() if p["net_qty"] != 0]

    def step(self):
        for o in list(self.orders.values()):
            if o["status"] not in DONE_STATUSES:
                self._try_fill(o)
        self._save()

    # -- internals ----------------------------------------------------------
    def _refresh(self, exchange, segment, symbol):
        """Pull a fresh price from the data source, if there is one."""
        if self.data is None:
            return False
        try:
            got = self.data.ltp([(exchange, segment, symbol)])
        except BrokerError:
            return False
        if symbol in got:
            self.prices[symbol] = float(got[symbol])
            return True
        return False

    def _get(self, order_id):
        if order_id not in self.orders:
            raise BrokerError("unknown order %s" % order_id)
        return self.orders[order_id]

    def _try_fill(self, o):
        px = self.prices.get(o["symbol"])
        if px is None:
            return
        buy = o["side"] == BUY
        slip = px * self.slippage
        kind = o["order_type"]
        fill = None
        if kind == MARKET:
            fill = px + slip if buy else px - slip
        elif kind == LIMIT:
            if (buy and px <= o["price"]) or (not buy and px >= o["price"]):
                fill = min(px, o["price"]) if buy else max(px, o["price"])
        else:
            hit = px >= o["trigger"] if buy else px <= o["trigger"]
            if not hit:
                return
            if kind == SL_M:
                fill = px + slip if buy else px - slip
            elif (buy and px <= o["price"]) or (not buy and px >= o["price"]):
                fill = px
            else:
                o["status"] = OPEN  # triggered, limit not reachable: rests as a limit order
                return
        if fill is not None:
            self._book(o, round(fill, 2))

    def _book(self, o, fill):
        o.update({"status": COMPLETE, "filled_qty": o["qty"], "avg_price": fill})
        kind = "EQ" if o["segment"] == CASH else ("OPT" if o["symbol"].endswith(("CE", "PE")) else "FUT")
        self.charges_inr += charges.order_charges(kind, o["side"], fill, o["qty"])
        key = (o["symbol"], o["product"])
        p = self.pos.setdefault(key, {"symbol": o["symbol"], "segment": o["segment"], "exchange": o["exchange"],
                                      "product": o["product"], "net_qty": 0, "avg_price": 0.0})
        signed = o["qty"] if o["side"] == BUY else -o["qty"]
        old = p["net_qty"]
        new = old + signed
        if old == 0 or (old > 0) == (signed > 0):
            p["avg_price"] = round((p["avg_price"] * abs(old) + fill * abs(signed)) / abs(new), 4)
        else:
            closed = min(abs(old), abs(signed))
            self.realised_inr += (fill - p["avg_price"]) * closed * (1 if old > 0 else -1)
            if new != 0 and (new > 0) != (old > 0):
                p["avg_price"] = fill
        p["net_qty"] = new
