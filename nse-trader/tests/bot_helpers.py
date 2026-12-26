"""Shared fixtures for the bot tests: a temp data folder, fake market data, synthetic bars."""

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from nse_trader import config as config_mod  # noqa: E402
from nse_trader.bot.broker import BrokerError, PaperBroker  # noqa: E402
from nse_trader.bot.strategies.base import Signal  # noqa: E402
from nse_trader.candles import Bar  # noqa: E402

DAY = "2026-12-21"


def at(hhmm, day=DAY):
    return datetime.strptime("%s %s" % (day, hhmm), "%Y-%m-%d %H:%M")


def cfg(**bot):
    # older tests check fixed targets and uncapped sizing; new tests switch these on themselves
    bot = dict({"let_profits_run": False, "max_open_value_inr": 0, "trend_filter": {"enabled": False},
                "profit_lock": {}, "option_entry_discount_pct": -1.0, "stock_entry": "market"}, **bot)
    c = config_mod.merged({"bot": bot})
    c["allow"] = {"equity_intraday": True, "futures": True, "options_buy": True, "options_sell": True}
    return c


def eq_signal(symbol="RELIANCE", side="BUY", entry=1000.0, stop=990.0, target=1015.0, hold="intraday"):
    return Signal(strategy="orb", underlying=symbol, symbol=symbol, exchange="NSE", segment="CASH", kind="EQ",
                  side=side, entry=entry, stop=stop, target=target, reason="test",
                  hold=hold, meta={"view": "long" if side == "BUY" else "short"})


def opt_signal(symbol="NIFTY26D2425600CE", underlying="NIFTY", entry=100.0, stop=70.0, target=145.0, lot=65,
               hold="overnight"):
    return Signal(strategy="btst", underlying=underlying, symbol=symbol, exchange="NSE", segment="FNO", kind="OPT",
                  side="BUY", entry=entry, stop=stop, target=target, reason="test", lot_size=lot,
                  product="NRML", hold=hold, expiry="2026-12-24", meta={"view": "long"})


def bars_from(day, closes, start="09:15", vol=1000.0, spread=1.0):
    """5-minute bars whose closes follow `closes`; each bar opens at the previous close."""
    t = at(start, day)
    out, prev = [], closes[0]
    for c in closes:
        out.append(Bar(t, prev, max(prev, c) + spread, min(prev, c) - spread, c, vol))
        prev = c
        t += timedelta(minutes=5)
    return out


def daily_from(end_day, closes):
    end = datetime.strptime(end_day, "%Y-%m-%d")
    out = []
    for i, c in enumerate(closes):
        d = end - timedelta(days=len(closes) - i)
        out.append(Bar(d, c - 1, c + 2, c - 2, c, 1e6))
    return out


class FakeData:
    """Market data for PaperBroker / MarketContext in tests."""

    def __init__(self, intraday=None, daily=None, prices=None, contracts=None, crude=None):
        self.intraday = intraday or {}
        self.daily_bars = daily or {}
        self.prices = prices or {}
        self.contracts = contracts or {}
        self.crude = crude

    def ltp(self, instruments):
        return {s: self.prices[s] for _, _, s in instruments if s in self.prices}

    def candles(self, exchange, segment, symbol, start, end, interval_min):
        src = self.daily_bars if interval_min >= 1440 else self.intraday
        if symbol not in src:
            raise BrokerError("no candles for %s" % symbol)
        return [b for b in src[symbol] if start <= b.start <= end]

    def day_change_pct(self, exchange, segment, symbol):
        if self.crude is None:
            raise BrokerError("no quote")
        return self.crude

    def option_contract(self, underlying, option_type, spot, now):
        key = (underlying, option_type)
        if key not in self.contracts:
            raise BrokerError("no chain")
        return self.contracts[key]


class FailingStopBroker(PaperBroker):
    """Rejects stop orders; optionally rejects market exits too."""

    def __init__(self, *a, fail_exit=False, **k):
        super().__init__(*a, **k)
        self.fail_exit = fail_exit
        self.market_orders = 0

    def place_order(self, **kw):
        if kw["order_type"] in ("SL", "SL_M"):
            raise BrokerError("stop rejected by exchange")
        if kw["order_type"] == "MARKET":
            self.market_orders += 1
            if self.fail_exit and self.market_orders > 1:  # the first MARKET order is the entry
                raise BrokerError("exit rejected")
        return super().place_order(**kw)


class TempDataTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["NSE_TRADER_DATA"] = self.tmp.name

    def tearDown(self):
        os.environ.pop("NSE_TRADER_DATA", None)
        self.tmp.cleanup()
