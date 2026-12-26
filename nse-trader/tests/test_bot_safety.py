"""Bot safety rules: risk gate, stops, exits, kill switch, idempotency, secrets.

Run from nse-trader/:  python3 -m unittest discover -s tests
"""

import io
import logging
import os
import unittest
from pathlib import Path

from bot_helpers import FailingStopBroker, FakeData, TempDataTest, at, cfg, eq_signal, opt_signal

from nse_trader import journal
from nse_trader.bot import creds as creds_mod
from nse_trader.bot.broker import COMPLETE, BrokerError, PaperBroker, RateLimiter
from nse_trader.bot.orders import OrderManager
from nse_trader.bot.riskgate import RiskGate, tightens
from nse_trader.bot.runner import Bot
from nse_trader.bot.state import BotState, kill_status, set_kill, tag_for


def setup_om(c=None, broker=None, price=1000.0, symbol="RELIANCE"):
    c = c or cfg()
    broker = broker or PaperBroker(slippage_pct=0.0)
    broker.set_price(symbol, price)
    state = BotState("paper")
    return OrderManager(broker, state, c, sleep=lambda s: None), broker, state


class RiskGateTests(TempDataTest):
    def test_size_keeps_rupee_risk_under_3000(self):
        gate = RiskGate(cfg())
        qty, _ = gate.size(eq_signal(entry=1000, stop=990), 5000)
        self.assertEqual(qty, 300)
        self.assertLessEqual(qty * 10, 3000)

    def test_one_lot_too_big_blocks(self):
        d = RiskGate(cfg()).check(opt_signal(entry=200, stop=140, target=300, lot=65, hold="intraday"),
                                  at("10:00"), BotState())
        self.assertFalse(d.ok)
        self.assertIn("no size fits", " ".join(d.reasons))

    def test_overnight_option_sized_on_gap_risk(self):
        gate = RiskGate(cfg())
        sig = opt_signal(entry=60, stop=42, target=87, lot=25)
        self.assertEqual(gate.unit_risk(sig), 30.0)  # 50% of premium, not the 18-point stop
        qty, _ = gate.size(sig, 5000)
        self.assertEqual(qty, 100)  # 4 lots x 25 x Rs 30 = Rs 3,000

    def test_daily_loss_halts_new_entries(self):
        state = BotState()
        journal.append({"at": "2026-12-21 10:00", "event": "approved", "id": "t1",
                        "order": {"symbol": "X", "side": "BUY", "qty": 1, "entry": 1, "stop": 0}}, state.journal_file)
        journal.append({"at": "2026-12-21 10:01", "event": "filled", "id": "t1", "price": 1, "qty": 1},
                       state.journal_file)
        journal.append({"at": "2026-12-21 11:00", "event": "exited", "id": "t1", "price": 0, "pnl_inr": -5000},
                       state.journal_file)
        d = RiskGate(cfg()).check(eq_signal(), at("11:30"), state)
        self.assertFalse(d.ok)
        self.assertIn("2026-12-21", BotState().halted)  # persisted across restarts

    def test_open_loss_counts_toward_the_daily_limit(self):
        d = RiskGate(cfg()).check(eq_signal(), at("11:30"), BotState(), open_pnl=-5200)
        self.assertFalse(d.ok)
        self.assertTrue(any("daily loss" in r for r in d.reasons))

    def test_new_trade_sized_to_remaining_room(self):
        gate = RiskGate(cfg())
        d = gate.check(eq_signal(entry=1000, stop=990), at("11:00"), BotState(), open_risk=3500)
        self.assertTrue(d.ok)
        self.assertLessEqual(d.risk_inr, 1500)

    def test_trade_cap(self):
        state = BotState()
        for i in range(5):
            journal.append({"at": "2026-12-21 10:0%d" % i, "event": "filled", "id": "t%d" % i, "price": 1, "qty": 1},
                           state.journal_file)
        d = RiskGate(cfg()).check(eq_signal(), at("11:00"), state)
        self.assertFalse(d.ok)
        self.assertTrue(any("5 entries" in r for r in d.reasons))

    def test_entry_windows(self):
        gate = RiskGate(cfg())
        self.assertFalse(gate.check(eq_signal(), at("09:20"), BotState()).ok)
        self.assertFalse(gate.check(eq_signal(), at("14:45"), BotState()).ok)
        self.assertTrue(gate.check(eq_signal(), at("10:00"), BotState()).ok)
        btst = opt_signal(entry=40, stop=28, target=58, lot=25)
        self.assertFalse(gate.check(btst, at("15:10"), BotState()).ok)
        self.assertTrue(gate.check(btst, at("15:20"), BotState()).ok)
        self.assertFalse(gate.check(btst, at("15:26"), BotState()).ok)

    def test_reward_risk_and_stop_side(self):
        gate = RiskGate(cfg())
        self.assertFalse(gate.check(eq_signal(target=1005), at("10:00"), BotState()).ok)
        self.assertFalse(gate.check(eq_signal(stop=1001), at("10:00"), BotState()).ok)

    def test_switched_off_kind_blocks(self):
        c = cfg()
        c["allow"]["equity_intraday"] = False
        self.assertFalse(RiskGate(c).check(eq_signal(), at("10:00"), BotState()).ok)

    def test_tightens_only(self):
        self.assertTrue(tightens("BUY", 990, 995))
        self.assertFalse(tightens("BUY", 990, 985))
        self.assertFalse(tightens("BUY", 990, 990))
        self.assertTrue(tightens("SELL", 1010, 1005))
        self.assertFalse(tightens("SELL", 1010, 1020))
        self.assertFalse(tightens("BUY", None, 1))


