"""Winners run with a trailing stop, risk is measured from the real fill, and the
bot never has more than its capital limit in open trades."""

import unittest

from nse_trader.bot.broker import PaperBroker
from nse_trader.bot.riskgate import RiskGate
from nse_trader.bot.runner import Bot
from nse_trader.bot.state import BotState

from bot_helpers import TempDataTest, at, cfg, eq_signal


class LetProfitsRunTests(TempDataTest):
    def make_bot(self, price=1000.0, **bot):
        broker = PaperBroker(slippage_pct=0.0)
        broker.set_price("RELIANCE", price)
        return Bot(broker, cfg(**bot), "paper", sleep=lambda s: None), broker

    def test_target_does_not_close_a_winner(self):
        bot, broker = self.make_bot(let_profits_run=True)
        bot.om.enter(eq_signal(entry=1000, stop=990, target=1015), 100, at("10:00"))
        broker.set_price("RELIANCE", 1030.0)  # twice past the old target
        out = bot.tick(at("10:05"))
        self.assertEqual(out["exited"], [])
        pos = bot.state.open_positions()[0]
        self.assertGreater(pos["stop"], 1000)  # the stop has trailed into profit

    def test_trailing_stop_takes_the_exit_when_price_drops_back(self):
        bot, broker = self.make_bot(let_profits_run=True)
        bot.om.enter(eq_signal(entry=1000, stop=990, target=1015), 100, at("10:00"))
        broker.set_price("RELIANCE", 1040.0)
        bot.tick(at("10:05"))
        stop = bot.state.open_positions()[0]["stop"]
        self.assertAlmostEqual(stop, 1030.0)  # trails one risk unit (10) behind the high
        broker.set_price("RELIANCE", 1029.0)
        out = bot.tick(at("10:10"))
        self.assertEqual(len(out["exited"]), 1)
        self.assertGreater(out["exited"][0]["pnl_inr"], 2500)

    def test_fixed_target_still_works_when_switched_off(self):
        bot, broker = self.make_bot(let_profits_run=False)
        bot.om.enter(eq_signal(entry=1000, stop=990, target=1015), 100, at("10:00"))
        broker.set_price("RELIANCE", 1016.0)
        out = bot.tick(at("10:05"))
        self.assertIn("target", out["exited"][0]["reason"])


class FillAnchorTests(TempDataTest):
    def test_target_and_risk_follow_the_real_fill(self):
        broker = PaperBroker(slippage_pct=0.0)
        broker.set_price("RELIANCE", 995.0)  # fills 5 below the planned 1000
        bot = Bot(broker, cfg(min_reward_risk=1.5), "paper", sleep=lambda s: None)
        pos = bot.om.enter(eq_signal(side="BUY", entry=1000, stop=990, target=1015), 100, at("10:00"))
        self.assertEqual(pos["entry_price"], 995.0)
        self.assertAlmostEqual(pos["initial_risk"], 5.0)
        self.assertAlmostEqual(pos["target"], 1002.5)  # 1.5 x the real 5-point risk


class CapitalLimitTests(TempDataTest):
    def test_size_never_exceeds_the_capital_limit(self):
        gate = RiskGate(cfg(max_open_value_inr=100000))
        qty, why = gate.size(eq_signal(entry=1000, stop=990), 5000)
        self.assertEqual((qty, why), (100, "capital limit"))

    def test_open_trades_use_up_the_limit(self):
        gate = RiskGate(cfg(max_open_value_inr=100000))
        qty, _ = gate.size(eq_signal(entry=1000, stop=990), 5000, open_value=80000)
        self.assertEqual(qty, 20)

    def test_check_counts_open_positions(self):
        c = cfg(max_open_value_inr=100000)
        broker = PaperBroker(slippage_pct=0.0)
        broker.set_price("RELIANCE", 1000.0)
        bot = Bot(broker, c, "paper", sleep=lambda s: None)
        bot.om.enter(eq_signal(entry=1000, stop=990), 90, at("10:00"))
        d = bot.gate.check(eq_signal(symbol="SBIN", entry=500, stop=495, target=510), at("10:05"), bot.state)
        self.assertTrue(d.ok)
        self.assertEqual(d.qty, 20)  # Rs 10,000 of the Rs 1,00,000 limit is left


class StrategySwitchTests(TempDataTest):
    def test_switched_off_strategy_is_not_scanned(self):
        from nse_trader.bot.state import set_strategy

        class Probe:
            name = "orb"
            scanned = False

            def wants_scan(self, now):
                return True

            def scan(self, ctx):
                Probe.scanned = True
                return []

        broker = PaperBroker(slippage_pct=0.0)
        bot = Bot(broker, cfg(), "paper", strategies=[Probe()], sleep=lambda s: None)
        set_strategy("orb", False)
        bot.tick(at("10:00"))
        self.assertFalse(Probe.scanned)
        set_strategy("orb", True)
        bot.tick(at("10:01"))
        self.assertTrue(Probe.scanned)


class TrailingBacktestTests(unittest.TestCase):
    def bars(self, rows):
        from datetime import datetime, timedelta
        from nse_trader.candles import Bar
        t0 = datetime(2026, 12, 21, 9, 40)
        return [Bar(t0 + timedelta(minutes=5 * i), o, h, l, c, 1000) for i, (o, h, l, c) in enumerate(rows)]

    def test_winner_runs_past_the_old_target_then_trails_out(self):
        from datetime import time
        from nse_trader.bot.backtest import _walk_trailing
        rows = [(1000, 1012, 999, 1010), (1010, 1030, 1008, 1028), (1028, 1029, 1015, 1016)]
        exit_, why = _walk_trailing(self.bars(rows), "BUY", 1000, 990, time(15, 10))
        self.assertEqual((exit_, why), (1020, "trailing stop"))  # best 1030, trail 10 behind

    def test_loser_still_stops_at_the_fixed_stop(self):
        from datetime import time
        from nse_trader.bot.backtest import _walk_trailing
        exit_, why = _walk_trailing(self.bars([(1000, 1003, 989, 990)]), "BUY", 1000, 990, time(15, 10))
        self.assertEqual((exit_, why), (990, "stop"))


if __name__ == "__main__":
    unittest.main()
