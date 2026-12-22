"""Market data for one bot tick, fetched once and cached.

Strategies read candles, LTPs and option contracts through this object so a
tick never asks the broker for the same thing twice. Errors are raised as
BrokerError for the runner to journal; a strategy skips that symbol.
"""

from datetime import datetime, time, timedelta

from ..candles import closed_bars, session_bars
from .broker import BrokerError

INTRADAY_MIN = 5


class MarketContext:
    def __init__(self, broker, cfg, now, cache=None):
        """`cache` is shared across ticks by the runner: daily bars are fetched once a
        day and 5-minute bars once per new bar, not on every 20-second tick."""
        self.broker, self.cfg, self.now = broker, cfg, now
        self._cache = cache if cache is not None else {}
        self._ltp, self._opt = {}, {}
        self._crude = "unset"

    def bars(self, symbol, exchange="NSE", segment="CASH"):
        """Today's closed 5-minute session bars up to now."""
        minute = (self.now.minute // INTRADAY_MIN) * INTRADAY_MIN
        key = ("5m", exchange, segment, symbol, self.now.replace(minute=minute, second=0))
        if key not in self._cache:
            start = datetime.combine(self.now.date(), time(9, 15))
            raw = self.broker.candles(exchange, segment, symbol, start, self.now, INTRADAY_MIN)
            todays = session_bars(raw, self.now.date())
            self._cache[key] = closed_bars(todays, self.now, INTRADAY_MIN)
        return self._cache[key]

    def daily(self, symbol, exchange="NSE", segment="CASH", days=90):
        """Completed daily bars before today."""
        key = ("1d", exchange, segment, symbol, self.now.date())
        if key not in self._cache:
            end = datetime.combine(self.now.date(), time(0, 0)) - timedelta(minutes=1)
            raw = self.broker.candles(exchange, segment, symbol, end - timedelta(days=days), end, 1440)
            self._cache[key] = [b for b in raw if b.start.date() < self.now.date()]
        return self._cache[key]

    def ltp(self, symbol, exchange="NSE", segment="CASH"):
        if symbol not in self._ltp:
            self._ltp.update(self.broker.ltp([(exchange, segment, symbol)]))
        if symbol not in self._ltp:
            raise BrokerError("no LTP for %s" % symbol)
        return self._ltp[symbol]

    def option(self, underlying, option_type, spot):
        key = (underlying, option_type)
        if key not in self._opt:
            self._opt[key] = self.broker.option_contract(underlying, option_type, spot, self.now)
        return self._opt[key]

    def crude_change(self):
        """MCX crude oil futures day change in %, or None when not configured / unavailable."""
        if self._crude == "unset":
            c = self.cfg["bot"]["crude"]
            self._crude = None
            if c.get("trading_symbol"):
                try:
                    self._crude = self.broker.day_change_pct(c.get("exchange", "MCX"), "COMMODITY",
                                                             c["trading_symbol"])
                except BrokerError:
                    self._crude = None
        return self._crude