class OrderTests(TempDataTest):
    def test_entry_is_followed_by_slm_stop(self):
        om, broker, state = setup_om()
        pos = om.enter(eq_signal(), 300, at("10:00"))
        self.assertEqual(pos["status"], "open")
        stop = broker.orders[pos["stop_order_id"]]
        self.assertEqual((stop["order_type"], stop["side"], stop["qty"], stop["trigger"]), ("SL_M", "SELL", 300, 990.0))

    def test_option_stop_is_sl_with_limit_below_trigger(self):
        om, broker, _ = setup_om(symbol="NIFTY26D2425600CE", price=100.0)
        pos = om.enter(opt_signal(), 65, at("15:20"))
        stop = broker.orders[pos["stop_order_id"]]
        self.assertEqual(stop["order_type"], "SL")
        self.assertLess(stop["price"], stop["trigger"])

    def test_stop_failure_exits_at_market_at_once(self):
        om, broker, state = setup_om(broker=FailingStopBroker(slippage_pct=0.0))
        pos = om.enter(eq_signal(), 300, at("10:00"))
        self.assertEqual(pos["status"], "closed")
        self.assertIn("stop order could not be placed", pos["exit_reason"])
        self.assertEqual(broker.positions(), [])
        self.assertIn("stop_failed", [e["event"] for e in state.events()])

    def test_stop_and_exit_both_failing_sets_kill_switch(self):
        om, broker, state = setup_om(broker=FailingStopBroker(slippage_pct=0.0, fail_exit=True))
        pos = om.enter(eq_signal(), 300, at("10:00"))
        self.assertEqual(pos["status"], "open")
        self.assertEqual(kill_status(), "stop")
        self.assertIn("UNPROTECTED_POSITION", [e["event"] for e in state.events()])

    def test_trailing_never_widens(self):
        om, broker, _ = setup_om()
        pos = om.enter(eq_signal(), 300, at("10:00"))
        self.assertFalse(om.trail(pos, 1005.0, at("10:05")))  # under 1R: no move
        broker.set_price("RELIANCE", 1012.0)
        self.assertTrue(om.trail(pos, 1012.0, at("10:10")))
        self.assertEqual(pos["stop"], 1002.0)
        self.assertFalse(om.trail(pos, 1004.0, at("10:15")))  # price fell back: stop stays
        self.assertEqual(pos["stop"], 1002.0)
        self.assertEqual(broker.orders[pos["stop_order_id"]]["trigger"], 1002.0)
        self.assertFalse(om.set_stop(pos, 995.0, at("10:20")))
        self.assertEqual(pos["stop"], 1002.0)
        self.assertTrue(om.set_stop(pos, 1003.0, at("10:21")))

    def test_short_trailing(self):
        om, broker, _ = setup_om()
        pos = om.enter(eq_signal(side="SELL", entry=1000, stop=1010, target=985), 300, at("10:00"))
        broker.set_price("RELIANCE", 985.0)
        self.assertTrue(om.trail(pos, 985.0, at("10:10")))
        self.assertEqual(pos["stop"], 995.0)
        self.assertFalse(om.trail(pos, 999.0, at("10:15")))

    def test_stop_fill_detected(self):
        om, broker, _ = setup_om()
        pos = om.enter(eq_signal(), 300, at("10:00"))
        broker.set_price("RELIANCE", 985.0)
        pos = om.sync(pos, 985.0, at("10:05"))
        self.assertEqual(pos["status"], "closed")
        self.assertEqual(pos["exit_reason"], "stop hit")
        self.assertLess(pos["pnl_inr"], -3000 + 1)  # 300 x 15 gap plus charges

    def test_missing_stop_is_replaced(self):
        om, broker, _ = setup_om()
        pos = om.enter(eq_signal(), 300, at("10:00"))
        broker.cancel_order(pos["stop_order_id"], segment="CASH")
        first = pos["stop_order_id"]
        pos = om.sync(pos, 1001.0, at("10:05"))
        self.assertNotEqual(pos["stop_order_id"], first)
        self.assertEqual(broker.orders[pos["stop_order_id"]]["status"], "TRIGGER_PENDING")

    def test_option_stop_unfilled_exits_after_grace(self):
        om, broker, _ = setup_om(symbol="NIFTY26D2425600CE", price=100.0)
        pos = om.enter(opt_signal(), 65, at("15:20"))
        broker.set_price("NIFTY26D2425600CE", 50.0)  # gap below the SL limit price: stop cannot fill
        pos = om.sync(pos, 50.0, at("15:21"))
        self.assertEqual(pos["status"], "open")
        pos = om.sync(pos, 50.0, at("15:22"))
        self.assertEqual(pos["status"], "closed")
        self.assertIn("not filled", pos["exit_reason"])

    def test_price_through_stop_on_replace_exits(self):
        om, broker, _ = setup_om()
        pos = om.enter(eq_signal(), 300, at("10:00"))
        broker.cancel_order(pos["stop_order_id"], segment="CASH")
        broker.prices["RELIANCE"] = 980.0
        pos = om.sync(pos, 980.0, at("10:05"))
        self.assertEqual(pos["status"], "closed")

    def test_unfilled_limit_entry_is_cancelled(self):
        om, broker, state = setup_om(symbol="NIFTY26D2425600CE", price=120.0)
        self.assertIsNone(om.enter(opt_signal(), 65, at("15:20")))  # limit 101 never reached
        self.assertEqual(broker.positions(), [])
        self.assertIn("declined", [e["event"] for e in state.events()])

    def test_idempotent_entry_after_restart(self):
        om, broker, state = setup_om()
        om.enter(eq_signal(), 300, at("10:00"))
        om2 = OrderManager(broker, BotState("paper"), cfg(), sleep=lambda s: None)
        self.assertIsNone(om2.enter(eq_signal(), 300, at("10:05")))
        self.assertEqual(len([o for o in broker.orders.values() if o["order_type"] == "MARKET"]), 1)

    def test_adopts_order_found_by_tag(self):
        om, broker, state = setup_om()
        tag = tag_for("2026-12-21", "orb", "RELIANCE", "E")
        broker.place_order(symbol="RELIANCE", exchange="NSE", segment="CASH", product="MIS", side="BUY",
                           qty=300, order_type="MARKET", tag=tag)  # sent, then the process died
        pos = om.enter(eq_signal(), 300, at("10:00"))
        self.assertEqual(pos["status"], "open")
        self.assertEqual(len([o for o in broker.orders.values() if o["order_type"] == "MARKET"]), 1)

    def test_tags_are_stable_and_groww_safe(self):
        a = tag_for("2026-12-21", "orb", "SBIN", "E")
        self.assertEqual(a, tag_for("2026-12-21", "orb", "SBIN", "E"))
        self.assertNotEqual(a, tag_for("2026-12-22", "orb", "SBIN", "E"))
        self.assertTrue(a.isalnum() and len(a) == 16)


