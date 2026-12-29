"""Bot strategies, crude filter, backtest, Groww adapter (fake client) and CLI gates."""

import io
import json
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from bot_helpers import HERE, FakeData, TempDataTest, at, bars_from, cfg, daily_from, eq_signal

from nse_trader import config as config_mod
from nse_trader.bot import charges
from nse_trader.bot.backtest import FileData, backtest_btst, backtest_orb, fetch_history, report
from nse_trader.bot.broker import COMPLETE, REJECTED, BrokerError, PaperBroker
from nse_trader.bot.cli import confirm_live, live_problems, make_broker
from nse_trader.bot.context import MarketContext
from nse_trader.bot.creds import Credentials
from nse_trader.bot.groww_broker import GrowwBroker, connect_client, normalise_status, rows_to_bars
from nse_trader.bot.runner import Bot
from nse_trader.bot.state import BotState, kill_status
from nse_trader.bot.strategies import REGISTRY, build
from nse_trader.bot.strategies.btst import BTSTOptions, evaluate
from nse_trader.bot.strategies.crude import allows, bias_for
from nse_trader.bot.strategies.orb import OpeningRangeBreakout
from nse_trader.candles import parse_bars
from nse_trader.cli import main as cli_main

RELIANCE = json.loads((HERE / "fixtures" / "reliance-2026-12-21-5m.json").read_text())
UP_DAY = [100 + i * 0.5 for i in range(73)]          # 09:15 .. 15:15, closes at the high
DOWN_DAY = [100 - i * 0.5 for i in range(73)]
RISING = [80 + i * 0.4 for i in range(50)]
FALLING = [120 - i * 0.4 for i in range(50)]
HIGH_FALLING = [220 - i * 0.4 for i in range(50)]   # daily trend far above today's close


class CrudeTests(unittest.TestCase):
    CFG = cfg()["bot"]["crude"]

    def test_bias(self):
        self.assertEqual(bias_for("INDIGO", -1.5, self.CFG), "long")
        self.assertEqual(bias_for("ONGC", -1.5, self.CFG), "short")
        self.assertEqual(bias_for("INDIGO", 1.5, self.CFG), "short")
        self.assertEqual(bias_for("OIL", 1.5, self.CFG), "long")
        self.assertIsNone(bias_for("INDIGO", 0.4, self.CFG))
        self.assertIsNone(bias_for("TCS", -3, self.CFG))
        self.assertIsNone(bias_for("INDIGO", None, self.CFG))

    def test_filter_blocks_only_trades_that_fight_crude(self):
        long_indigo = eq_signal(symbol="INDIGO")
        short_indigo = eq_signal(symbol="INDIGO", side="SELL", stop=1010, target=985)
        self.assertTrue(allows(long_indigo, -2.0, self.CFG)[0])
        self.assertFalse(allows(short_indigo, -2.0, self.CFG)[0])
        self.assertTrue(allows(short_indigo, 0.2, self.CFG)[0])
        self.assertTrue(allows(eq_signal(symbol="TCS", side="SELL", stop=1010, target=985), -2.0, self.CFG)[0])


