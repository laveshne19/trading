"""Dashboard trade requests: queued by the page, carried out by the bot through the risk gate."""

import json
import unittest

from bot_helpers import FakeData, TempDataTest, at, cfg, eq_signal

from nse_trader.bot import manual
from nse_trader.bot.broker import PaperBroker
from nse_trader.bot.runner import Bot


def make_bot(prices=None):
    data = FakeData(prices=prices or {"RELIANCE": 1000.0})
    broker = PaperBroker(data, slippage_pct=0.0)
    return Bot(broker, cfg(), "paper", strategies=[], sleep=lambda s: None), broker


def buy(**kw):
    req = {"action": "buy", "symbol": "RELIANCE", "qty": 100, "stop": 990, "target": 1020, "hold": "intraday"}
    req.update(kw)
    return req


class ValidateTests(unittest.TestCase):
    def test_buy_needs_stop_target_and_sane_symbol(self):
        with self.assertRaises(ValueError):
            manual.validate(buy(stop=0))
        with self.assertRaises(ValueError):
            manual.validate(buy(target=980))
        with self.assertRaises(ValueError):
            manual.validate(buy(symbol="../etc/passwd"))
        with self.assertRaises(ValueError):
            manual.validate({"action": "sell_everything"})
        self.assertEqual(manual.validate(buy())["qty"], 100)

    def test_option_symbol_parsed(self):
        sig = manual.to_signal(dict(manual.validate(buy(symbol="LAURUSLABS26DEC2900CE", qty=425, stop=17,
                                                        target=32, hold="overnight"))), 21.1, 425)
        self.assertEqual((sig.kind, sig.segment, sig.underlying, sig.product), ("OPT", "FNO", "LAURUSLABS", "NRML"))


class RunnerManualTests(TempDataTest):
    def test_buy_is_entered_with_a_stop(self):
        bot, _ = make_bot()
        manual.submit("paper", buy())
        out = bot.tick(at("10:00"))
        self.assertEqual(len(out["entered"]), 1)
        pos = bot.state.open_positions()[0]
        self.assertEqual((pos["qty"], pos["stop"], pos["strategy"]), (100, 990, "manual"))
        self.assertTrue(pos.get("stop_order_id"))

    def test_buy_over_the_per_trade_limit_is_refused(self):
        bot, _ = make_bot()
        manual.submit("paper", buy(qty=1000, stop=950, target=1100))  # Rs 50,000 risk
        bot.tick(at("10:00"))
        pos = bot.state.open_positions()
        self.assertTrue(pos == [] or pos[0]["qty"] * 50 <= 3000)

    def test_buy_outside_entry_window_is_refused(self):
        bot, _ = make_bot()
        manual.submit("paper", buy())
        out = bot.tick(at("14:45"))
        self.assertEqual(out["entered"], [])
        self.assertIn("manual_rejected", [e["event"] for e in bot.state.events()])

    def test_stale_request_is_dropped(self):
        bot, _ = make_bot()
        rid = manual.submit("paper", buy())
        path = manual.requests_dir("paper") / ("%s.json" % rid)
        req = json.loads(path.read_text())
        req["created"] -= 10_000_000_000  # long ago
        path.write_text(json.dumps(req))
        out = bot.tick(at("10:00"))
        self.assertEqual(out["entered"], [])
        self.assertIn("manual_dropped", [e["event"] for e in bot.state.events()])

    def test_exit_and_stop_to_cost(self):
        bot, broker = make_bot()
        pos = bot.om.enter(eq_signal(), 100, at("10:00"))
        broker.set_price("RELIANCE", 1012.0)
        manual.submit("paper", {"action": "stop_to_cost", "tag": pos["tag"]})
        bot.tick(at("10:05"))
        self.assertEqual(bot.state.positions[pos["tag"]]["stop"], 1000.0)
        manual.submit("paper", {"action": "exit", "tag": pos["tag"]})
        out = bot.tick(at("10:06"))
        self.assertEqual(bot.state.positions[pos["tag"]]["status"], "closed")
        self.assertEqual(out["exited"][0]["symbol"], "RELIANCE")

    def test_requests_are_consumed_once(self):
        bot, _ = make_bot()
        manual.submit("paper", buy())
        bot.tick(at("10:00"))
        self.assertEqual(list(manual.requests_dir("paper").glob("*.json")), [])


if __name__ == "__main__":
    unittest.main()