class RunnerTests(TempDataTest):
    def make_bot(self, strategies=None, prices=None):
        data = FakeData(prices=prices or {"RELIANCE": 1000.0})
        broker = PaperBroker(data, slippage_pct=0.0)
        return Bot(broker, cfg(), "paper", strategies=strategies or [], sleep=lambda s: None), broker, data

    def test_square_off_at_1510_for_intraday_only(self):
        bot, broker, data = self.make_bot(prices={"RELIANCE": 1000.0, "NIFTY26D2425600CE": 100.0})
        bot.om.enter(eq_signal(), 300, at("10:00"))
        bot.om.enter(opt_signal(), 65, at("15:20"))
        out = bot.tick(at("15:09"))
        self.assertEqual(out["exited"], [])
        out = bot.tick(at("15:21"))
        self.assertEqual([e["symbol"] for e in out["exited"]], ["RELIANCE"])
        self.assertEqual(len(bot.state.open_positions()), 1)  # the BTST option is held overnight

    def test_intraday_trade_left_from_yesterday_closes_at_the_open(self):
        bot, broker, data = self.make_bot(prices={"RELIANCE": 1000.0})
        bot.om.enter(eq_signal(), 300, at("10:00"))
        out = bot.tick(at("09:16", "2026-12-22"))
        self.assertEqual([e["symbol"] for e in out["exited"]], ["RELIANCE"])
        self.assertIn("left open", out["exited"][0]["reason"])

    def test_exit_goes_ahead_when_the_broker_forgot_the_stop(self):
        bot, broker, data = self.make_bot(prices={"RELIANCE": 1000.0})
        pos = bot.om.enter(eq_signal(), 300, at("10:00"))
        pos["stop_order_id"] = "lost-after-restart"
        bot.state.put(pos)
        out = bot.tick(at("15:11"))
        self.assertEqual([e["symbol"] for e in out["exited"]], ["RELIANCE"])

    def test_btst_morning_target_and_time_exit(self):
        bot, broker, data = self.make_bot(prices={"NIFTY26D2425600CE": 100.0})
        bot.om.enter(opt_signal(), 65, at("15:20"))
        data.prices["NIFTY26D2425600CE"] = 120.0
        self.assertEqual(bot.tick(at("09:20", "2026-12-22"))["exited"], [])
        data.prices["NIFTY26D2425600CE"] = 150.0
        out = bot.tick(at("09:25", "2026-12-22"))
        self.assertIn("target", out["exited"][0]["reason"])

    def test_btst_time_exit_at_0945(self):
        bot, broker, data = self.make_bot(prices={"NIFTY26D2425600CE": 100.0})
        bot.om.enter(opt_signal(), 65, at("15:20"))
        data.prices["NIFTY26D2425600CE"] = 105.0
        out = bot.tick(at("09:46", "2026-12-22"))
        self.assertIn("time exit", out["exited"][0]["reason"])

    def test_overnight_stop_replaced_next_morning(self):
        bot, broker, data = self.make_bot(prices={"NIFTY26D2425600CE": 100.0})
        pos = bot.om.enter(opt_signal(), 65, at("15:20"))
        old = pos["stop_order_id"]
        broker.orders[old]["status"] = "CANCELLED"  # DAY order expired at the close
        bot.tick(at("09:15", "2026-12-22"))
        new = bot.state.open_positions()[0]
        self.assertNotEqual(new["stop_order_id"], old)
        self.assertEqual(broker.orders[new["stop_order_id"]]["status"], "TRIGGER_PENDING")

    def test_kill_switch_stop_and_flatten(self):
        class Always:
            name = "always"

            def wants_scan(self, now):
                return True

            def scan(self, ctx):
                return [eq_signal(symbol="SBIN", entry=1000, stop=990, target=1020)]

        bot, broker, data = self.make_bot(strategies=[Always()], prices={"RELIANCE": 1000.0, "SBIN": 1000.0})
        bot.om.enter(eq_signal(), 300, at("10:00"))
        set_kill("stop")
        out = bot.tick(at("10:30"))
        self.assertEqual(out["entered"], [])
        self.assertIn("kill switch", out["idle"])
        set_kill("flatten")
        out = bot.tick(at("10:35"))
        self.assertEqual(bot.state.open_positions(), [])
        set_kill(None)
        self.assertIsNone(kill_status())
        out = bot.tick(at("10:40"))
        self.assertEqual([e["symbol"] for e in out["entered"]], ["SBIN"])

    def test_daily_loss_halt_from_open_loss(self):
        bot, broker, data = self.make_bot(prices={"RELIANCE": 1000.0})
        bot.om.enter(eq_signal(entry=1000, stop=900, target=1200), 60, at("10:00"))
        data.prices["RELIANCE"] = 910.0  # open loss Rs 5,400, stop not yet hit
        out = bot.tick(at("10:30"))
        self.assertIn("halted", out["idle"])
        self.assertEqual(len(bot.state.open_positions()), 1)  # existing trade keeps its stop

    def test_daily_loss_halt_is_written_to_the_log_once(self):
        bot, broker, data = self.make_bot(prices={"RELIANCE": 1000.0})
        bot.om.enter(eq_signal(entry=1000, stop=900, target=1200), 60, at("10:00"))
        data.prices["RELIANCE"] = 910.0
        with self.assertLogs(bot.log, "WARNING") as seen:
            bot.tick(at("10:30"))
            bot.tick(at("10:31"))
        self.assertEqual(len([m for m in seen.output if "daily loss limit" in m]), 1)

    def test_holiday_and_weekend_idle(self):
        bot, _, _ = self.make_bot()
        self.assertIn("weekend", bot.tick(at("10:00", "2026-12-26"))["idle"])
        bot.bot["holidays"] = ["2026-12-25"]
        self.assertIn("holiday", bot.tick(at("10:00", "2026-12-25"))["idle"])
        self.assertEqual(bot.tick(at("08:00"))["idle"], "market closed")

    def test_reconcile_closes_positions_flat_at_broker(self):
        bot, broker, data = self.make_bot()
        pos = bot.om.enter(eq_signal(), 300, at("10:00"))
        fresh = PaperBroker(FakeData(prices={"RELIANCE": 1001.0}), slippage_pct=0.0)
        fresh.set_price("TCS", 3000.0)
        fresh.place_order(symbol="TCS", exchange="NSE", segment="CASH", product="MIS", side="BUY", qty=1,
                          order_type="MARKET", tag="MANUAL0001")
        bot2 = Bot(fresh, cfg(), "paper", strategies=[], sleep=lambda s: None)
        report = bot2.reconcile(at("10:30"))
        self.assertEqual(report["closed_outside"], ["RELIANCE"])
        self.assertEqual(report["unmanaged"], ["TCS"])
        self.assertEqual(bot2.state.positions[pos["tag"]]["status"], "closed")

    def test_status_and_flatten(self):
        bot, broker, data = self.make_bot()
        bot.om.enter(eq_signal(), 300, at("10:00"))
        st = bot.status(at("10:05"))
        self.assertEqual(st["entries_today"], 1)
        self.assertEqual(len(st["open_positions"]), 1)
        done = bot.flatten(at("10:06"))
        self.assertEqual(done[0]["status"], "closed")