class BTSTTests(TempDataTest):
    B = cfg()["bot"]["btst"]

    def test_call_setup_on_strong_close(self):
        setup, why = evaluate("SBIN", bars_from("2026-12-21", UP_DAY), daily_from("2026-12-21", RISING), self.B)
        self.assertEqual(setup["option_type"], "CE")
        self.assertIn("above EMA20", why)

    def test_put_setup_on_weak_close(self):
        setup, _ = evaluate("SBIN", bars_from("2026-12-21", DOWN_DAY), daily_from("2026-12-21", FALLING), self.B)
        self.assertEqual(setup["option_type"], "PE")

    def test_no_setup_against_daily_trend_or_midrange(self):
        self.assertIsNone(evaluate("SBIN", bars_from("2026-12-21", UP_DAY), daily_from("2026-12-21", HIGH_FALLING), self.B)[0])
        flat = [100 + (i % 2) for i in range(73)]
        self.assertIsNone(evaluate("SBIN", bars_from("2026-12-21", flat), daily_from("2026-12-21", RISING), self.B)[0])
        self.assertIsNone(evaluate("SBIN", bars_from("2026-12-21", UP_DAY[:5]), [], self.B)[0])
        self.assertIsNone(evaluate("SBIN", bars_from("2026-12-21", UP_DAY), daily_from("2026-12-21", RISING[:5]),
                                   self.B)[0])

    def test_scan_and_liquidity(self):
        contract = {"symbol": "SBIN26D29800CE", "strike": 800, "expiry": "2026-12-29", "option_type": "CE",
                    "ltp": 20.0, "oi": 900000, "volume": 80000, "lot_size": 750}
        data = FakeData(intraday={"SBIN": bars_from("2026-12-21", UP_DAY)},
                        daily={"SBIN": daily_from("2026-12-21", RISING)}, contracts={("SBIN", "CE"): contract})
        c = cfg(btst_watchlist=["SBIN"])
        strat = BTSTOptions(c)
        self.assertFalse(strat.wants_scan(at("14:50")))
        self.assertEqual(strat.scan(MarketContext(PaperBroker(data), c, at("15:05"))), [])
        self.assertTrue(strat.candidates)
        sigs = strat.scan(MarketContext(PaperBroker(data), c, at("15:20")))
        self.assertEqual(len(sigs), 1)
        s = sigs[0]
        self.assertEqual((s.kind, s.product, s.hold, s.lot_size), ("OPT", "NRML", "overnight", 750))
        self.assertAlmostEqual(s.stop, 14.0)
        self.assertAlmostEqual(s.target, 29.0)
        contract.update(oi=10)
        self.assertEqual(BTSTOptions(c).scan(MarketContext(PaperBroker(data), c, at("15:20"))), [])

    def test_full_btst_day_in_runner(self):
        contract = {"symbol": "SBIN26D29800CE", "strike": 800, "expiry": "2026-12-29", "option_type": "CE",
                    "ltp": 20.0, "oi": 900000, "volume": 80000, "lot_size": 100}
        data = FakeData(intraday={"SBIN": bars_from("2026-12-21", UP_DAY)}, daily={"SBIN": daily_from("2026-12-21", RISING)},
                        contracts={("SBIN", "CE"): contract}, prices={"SBIN26D29800CE": 20.0})
        c = cfg(btst_watchlist=["SBIN"], strategies=["btst"])
        bot = Bot(PaperBroker(data, slippage_pct=0.0), c, "paper", sleep=lambda s: None)
        out = bot.tick(at("15:20"))
        self.assertEqual(len(out["entered"]), 1)
        self.assertEqual(out["entered"][0]["qty"], 300)  # Rs 10 overnight risk (50%) x 100 = Rs 1,000 a lot: 3 lots
        data.prices["SBIN26D29800CE"] = 30.0
        out = bot.tick(at("09:20", "2026-12-22"))
        self.assertIn("target", out["exited"][0]["reason"])
        self.assertGreater(out["exited"][0]["pnl_inr"], 0)


class ORBTests(TempDataTest):
    def test_short_break_on_real_reliance_candles(self):
        strat = OpeningRangeBreakout(cfg())
        sig, _ = strat.evaluate("RELIANCE", parse_bars(RELIANCE), at("10:00"))
        self.assertEqual((sig.side, sig.kind), ("SELL", "EQ"))
        self.assertGreater(sig.stop, sig.entry)
        stale, why = strat.evaluate("RELIANCE", parse_bars(RELIANCE), at("10:45"))
        self.assertIsNone(stale)
        self.assertIn("stale", why)

    def test_scan_skips_indices_and_data_errors(self):
        c = cfg(orb_watchlist=["NIFTY", "MISSING", "RELIANCE"])
        data = FakeData(intraday={"RELIANCE": parse_bars(RELIANCE)}, prices={"RELIANCE": 1237.0})
        strat = OpeningRangeBreakout(c)
        sigs = strat.scan(MarketContext(PaperBroker(data), c, at("10:00")))
        self.assertEqual([s.symbol for s in sigs], ["RELIANCE"])
        self.assertTrue(any("index" in n for n in strat.notes))
        self.assertTrue(any("data error" in n for n in strat.notes))

    def test_registry(self):
        self.assertEqual(sorted(REGISTRY), ["btst", "gap", "orb"])
        self.assertEqual([s.name for s in build(cfg())], ["orb", "btst"])
        with self.assertRaises(ValueError):
            build(cfg(), ["nope"])


