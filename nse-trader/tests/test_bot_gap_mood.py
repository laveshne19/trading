"""Opening-gap strategy and the overnight mood it reads."""

import unittest
from datetime import date, datetime

from nse_trader.bot import mood
from nse_trader.bot.backtest import backtest_gap
from nse_trader.bot.strategies import gap

from bot_helpers import TempDataTest, bars_from, cfg, daily_from

G = {"gap_pct": 0.5}


class Bar:
    def __init__(self, o, c):
        self.open, self.close = o, c


class GapTests(unittest.TestCase):
    def test_gap_down_that_keeps_falling_buys_a_put(self):
        setup, why = gap.evaluate("NIFTY", [Bar(24800, 24750)], 25000, G)
        self.assertEqual(setup["option_type"], "PE")
        self.assertEqual(setup["view"], "short")
        self.assertIn("-0.80%", why)

    def test_gap_being_filled_is_skipped(self):
        self.assertIsNone(gap.evaluate("NIFTY", [Bar(24800, 24850)], 25000, G)[0])
        self.assertIsNone(gap.evaluate("NIFTY", [Bar(24950, 24900)], 25000, G)[0])  # gap too small

    def test_gap_up_buys_a_call_unless_the_mood_is_risk_off(self):
        self.assertEqual(gap.evaluate("NIFTY", [Bar(25200, 25260)], 25000, G)[0]["option_type"], "CE")
        setup, why = gap.evaluate("NIFTY", [Bar(25200, 25260)], 25000, G, mood="risk_off")
        self.assertIsNone(setup)
        self.assertIn("risk_off", why)

    def test_current_mood_ignores_stale_files(self):
        now = datetime(2026, 12, 23, 9, 20)
        fresh = {"mood": {"at": "2026-12-23 08:00:00", "label": "risk_off"}}
        stale = {"mood": {"at": "2026-12-21 08:00:00", "label": "risk_off"}}
        self.assertEqual(gap.current_mood(now, fresh), "risk_off")
        self.assertIsNone(gap.current_mood(now, stale))


class MoodTests(unittest.TestCase):
    def test_futures_move_decides(self):
        self.assertEqual(mood.label(-1.2, 5), "risk_off")
        self.assertEqual(mood.label(1.0, -5), "risk_on")

    def test_headlines_decide_only_on_a_quiet_futures_day(self):
        score, hits = mood.headline_score([{"title": "Markets crash as war fears escalate"},
                                           {"title": "Oil tumbles in panic selling"}])
        self.assertLessEqual(score, -3)
        self.assertIn("-war", hits)
        self.assertEqual(mood.label(0.1, score), "risk_off")
        self.assertIsNone(mood.label(0.6, score))

    def test_build(self):
        m = mood.build(datetime(2026, 12, 23, 8, 0), {"SPFUT": {"change_pct": -1.1}}, [])
        self.assertEqual(m["label"], "risk_off")
        self.assertIn("puts", m["summary"])


class GapBacktestTests(TempDataTest):
    def test_gap_down_day_makes_money_with_the_trailing_stop(self):
        day = date(2026, 12, 22)
        closes = [24800 - 15 * i for i in range(60)]  # opens -0.8% and keeps falling
        bars = bars_from(day, closes)
        daily = daily_from("2026-12-21", [25000] * 30)
        trades = backtest_gap(cfg(let_profits_run=True), {"NIFTY": (bars, daily)}, lot_sizes={"NIFTY": 65})
        self.assertEqual(len(trades), 1)
        self.assertGreater(trades[0]["net_inr"], 0)


if __name__ == "__main__":
    unittest.main()