class LoopTests(TempDataTest):
    def test_run_loops_until_close_and_survives_tick_errors(self):
        from datetime import timedelta
        clock = [at("09:13")]

        def sleep(s):
            clock[0] += timedelta(seconds=max(s, 1))

        class Boom:
            name = "boom"

            def wants_scan(self, now):
                return True

            def scan(self, ctx):
                raise RuntimeError("unexpected")

        broker = PaperBroker(FakeData(), slippage_pct=0.0)
        bot = Bot(broker, cfg(poll_seconds=3600), "paper", strategies=[Boom()], clock=lambda: clock[0], sleep=sleep)
        self.assertEqual(bot.run(), "market closed")
        self.assertIn("tick_error", [e["event"] for e in bot.state.events()])
        self.assertIn("not a trading day", Bot(broker, cfg(), "paper", strategies=[],
                                               clock=lambda: at("10:00", "2026-12-27")).run())

    def test_crude_filter_rejects_in_runner(self):
        class Short:
            name = "short"

            def wants_scan(self, now):
                return True

            def scan(self, ctx):
                return [eq_signal(symbol="INDIGO", side="SELL", entry=1000, stop=1010, target=980)]

        data = FakeData(prices={"INDIGO": 1000.0}, crude=-2.5)
        c = cfg()
        c["bot"]["crude"]["trading_symbol"] = "CRUDEOIL26JANFUT"
        bot = Bot(PaperBroker(data, slippage_pct=0.0), c, "paper", strategies=[Short()], sleep=lambda s: None)
        out = bot.tick(at("10:30"))
        self.assertEqual(out["entered"], [])
        self.assertIn("crude", out["skipped"][0]["why"])