class BacktestTests(TempDataTest):
    def test_orb_backtest_on_fixture(self):
        trades = backtest_orb(cfg(), {"RELIANCE": parse_bars(RELIANCE)})
        self.assertEqual(len(trades), 1)
        r = report(trades)
        self.assertEqual(r["trades"], 1)
        self.assertIn("not a forecast", r["note"])
        self.assertEqual(round(r["gross_pnl_inr"] - r["charges_inr"], 2), r["net_pnl_inr"])

    def test_btst_backtest_and_daily_limits(self):
        days = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"]
        bars = []
        for d in days:
            bars += bars_from(d, UP_DAY)
        daily = daily_from("2026-12-14", RISING) + [b for b in []]
        c = cfg()
        trades = backtest_btst(c, {"SBIN": (bars, daily)}, atm_premium_pct=2.0, lot_sizes={"SBIN": 10})
        self.assertGreaterEqual(len(trades), 1)
        self.assertTrue(all(t["option"] == "CE" for t in trades))
        r = report(trades)
        self.assertGreaterEqual(r["max_drawdown_inr"], 0)
        c["bot"]["max_trades_per_day"] = 1
        self.assertLessEqual(len(backtest_btst(c, {"A": (bars, daily), "B": (bars, daily)}, 2.0)), len(days))

    def test_report_empty(self):
        self.assertEqual(report([])["trades"], 0)

    def test_file_data_and_fetch_history(self):
        folder = Path(self.tmp.name) / "candles"
        folder.mkdir()
        (folder / "RELIANCE-5m.json").write_text(json.dumps(RELIANCE))
        (folder / "RELIANCE-1d.json").write_text(json.dumps({"candles": [[1797724800, 1, 2, 0.5, 1.5, 100]]}))
        fd = FileData(folder)
        intraday, daily = fetch_history(fd, "RELIANCE", 10, at("15:30"))
        self.assertEqual(len(intraday), 11)  # the 15:35 closing-auction row is after `now`
        self.assertEqual(len(daily), 1)
        fd.now = at("09:30")
        self.assertEqual(fd.ltp([("NSE", "CASH", "RELIANCE"), ("NSE", "CASH", "NOPE")]), {"RELIANCE": 1238.7})  # close of the 09:25 bar
        for fn in (lambda: fd.day_change_pct("MCX", "COMMODITY", "X"), lambda: fd.option_contract("X", "CE", 1, None),
                   lambda: fd.candles("NSE", "CASH", "NOPE", at("09:15"), at("10:00"), 5)):
            with self.assertRaises(BrokerError):
                fn()


