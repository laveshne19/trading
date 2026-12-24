"""The user's Groww account, through Groww's official `growwapi` SDK (v1.5.0).

Install it only on the machine that trades:  pip install growwapi
(the rest of nse-trader is plain standard-library Python).

SDK methods used (all in growwapi/groww/client.py, class GrowwAPI):
  get_access_token, place_order, modify_order, cancel_order, get_order_status,
  get_order_detail, get_order_status_by_reference, get_order_list,
  get_positions_for_user, get_ltp, get_quote, get_historical_candles
  (falls back to the deprecated get_historical_candle_data), get_expiries,
  get_option_chain, get_instrument_by_exchange_and_trading_symbol,
  get_available_margin_details.

Response field names are read defensively (several spellings accepted)
because Groww's response schemas were not available offline when this was
written. Run `bot status --live` once with real credentials before trading.
"""

import time
from datetime import datetime, timedelta

from ..candles import extract_candles, parse_bars
from .broker import (CANCELLED, COMPLETE, OPEN, REJECTED, TRIGGER_PENDING, Broker,
                     BrokerError, RateLimiter)
from .creds import Credentials, redact, register_secret, totp

# Seconds to wait before trying a rate-limited candle call again. Short, so a live tick is never held up for long.
CANDLE_WAITS = (1, 3)
# Backtests have no live trades to look after, so they can wait out Groww's per-minute limit.
BACKTEST_CANDLE_WAITS = (2, 5, 15, 30)

STATUS_MAP = {
    "EXECUTED": COMPLETE, "COMPLETED": COMPLETE, "COMPLETE": COMPLETE, "DELIVERY_AWAITED": COMPLETE,
    "CANCELLED": CANCELLED, "REJECTED": REJECTED, "FAILED": REJECTED,
    "TRIGGER_PENDING": TRIGGER_PENDING,
}


def normalise_status(raw):
    return STATUS_MAP.get(str(raw or "").upper(), OPEN)