class SecretTests(TempDataTest):
    SECRET = "sk-test-DO-NOT-LEAK-1234567890"

    def test_no_secret_in_logs_or_journal(self):
        env = {"GROWW_API_KEY": self.SECRET, "GROWW_TOTP_SECRET": "JBSWY3DPEHPK3PXP"}
        c = creds_mod.Credentials(env)
        self.assertNotIn(self.SECRET, repr(c))
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        log = creds_mod.get_logger()
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        try:
            log.error("broker said: bad token %s", self.SECRET)
        finally:
            log.removeHandler(handler)
        self.assertNotIn(self.SECRET, stream.getvalue())
        self.assertIn("***", stream.getvalue())
        state = BotState()
        state.log("2026-12-21 10:00:00", "tick_error", error="Authorization: Bearer %s" % self.SECRET)
        raw = Path(os.environ["NSE_TRADER_DATA"], state.journal_file).read_text()
        self.assertNotIn(self.SECRET, raw)

    def test_dotenv_loads_without_overriding(self):
        path = Path(self.tmp.name) / ".env"
        path.write_text("# comment\nGROWW_TEST_A='one'\nexport GROWW_TEST_B=two\nGROWW_TEST_C=three\nnonsense\n")
        os.environ["GROWW_TEST_C"] = "kept"
        try:
            creds_mod.load_dotenv([path])
            self.assertEqual(os.environ["GROWW_TEST_A"], "one")
            self.assertEqual(os.environ["GROWW_TEST_B"], "two")
            self.assertEqual(os.environ["GROWW_TEST_C"], "kept")
        finally:
            for k in ("GROWW_TEST_A", "GROWW_TEST_B", "GROWW_TEST_C"):
                os.environ.pop(k, None)

    def test_totp_matches_rfc6238_vector(self):
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # base32 of "12345678901234567890"
        self.assertEqual(creds_mod.totp(secret, at=59, digits=8), "94287082")
        self.assertEqual(creds_mod.totp(secret, at=1111111109, digits=8), "07081804")

    def test_credential_methods(self):
        C = creds_mod.Credentials
        self.assertEqual(C({"GROWW_ACCESS_TOKEN": "abcd1234"}).method, "access_token")
        self.assertEqual(C({"GROWW_API_KEY": "k" * 8, "GROWW_TOTP_SECRET": "s" * 8}).method, "totp")
        self.assertEqual(C({"GROWW_API_KEY": "k" * 8, "GROWW_API_SECRET": "s" * 8}).method, "api_secret")
        self.assertFalse(C({}).present)

    def test_env_files_are_gitignored(self):
        root = Path(__file__).resolve().parents[2]
        ignore = (root / ".gitignore").read_text().splitlines()
        self.assertIn(".env", [line.strip() for line in ignore])