class FakeGroww:
    """Stands in for growwapi.GrowwAPI: records calls, returns Groww-shaped payloads."""

    def __init__(self):
        self.calls = []
        self.fail = None

    def _rec(self, name, kw):
        self.calls.append((name, kw))
        if self.fail == name:
            raise RuntimeError("401 token abcdef-SECRET-123 expired")

    def place_order(self, **kw):
        self._rec("place_order", kw)
        return {"groww_order_id": "GW1", "order_status": "OPEN", "order_reference_id": kw["order_reference_id"]}

    def modify_order(self, **kw):
        self._rec("modify_order", kw)
        return {"order_status": "TRIGGER_PENDING"}

    def cancel_order(self, **kw):
        self._rec("cancel_order", kw)
        return {"order_status": "CANCELLED"}

    def get_order_status(self, **kw):
        self._rec("get_order_status", kw)
        return {"groww_order_id": kw["groww_order_id"], "order_status": "EXECUTED", "filled_quantity": 75}

    def get_order_detail(self, **kw):
        self._rec("get_order_detail", kw)
        return {"average_fill_price": 101.5}

    def get_order_status_by_reference(self, **kw):
        self._rec("get_order_status_by_reference", kw)
        if kw["order_reference_id"] == "MISSING":
            raise type("GrowwAPINotFoundException", (Exception,), {})("not found")
        return {"groww_order_id": "GW9", "order_status": "TRIGGER_PENDING", "filled_quantity": 0}

    def get_order_list(self, **kw):
        self._rec("get_order_list", kw)
        return {"order_list": [{"groww_order_id": "GW2", "order_status": "TRIGGER_PENDING",
                                "trading_symbol": "SBIN", "order_reference_id": "NTX"},
                               {"groww_order_id": "GW3", "order_status": "EXECUTED"}]}

    def get_positions_for_user(self, **kw):
        self._rec("get_positions_for_user", kw)
        return {"positions": [{"trading_symbol": "SBIN", "quantity": 10, "net_price": 800, "product": "MIS"},
                              {"trading_symbol": "TCS", "quantity": 0}]} if kw["segment"] == "CASH" else {}

    def get_ltp(self, **kw):
        self._rec("get_ltp", kw)
        return {k: 100.0 for k in kw["exchange_trading_symbols"]}

    def get_historical_candles(self, **kw):
        self._rec("get_historical_candles", kw)
        return {"candles": [["2026-12-21T09:15:00", 1, 2, 0.5, 1.5, 10, 0], ["2026-12-21T09:20:00", 1.5, 2, 1, 1.8, 5]]}

    def get_quote(self, **kw):
        self._rec("get_quote", kw)
        return {"last_price": 99.0, "ohlc": {"close": 100.0}}

    def get_expiries(self, **kw):
        self._rec("get_expiries", kw)
        return {"expiries": ["2026-12-21", "2026-12-24", "2026-12-31"]}

    def get_option_chain(self, **kw):
        self._rec("get_option_chain", kw)
        return {"strikes": {"25500": {"CE": {"trading_symbol": "NIFTY26D2425500CE", "ltp": 120, "open_interest": 1e6,
                                             "volume": 5e5}},
                            "25600": {"CE": {"trading_symbol": "NIFTY26D2425600CE", "ltp": 80, "open_interest": 2e6,
                                             "volume": 9e5}}}}

    def get_instrument_by_exchange_and_trading_symbol(self, exchange, symbol):
        self._rec("instrument", {"symbol": symbol})
        return {"lot_size": 65}

    def get_available_margin_details(self, **kw):
        self._rec("margin", kw)
        return {"clear_cash": 5000, "fno_margin_details": {"option_buy_balance_available": 150000}}