def _first(d, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return default


def _ts(value):
    """Groww candle time: epoch seconds/millis or an ISO string, as IST text."""
    if isinstance(value, (int, float)):
        secs = value / 1000 if value > 1e11 else value
        from ..clock import IST
        return datetime.fromtimestamp(secs, IST).strftime("%Y-%m-%dT%H:%M:%S")
    return str(value)


def rows_to_bars(payload):
    """Candle rows [ts, o, h, l, c, v, ...] (Groww's format) -> Bar list."""
    try:
        rows = extract_candles(payload)
    except ValueError:
        rows = []
    dict_rows = []
    prev_close = None
    for r in rows or []:
        row = dict(r) if isinstance(r, dict) else {
            "timestamp": _ts(r[0]), "open": r[1], "high": r[2], "low": r[3], "close": r[4],
            "volume": r[5] if len(r) > 5 else 0}
        if row.get("close") is None or row.get("high") is None or row.get("low") is None:
            continue  # an incomplete candle carries no usable price
        if row.get("open") is None:  # Groww sometimes omits the open on daily stock candles
            row["open"] = prev_close if prev_close is not None else row["close"]
        prev_close = row["close"]
        dict_rows.append(row)
    return parse_bars(dict_rows)


def connect_client(creds=None):
    """Log in with whatever .env provides. Returns a growwapi.GrowwAPI."""
    creds = creds or Credentials()
    try:
        from growwapi import GrowwAPI
    except ImportError as exc:
        raise BrokerError("the growwapi package is not installed: pip install growwapi") from exc
    try:
        if creds.method == "access_token":
            token = creds.get("GROWW_ACCESS_TOKEN")
        elif creds.method == "totp":
            token = GrowwAPI.get_access_token(api_key=creds.get("GROWW_API_KEY"),
                                              totp=totp(creds.get("GROWW_TOTP_SECRET")))
        elif creds.method == "api_secret":
            token = GrowwAPI.get_access_token(api_key=creds.get("GROWW_API_KEY"),
                                              secret=creds.get("GROWW_API_SECRET"))
        else:
            raise BrokerError("no Groww credentials: copy .env.example to .env and fill it in")
        register_secret(token if isinstance(token, str) else "")
        return GrowwAPI(token)
    except BrokerError:
        raise
    except Exception as exc:  # the SDK raises its own types; never echo a secret
        raise BrokerError("Groww login failed: %s" % redact(exc)) from None


def is_rate_limit(exc):
    return "rate limit" in str(exc).lower()


class GrowwBroker(Broker):
    name = "groww"
    is_live = True
    VALIDITY = "DAY"

    def __init__(self, client, max_orders_per_sec=2, timeout=10, candle_waits=CANDLE_WAITS, sleep=time.sleep):
        self.c = client
        self.limiter = RateLimiter(max_orders_per_sec)
        self.timeout = timeout
        self._lots = {}
        self.candle_waits, self.sleep = candle_waits, sleep

    def _call(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            raise BrokerError("%s failed: %s" % (getattr(fn, "__name__", "call"), redact(exc))) from None

    # -- orders -------------------------------------------------------------
    def place_order(self, *, symbol, exchange, segment, product, side, qty, order_type,
                    price=None, trigger=None, tag):
        self.limiter.wait()
        r = self._call(self.c.place_order, validity=self.VALIDITY, exchange=exchange, order_type=order_type,
                       product=product, quantity=int(qty), segment=segment, trading_symbol=symbol,
                       transaction_type=side, order_reference_id=tag, price=price or 0.0,
                       trigger_price=trigger, timeout=self.timeout)
        status = normalise_status(_first(r, "order_status"))
        if status == REJECTED:
            raise BrokerError("order rejected: %s" % redact(_first(r, "remark", default="")))
        return {"order_id": _first(r, "groww_order_id", "order_id"), "status": status}

    def modify_order(self, order_id, *, segment, order_type, qty, price=None, trigger=None):
        self.limiter.wait()
        r = self._call(self.c.modify_order, order_type=order_type, segment=segment, groww_order_id=order_id,
                       quantity=int(qty), price=price, trigger_price=trigger, timeout=self.timeout)
        return {"order_id": order_id, "status": normalise_status(_first(r, "order_status"))}

    def cancel_order(self, order_id, *, segment):
        self.limiter.wait()
        r = self._call(self.c.cancel_order, groww_order_id=order_id, segment=segment, timeout=self.timeout)
        return {"order_id": order_id, "status": normalise_status(_first(r, "order_status", default="CANCELLED"))}

    def _status_from(self, r, order_id, segment):
        status = normalise_status(_first(r, "order_status"))
        avg = _first(r, "average_fill_price", "avg_fill_price", "average_price")
        if status == COMPLETE and avg is None and order_id:
            detail = self._call(self.c.get_order_detail, segment=segment, groww_order_id=order_id,
                                timeout=self.timeout)
            avg = _first(detail, "average_fill_price", "avg_fill_price", "average_price", "price")
        return {"order_id": order_id or _first(r, "groww_order_id"), "status": status,
                "filled_qty": int(_first(r, "filled_quantity", "filled_qty", default=0) or 0),
                "avg_price": float(avg) if avg is not None else None}

    def order_status(self, order_id, *, segment):
        r = self._call(self.c.get_order_status, segment=segment, groww_order_id=order_id, timeout=self.timeout)
        return self._status_from(r, order_id, segment)

    def order_by_tag(self, tag, *, segment):
        try:
            r = self.c.get_order_status_by_reference(segment=segment, order_reference_id=tag, timeout=self.timeout)
        except Exception as exc:
            if "NotFound" in type(exc).__name__ or "404" in str(exc):
                return None
            raise BrokerError("order lookup failed: %s" % redact(exc)) from None
        if not r:
            return None
        return self._status_from(r, _first(r, "groww_order_id"), segment)

    def open_orders(self):
        out = []
        for seg in ("CASH", "FNO"):
            r = self._call(self.c.get_order_list, segment=seg, timeout=self.timeout)
            for o in _first(r, "order_list", "orders", default=[]) or []:
                status = normalise_status(_first(o, "order_status"))
                if status in (OPEN, TRIGGER_PENDING):
                    out.append({"order_id": _first(o, "groww_order_id"), "tag": _first(o, "order_reference_id"),
                                "symbol": _first(o, "trading_symbol"), "segment": seg, "status": status,
                                "side": _first(o, "transaction_type"), "order_type": _first(o, "order_type"),
                                "qty": _first(o, "quantity"), "trigger": _first(o, "trigger_price")})
        return out

    def positions(self):
        out = []
        for seg in ("CASH", "FNO"):
            r = self._call(self.c.get_positions_for_user, segment=seg, timeout=self.timeout)
            for p in _first(r, "positions", default=[]) or []:
                qty = int(_first(p, "quantity", "net_quantity", default=0) or 0)
                if qty:
                    out.append({"symbol": _first(p, "trading_symbol"), "segment": seg,
                                "exchange": _first(p, "exchange", default="NSE"),
                                "product": _first(p, "product"), "net_qty": qty,
                                "avg_price": float(_first(p, "net_price", "average_price", default=0) or 0)})
        return out

    # -- market data --------------------------------------------------------
    def ltp(self, instruments):
        out = {}
        by_seg = {}
        for exchange, segment, symbol in instruments:
            by_seg.setdefault(segment, []).append(("%s_%s" % (exchange, symbol), symbol))
        for segment, pairs in by_seg.items():
            r = self._call(self.c.get_ltp, exchange_trading_symbols=tuple(k for k, _ in pairs),
                           segment=segment, timeout=self.timeout)
            for key, symbol in pairs:
                if r.get(key) is not None:
                    out[symbol] = float(r[key])
        return out

    def candles(self, exchange, segment, symbol, start, end, interval_min):
        for pause in self.candle_waits:
            try:
                return self._candles_once(exchange, segment, symbol, start, end, interval_min)
            except BrokerError as exc:
                if not is_rate_limit(exc):
                    raise
                self.sleep(pause)
        return self._candles_once(exchange, segment, symbol, start, end, interval_min)

    def _candles_once(self, exchange, segment, symbol, start, end, interval_min):
        fmt = "%Y-%m-%d %H:%M:%S"
        interval = "1day" if interval_min >= 1440 else "%dminute" % interval_min
        try:
            r = self.c.get_historical_candles(exchange=exchange, segment=segment,
                                              groww_symbol="%s-%s" % (exchange, symbol),
                                              start_time=start.strftime(fmt), end_time=end.strftime(fmt),
                                              candle_interval=interval, timeout=self.timeout)
        except Exception as exc:
            if is_rate_limit(exc):  # the old API shares the limit, so asking it too only makes things worse
                raise BrokerError("candles for %s failed: %s" % (symbol, redact(exc))) from None
            r = self._call(self.c.get_historical_candle_data, trading_symbol=symbol, exchange=exchange,
                           segment=segment, start_time=start.strftime(fmt), end_time=end.strftime(fmt),
                           interval_in_minutes=interval_min, timeout=self.timeout)
        return rows_to_bars(r)

    def day_change_pct(self, exchange, segment, symbol):
        q = self._call(self.c.get_quote, trading_symbol=symbol, exchange=exchange, segment=segment,
                       timeout=self.timeout)
        pct = _first(q, "day_change_perc", "day_change_percent")
        if pct is not None:
            return float(pct)
        last, prev = _first(q, "last_price"), _first(_first(q, "ohlc", default={}), "close")
        if not last or not prev:
            raise BrokerError("no day change for %s" % symbol)
        return (float(last) - float(prev)) / float(prev) * 100

    def option_contract(self, underlying, option_type, spot, now):
        r = self._call(self.c.get_expiries, exchange="NSE", underlying_symbol=underlying, timeout=self.timeout)
        # skip today's and tomorrow's expiry: an option bought for tomorrow morning must not expire then
        earliest = (now.date() + timedelta(days=1)).isoformat()
        expiries = sorted(e for e in (_first(r, "expiries", default=[]) or []) if str(e)[:10] > earliest)
        if not expiries:
            raise BrokerError("no future expiry for %s" % underlying)
        expiry = str(expiries[0])[:10]
        chain = self._call(self.c.get_option_chain, exchange="NSE", underlying=underlying, expiry_date=expiry,
                           timeout=self.timeout)
        strikes = _first(chain, "strikes", default={}) or {}
        if not strikes:
            raise BrokerError("empty option chain for %s %s" % (underlying, expiry))
        strike = min(strikes, key=lambda k: abs(float(k) - spot))
        leg = strikes[strike].get(option_type) or {}
        symbol = _first(leg, "trading_symbol")
        if not symbol:
            raise BrokerError("no %s at strike %s for %s" % (option_type, strike, underlying))
        return {"symbol": symbol, "strike": float(strike), "expiry": expiry, "option_type": option_type,
                "ltp": float(_first(leg, "ltp", default=0) or 0),
                "oi": float(_first(leg, "open_interest", "oi", default=0) or 0),
                "volume": float(_first(leg, "volume", default=0) or 0),
                "lot_size": self._lot_size(symbol)}

    def _lot_size(self, symbol):
        if symbol not in self._lots:
            inst = self._call(self.c.get_instrument_by_exchange_and_trading_symbol, "NSE", symbol)
            lot = int(float(_first(inst, "lot_size", default=0) or 0))
            if lot <= 0:
                raise BrokerError("no lot size for %s" % symbol)
            self._lots[symbol] = lot
        return self._lots[symbol]

    def available_margin(self):
        r = self._call(self.c.get_available_margin_details, timeout=self.timeout)
        fno = _first(r, "fno_margin_details", default={}) or {}
        value = _first(fno, "option_buy_balance_available", "future_balance_available")
        if value is None:
            value = _first(r, "clear_cash", default=0)
        return float(value or 0)