class RateLimitTests(unittest.TestCase):
    def test_limits_orders_per_second(self):
        clock = [0.0]
        slept = []

        def sleep(s):
            slept.append(s)
            clock[0] += s

        rl = RateLimiter(2, clock=lambda: clock[0], sleep=sleep)
        for _ in range(5):
            rl.wait()
        self.assertGreaterEqual(clock[0], 2.0)
        self.assertTrue(slept)


class PaperBrokerTests(TempDataTest):
    def test_fills_slippage_charges_and_persistence(self):
        b = PaperBroker(slippage_pct=0.1, state_file="bot/paper/broker.json")
        b.set_price("SBIN", 800.0)
        r = b.place_order(symbol="SBIN", exchange="NSE", segment="CASH", product="MIS", side="BUY", qty=10,
                          order_type="MARKET", tag="T1AAAAAAAA")
        self.assertEqual(b.order_status(r["order_id"], segment="CASH")["avg_price"], 800.8)
        self.assertGreater(b.charges_inr, 0)
        with self.assertRaises(BrokerError):
            b.place_order(symbol="SBIN", exchange="NSE", segment="CASH", product="MIS", side="BUY", qty=10,
                          order_type="MARKET", tag="T1AAAAAAAA")
        b2 = PaperBroker(state_file="bot/paper/broker.json")
        self.assertEqual(b2.positions()[0]["net_qty"], 10)
        self.assertEqual(b2.order_by_tag("T1AAAAAAAA", segment="CASH")["status"], COMPLETE)

    def test_limit_and_stop_orders(self):
        b = PaperBroker(slippage_pct=0.0)
        b.set_price("SBIN", 800.0)
        lim = b.place_order(symbol="SBIN", exchange="NSE", segment="CASH", product="MIS", side="BUY", qty=1,
                            order_type="LIMIT", price=790.0, tag="L1")
        self.assertEqual(b.order_status(lim["order_id"], segment="CASH")["status"], "OPEN")
        b.set_price("SBIN", 789.0)
        self.assertEqual(b.order_status(lim["order_id"], segment="CASH")["status"], COMPLETE)
        st = b.place_order(symbol="SBIN", exchange="NSE", segment="CASH", product="MIS", side="SELL", qty=1,
                           order_type="SL_M", trigger=780.0, tag="S1")
        b.set_price("SBIN", 779.0)
        self.assertEqual(b.order_status(st["order_id"], segment="CASH")["status"], COMPLETE)
        self.assertEqual(b.positions(), [])
        self.assertAlmostEqual(b.realised_inr, -10.0)
        for bad in ({"order_type": "SL_M"}, {"order_type": "LIMIT"}, {"order_type": "MARKET", "qty": 0}):
            kw = dict(symbol="SBIN", exchange="NSE", segment="CASH", product="MIS", side="BUY", qty=1, tag=str(bad))
            kw.update(bad)
            with self.assertRaises(BrokerError):
                b.place_order(**kw)
        with self.assertRaises(BrokerError):
            b.cancel_order(st["order_id"], segment="CASH")
        with self.assertRaises(BrokerError):
            b.order_status("nope", segment="CASH")


if __name__ == "__main__":
    unittest.main()