class GrowwAdapterTests(unittest.TestCase):
    def setUp(self):
        self.c = FakeGroww()
        self.b = GrowwBroker(self.c, max_orders_per_sec=5)

    def test_place_order_maps_to_sdk_arguments(self):
        r = self.b.place_order(symbol="SBIN", exchange="NSE", segment="CASH", product="MIS", side="SELL", qty=10,
                               order_type="SL_M", trigger=790.0, tag="NTABC")
        name, kw = self.c.calls[-1]
        self.assertEqual(name, "place_order")
        self.assertEqual((kw["validity"], kw["order_type"], kw["transaction_type"], kw["trigger_price"],
                          kw["order_reference_id"], kw["quantity"]), ("DAY", "SL_M", "SELL", 790.0, "NTABC", 10))
        self.assertEqual(r, {"order_id": "GW1", "status": "OPEN"})

    def test_status_lookup_modify_cancel(self):
        st = self.b.order_status("GW1", segment="FNO")
        self.assertEqual((st["status"], st["filled_qty"], st["avg_price"]), (COMPLETE, 75, 101.5))
        self.assertIsNone(self.b.order_by_tag("MISSING", segment="FNO"))
        self.assertEqual(self.b.order_by_tag("NTX", segment="FNO")["order_id"], "GW9")
        self.assertEqual(self.b.modify_order("GW1", segment="CASH", order_type="SL_M", qty=1, trigger=1)["status"],
                         "TRIGGER_PENDING")
        self.assertEqual(self.b.cancel_order("GW1", segment="CASH")["status"], "CANCELLED")
        self.assertEqual(normalise_status("FAILED"), REJECTED)
        self.assertEqual(normalise_status("ACKED"), "OPEN")

    def test_positions_orders_ltp_candles_quote_margin(self):
        self.assertEqual(self.b.positions()[0]["net_qty"], 10)
        self.assertEqual([o["order_id"] for o in self.b.open_orders()], ["GW2", "GW2"])
        self.assertEqual(self.b.ltp([("NSE", "CASH", "SBIN"), ("NSE", "FNO", "X")]), {"SBIN": 100.0, "X": 100.0})
        bars = self.b.candles("NSE", "CASH", "SBIN", at("09:15"), at("10:00"), 5)
        self.assertEqual(len(bars), 2)
        self.assertEqual(self.c.calls[-1][1]["groww_symbol"], "NSE-SBIN")
        self.assertAlmostEqual(self.b.day_change_pct("MCX", "COMMODITY", "CRUDEOIL"), -1.0)
        self.assertEqual(self.b.available_margin(), 150000.0)

    def _limited(self, failures, message="Rate limit has breached for your request. Please try again later."):
        """Candle calls fail `failures` times first. Returns (waits taken, names of SDK calls made)."""
        waits, made, left = [], [], [failures]
        real = self.c.get_historical_candles

        def flaky(**kw):
            made.append("candles")
            if left[0] > 0:
                left[0] -= 1
                raise RuntimeError(message)
            return real(**kw)

        def old_api(**kw):
            made.append("old")
            raise RuntimeError(message)

        self.c.get_historical_candles, self.c.get_historical_candle_data = flaky, old_api
        self.b.sleep = waits.append
        return waits, made

    def test_candles_wait_and_retry_when_groww_rate_limits(self):
        waits, made = self._limited(2)
        self.assertEqual(len(self.b.candles("NSE", "CASH", "SBIN", at("09:15"), at("10:00"), 5)), 2)
        self.assertEqual(waits, [1, 3])
        self.assertEqual(made, ["candles"] * 3)  # never doubles the load through the old API

    def test_candles_give_up_when_the_rate_limit_stays(self):
        waits, _ = self._limited(99)
        with self.assertRaisesRegex(BrokerError, "Rate limit"):
            self.b.candles("NSE", "CASH", "SBIN", at("09:15"), at("10:00"), 5)
        self.assertEqual(waits, [1, 3])

    def test_candles_do_not_wait_on_other_errors(self):
        waits, made = self._limited(99, "Access forbidden")
        with self.assertRaisesRegex(BrokerError, "Access forbidden"):
            self.b.candles("NSE", "CASH", "SBIN", at("09:15"), at("10:00"), 5)
        self.assertEqual((waits, made), ([], ["candles", "old"]))

    def test_option_contract_picks_atm_next_expiry(self):
        c = self.b.option_contract("NIFTY", "CE", 25580, at("15:10"))
        self.assertEqual((c["symbol"], c["expiry"], c["lot_size"]), ("NIFTY26D2425600CE", "2026-12-24", 65))

    def test_errors_are_redacted(self):
        from nse_trader.bot.creds import register_secret
        register_secret("abcdef-SECRET-123")
        self.c.fail = "place_order"
        with self.assertRaises(BrokerError) as ctx:
            self.b.place_order(symbol="SBIN", exchange="NSE", segment="CASH", product="MIS", side="BUY", qty=1,
                               order_type="MARKET", tag="NT1")
        self.assertNotIn("abcdef-SECRET-123", str(ctx.exception))

    def test_epoch_candle_rows(self):
        bars = rows_to_bars({"candles": [[1766288700, 1, 2, 0.5, 1.5, 10]]})
        self.assertEqual(bars[0].start.strftime("%H:%M"), "09:15")

    def test_rows_to_bars_fills_missing_open_and_skips_empty_rows(self):
        bars = rows_to_bars({"candles": [["2026-12-14T00:00:00", None, 1294.1, 1277.0, 1283.7, 8438357, None],
                                         ["2026-12-15T00:00:00", None, 1289.5, 1270.6, 1271.0, 15797658, None],
                                         ["2026-12-16T00:00:00", None, None, None, None, None, None]]})
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[0].open, 1283.7)  # first row: falls back to its own close
        self.assertEqual(bars[1].open, 1283.7)  # later rows: the previous close

    def test_connect_without_credentials_or_sdk(self):
        with self.assertRaises(BrokerError):
            connect_client(Credentials({}))


