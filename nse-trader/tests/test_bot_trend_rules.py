"""The 23 Dec rules: trade with the market and the daily trend, buy on a limit,
and lock option profit once the premium is up 12%."""

import unittest

from nse_trader.bot.broker import LIMIT, MARKET, PaperBroker
from nse_trader.bot.runner import Bot
from nse_trader.bot.strategies import trend

from bot_helpers import TempDataTest, at, cfg, eq_signal, opt_signal

UP = [100 + i for i in range(30)]      # rising closes: EMA well under the last price
DOWN = [130 - i for i in range(30)]    # falling closes
TF = {"enabled": True, "ema_days": 20, "market_threshold_pct": 0.25}


class TrendFilterTests(unittest.TestCase):
    def test_long_needs_price_above_the_daily_ema(self):
        ok, note = trend.allows("long", UP, 131, 0.1, TF)
        self.assertTrue(ok)
        self.assertIn("daily trend", note)
        ok, note = trend.allows("long", DOWN, 100, 0.1, TF)
        self.assertFalse(ok)
        self.assertIn("fights the daily trend", note)

    def test_market_direction_blocks_the_wrong_side(self):
        self.assertFalse(trend.allows("long", UP, 131, -0.5, TF)[0])
        self.assertFalse(trend.allows("short", DOWN, 100, 0.5, TF)[0])
        self.assertTrue(trend.allows("short", DOWN, 100, -0.5, TF)[0])

    def test_missing_data_and_switched_off_do_not_block(self):
        self.assertTrue(trend.allows("long", [], None, None, TF)[0])
        self.assertTrue(trend.allows("long", DOWN, 100, -2.0, dict(TF, enabled=False))[0])

    def test_market_change(self):
        self.assertAlmostEqual(trend.market_change_pct(25000, 25250), 1.0)
        self.assertIsNone(trend.market_change_pct(None, 25250))


class EntryAndLockTests(TempDataTest):
    def make_bot(self, **bot):
        broker = PaperBroker(slippage_pct=0.0)
        return Bot(broker, cfg(**bot), "paper", sleep=lambda s: None), broker

    def test_option_buys_bid_under_the_live_premium(self):
        bot, _ = self.make_bot(option_entry_discount_pct=2.0)
        kind, price = bot.om.entry_order(opt_signal(entry=100.0, stop=70.0, target=145.0))
        self.assertEqual(kind, LIMIT)
        self.assertAlmostEqual(price, 98.0)

    def test_stocks_bid_at_the_signal_price_not_market(self):
        bot, _ = self.make_bot(stock_entry="limit")
        kind, price = bot.om.entry_order(eq_signal(entry=1000, stop=990, target=1015))
        self.assertEqual(kind, LIMIT)
        self.assertAlmostEqual(price, 1000.0)
        bot, _ = self.make_bot(stock_entry="market")
        self.assertEqual(bot.om.entry_order(eq_signal(entry=1000, stop=990, target=1015))[0], MARKET)

    def test_option_profit_lock_at_12_percent(self):
        bot, _ = self.make_bot(profit_lock={"at_pct": 12.0, "keep_pct": 5.0})
        pos = {"kind": "OPT", "side": "BUY", "entry_price": 100.0}
        self.assertIsNone(bot.om.lock_stop(pos, 110.0))
        self.assertAlmostEqual(bot.om.lock_stop(pos, 113.0), 105.0)
        self.assertIsNone(bot.om.lock_stop(dict(pos, kind="EQ"), 113.0))

    def test_runner_skips_a_long_against_a_falling_trend(self):
        bot, broker = self.make_bot(trend_filter=TF)

        class Ctx:
            def daily(self, symbol):
                return [type("B", (), {"close": c})() for c in DOWN]

            def ltp(self, symbol):
                return 100.0

        sig = eq_signal(entry=1000, stop=990, target=1015)
        sig.meta["view"] = "long"
        ok, note = bot.trend_check(Ctx(), sig)
        self.assertFalse(ok)
        self.assertIn("daily trend", note)


if __name__ == "__main__":
    unittest.main()