class CliTests(TempDataTest):
    def run_cli(self, *argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli_main(list(argv))
        return buf.getvalue()

    def test_live_needs_all_three_gates(self):
        class A:
            live = False
            action = "run"
        problems = live_problems(A(), cfg(), Credentials({}))
        self.assertEqual(len(problems), 3)
        A.live = True
        c = cfg(live_enabled=True)
        self.assertEqual(live_problems(A(), c, Credentials({"GROWW_ACCESS_TOKEN": "tok12345"})), [])
        for k in ("GROWW_ACCESS_TOKEN", "GROWW_API_KEY", "GROWW_TOTP_SECRET", "GROWW_API_SECRET"):
            os.environ.pop(k, None)
        with self.assertRaises(SystemExit) as ctx:
            self.run_cli("bot", "run", "--live", "--now", "2026-12-21 10:00")
        self.assertIn("live_enabled is false", str(ctx.exception))

    def test_daily_confirmation_phrase(self):
        state = BotState("live")
        lines = []
        self.assertFalse(confirm_live(state, cfg(), at("09:00"), ask=lambda p: "yes", out=lines.append))
        self.assertTrue(any("Rs 3000" in line for line in lines))
        self.assertTrue(confirm_live(state, cfg(), at("09:00"), ask=lambda p: "LIVE 2026-12-21", out=lines.append))
        self.assertTrue(confirm_live(BotState("live"), cfg(), at("09:30"), ask=lambda p: "", out=lines.append))
        self.assertTrue(confirm_live(BotState("live"), cfg(), at("09:00", "2026-12-22"), yes_live=True,
                                     out=lines.append))

    def test_kill_status_and_paper_needs_prices(self):
        self.assertIn("kill switch stop", self.run_cli("bot", "kill"))
        self.assertEqual(kill_status(), "stop")
        self.assertIn("flatten", self.run_cli("bot", "kill", "--flatten"))
        self.run_cli("bot", "kill", "--off")
        self.assertIsNone(kill_status())
        out = json.loads(self.run_cli("bot", "status", "--now", "2026-12-21 10:00"))
        self.assertEqual(out["max_trades_per_day"], 5)
        for k in ("GROWW_ACCESS_TOKEN", "GROWW_API_KEY"):
            os.environ.pop(k, None)
        with self.assertRaises(SystemExit):
            self.run_cli("bot", "run", "--once", "--now", "2026-12-21 10:00")

    def test_paper_run_once_and_backtest_from_files(self):
        folder = Path(self.tmp.name) / "candles"
        folder.mkdir()
        (folder / "RELIANCE-5m.json").write_text(json.dumps(RELIANCE))
        self.run_cli("config", "set", "bot.strategies", '["orb"]')
        self.run_cli("config", "set", "bot.orb_watchlist", '["RELIANCE"]')
        out = self.run_cli("bot", "run", "--once", "--data-dir", str(folder), "--now", "2026-12-21 10:00")
        self.assertIn("PAPER", out)
        self.assertIn('"RELIANCE"', out)
        bt = json.loads(self.run_cli("bot", "backtest", "--strategy", "orb", "--days", "5", "--data-dir", str(folder),
                                     "--now", "2026-12-21 15:30", "--trades"))
        self.assertEqual(bt["trades"], 1)
        self.assertIn("trade_list", bt)

    def test_make_broker_paper_with_files(self):
        class A:
            live = False
            action = "run"
            data_dir = self.tmp.name
            now = "2026-12-21 10:00"
        broker, mode = make_broker(A(), cfg())
        self.assertEqual((mode, broker.name), ("paper", "paper"))


class MiscTests(unittest.TestCase):
    def test_charges_are_plausible(self):
        opt = charges.round_trip("OPT", "BUY", 100, 120, 75)
        self.assertTrue(40 < opt < 80, opt)
        self.assertLess(charges.order_charges("EQ", "BUY", 100, 1), 1)  # 0.1% cap on tiny equity orders
        self.assertEqual(charges.order_charges("FUT", "SELL", 0, 0), 0.0)

    def test_config_deep_merge_and_validation(self):
        c = config_mod.merged({"bot": {"btst": {"target_pct": 60}}})
        self.assertEqual(c["bot"]["btst"]["target_pct"], 60)
        self.assertEqual(c["bot"]["btst"]["exit_by"], "09:45")
        self.assertEqual(config_mod.validate(c), [])
        bad = config_mod.merged({"bot": {"max_orders_per_sec": 20, "max_daily_loss_inr": 100}})
        self.assertEqual(len(config_mod.validate(bad)), 2)
        self.assertFalse(config_mod.DEFAULTS["bot"]["live_enabled"])


if __name__ == "__main__":
    unittest.main()
