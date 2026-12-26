"""Offline tests for nse_trader, on real Groww candles from 21 Dec 2026.

Run from the repo root:  python3 -m unittest discover -s nse-trader/tests -v
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from nse_trader import config as config_mod  # noqa: E402
from nse_trader import journal  # noqa: E402
from nse_trader.candles import opening_range, parse_bars, session_bars, vwap  # noqa: E402
from nse_trader.monitor import status  # noqa: E402
from nse_trader.options import pick_strike, strike_step  # noqa: E402
from nse_trader.plan import make_order, make_plan, round_tick  # noqa: E402
from nse_trader.risk import BLOCK, PASS, check as risk_check  # noqa: E402
from nse_trader.signals import LONG, SHORT, check as signal_check  # noqa: E402
from nse_trader.clock import parse_ist  # noqa: E402
from nse_trader.candles import interval_minutes  # noqa: E402
from nse_trader.tickets import is_yes, read_reply, render  # noqa: E402

NIFTY = json.loads((HERE / "fixtures" / "nifty-2026-12-21-5m.json").read_text())
RELIANCE = json.loads((HERE / "fixtures" / "reliance-2026-12-21-5m.json").read_text())
CFG = config_mod.merged({})
DAY = "2026-12-21"


def at(hhmm, day=DAY):
    return datetime.strptime("%s %s" % (day, hhmm), "%Y-%m-%d %H:%M")


def session(margin=156160.35, cash=1000.0, trading=True):
    return {"date": DAY, "trading_day": trading, "available_margin_inr": margin, "clear_cash_inr": cash}


def nifty_short_signal():
    return signal_check(parse_bars(NIFTY), "NIFTY", at("10:12"), CFG).to_dict()


def opt_order(stop="price:25610", premium=95.0, delta=0.48, expiry="2026-12-22", cfg=CFG, now=None):
    plan = make_plan(nifty_short_signal(), cfg, "OPT", 1.5, stop, symbol="NIFTY26D2225600PE",
                     premium=premium, delta=delta, lot_size=65, expiry=expiry, option_type="PE",
                     strike=25600, now=now or at("10:12"))
    return make_order(plan, cfg, available_margin=156160.35)


class CandleTests(unittest.TestCase):
    def test_parses_groww_output_and_drops_closing_session(self):
        bars = parse_bars(NIFTY)
        self.assertEqual(len(bars), 19)
        todays = session_bars(bars, at("10:00").date())
        self.assertEqual(todays[-1].start.strftime("%H:%M"), "15:25")
        self.assertEqual(bars[0].volume, 0.0)  # index candles carry volume null

    def test_accepts_bare_list_and_inner_result(self):
        self.assertEqual(len(parse_bars(NIFTY["result"])), 19)
        self.assertEqual(len(parse_bars(NIFTY["result"]["candles"])), 19)

    def test_rejects_rows_without_prices(self):
        with self.assertRaises(ValueError):
            parse_bars([{"timestamp": "2026-12-21T09:15:00", "open": 1}])

    def test_opening_range_is_first_fifteen_minutes(self):
        rng = opening_range(session_bars(parse_bars(NIFTY), at("10:00").date()))
        self.assertEqual((rng.high, rng.low), (25759.5, 25581.05))
        self.assertEqual(rng.mid, 25670.28)

    def test_vwap_none_for_index_and_value_for_stock(self):
        self.assertIsNone(vwap(parse_bars(NIFTY)[:3]))
        self.assertAlmostEqual(vwap(parse_bars(RELIANCE)[:3]), 1240.73, places=2)


    def test_duplicate_candles_are_dropped(self):
        rows = NIFTY["result"]["candles"]
        bars = parse_bars(rows + rows[:3])
        self.assertEqual(len(bars), 19)
        self.assertEqual(interval_minutes(session_bars(bars, at("10:00").date())), 5)

    def test_one_missing_candle_keeps_five_minute_step(self):
        rows = [r for i, r in enumerate(NIFTY["result"]["candles"]) if i != 4]
        self.assertEqual(interval_minutes(parse_bars(rows)), 5)

    def test_timestamps_with_zone(self):
        self.assertEqual(parse_ist("2026-12-21T09:15:00+05:30"), at("09:15"))
        self.assertEqual(parse_ist("2026-12-21T03:45:00Z").replace(tzinfo=None), at("09:15"))


class SignalTests(unittest.TestCase):
    def test_forming_before_range_completes(self):
        self.assertEqual(signal_check(parse_bars(NIFTY), "NIFTY", at("09:28"), CFG).status, "forming")

    def test_waiting_while_inside_range(self):
        sig = signal_check(parse_bars(NIFTY), "NIFTY", at("10:07"), CFG)
        self.assertEqual(sig.status, "waiting")
        self.assertIn("above the low 25581.05", sig.note)

    def test_short_trigger_on_first_close_below_range(self):
        sig = signal_check(parse_bars(NIFTY), "NIFTY", at("10:12"), CFG)
        self.assertEqual((sig.status, sig.direction, sig.time, sig.price),
                         ("triggered", SHORT, "2026-12-21 10:10", 25579.5))

    def test_unfinished_bar_does_not_trigger(self):
        # 10:05 bar closes 25579.50 but has not finished at 10:09
        self.assertEqual(signal_check(parse_bars(NIFTY), "NIFTY", at("10:09"), CFG).status, "waiting")

    def test_long_only_ignores_downside_break(self):
        sig = signal_check(parse_bars(NIFTY), "NIFTY", at("10:12"), CFG, directions=(LONG,))
        self.assertEqual(sig.status, "waiting")

    def test_level_setup(self):
        sig = signal_check(parse_bars(NIFTY), "NIFTY", at("10:12"), CFG, setup="level",
                           directions=(LONG,), level_high=25625.0)
        self.assertEqual((sig.status, sig.time, sig.price), ("triggered", "2026-12-21 09:55", 25626.25))

    def test_level_setup_needs_a_level(self):
        with self.assertRaises(ValueError):
            signal_check(parse_bars(NIFTY), "NIFTY", at("10:12"), CFG, setup="level")

    def test_reliance_short_and_vwap_filter(self):
        bars = parse_bars(RELIANCE)
        sig = signal_check(bars, "RELIANCE", at("10:05"), CFG, require_vwap=True)
        self.assertEqual((sig.direction, sig.time, sig.price), (SHORT, "2026-12-21 09:45", 1236.3))
        self.assertLess(sig.price, sig.vwap)

    def test_vwap_filter_uses_vwap_at_the_break(self):
        # an impossible VWAP side (long only, price below VWAP all morning) never triggers,
        # and says why instead of silently waiting
        bars = parse_bars(RELIANCE)
        sig = signal_check(bars, "RELIANCE", at("10:05"), CFG, setup="level", directions=(LONG,),
                           level_high=1200.0, require_vwap=True)
        self.assertEqual(sig.status, "waiting")
        self.assertIn("VWAP", sig.note)

    def test_no_data_for_another_day(self):
        self.assertEqual(signal_check(parse_bars(NIFTY), "NIFTY", at("10:12", "2026-12-22"), CFG).status, "no_data")

    def test_expired_after_entry_window(self):
        cfg = config_mod.merged({"no_entries_after": "10:00"})
        self.assertEqual(signal_check(parse_bars(NIFTY), "NIFTY", at("10:12"), cfg).status, "expired")


class StrikeTests(unittest.TestCase):
    def test_atm_and_moneyness(self):
        self.assertEqual(pick_strike(25579.5, 50, SHORT)["strike"], 25600)
        self.assertEqual(pick_strike(25579.5, 50, SHORT, "itm1")["strike"], 25650)
        self.assertEqual(pick_strike(25579.5, 50, LONG, "itm1")["strike"], 25550)
        self.assertEqual(pick_strike(25579.5, 50, LONG, "otm1")["option_type"], "CE")

    def test_steps(self):
        self.assertEqual(strike_step("Nifty 50"), 50)
        self.assertEqual(strike_step("BANKNIFTY"), 100)
        with self.assertRaises(ValueError):
            strike_step("RELIANCE")
        self.assertEqual(strike_step("RELIANCE", 10), 10)


class PlanTests(unittest.TestCase):
    def test_round_tick(self):
        self.assertEqual(round_tick(80.37, 0.05, "down"), 80.35)
        self.assertEqual(round_tick(80.31, 0.05, "up"), 80.35)
        self.assertEqual(round_tick(80.35, 0.05, "up"), 80.35)

    def test_option_premium_stop_from_delta(self):
        order = opt_order()
        # 30.50 pts x 0.48 = 14.64 -> stop 80.36 rounded down to 80.35
        self.assertEqual((order["stop"], order["target"], order["qty"]), (80.35, 117.0, 65))
        self.assertEqual(order["max_loss_inr"], 952.25)
        self.assertEqual(order["sized_by"], "max loss")

    def test_wide_range_refuses_rather_than_shrinking(self):
        with self.assertRaises(ValueError) as ctx:
            opt_order(stop="or-mid")
        self.assertIn("over your Rs 1500", str(ctx.exception))

    def test_option_stop_capped_at_pct_of_premium(self):
        cfg = config_mod.merged({"max_loss_per_trade_inr": 5000})
        plan = make_plan(nifty_short_signal(), cfg, "OPT", 1.5, "or-mid", premium=95, delta=0.48,
                         lot_size=65, expiry="2026-12-22", now=at("10:12"))
        self.assertEqual(plan["stop"], 57.0)
        self.assertIn("capped", plan["note"])

    def test_view_must_match_option_type(self):
        with self.assertRaises(ValueError):
            make_plan(nifty_short_signal(), CFG, "OPT", 1.5, "price:25610", premium=95,
                      lot_size=65, expiry="2026-12-22", option_type="CE")

    def test_stop_on_wrong_side_refused(self):
        with self.assertRaises(ValueError):
            make_plan(nifty_short_signal(), CFG, "EQ", 1.5, "price:25500")

    def test_equity_short_plan_and_size(self):
        sig = signal_check(parse_bars(RELIANCE), "RELIANCE", at("09:55"), CFG).to_dict()
        plan = make_plan(sig, CFG, "EQ", 2, "price:1240", now=at("09:55"))
        self.assertEqual((plan["side"], plan["stop"], plan["target"]), ("SELL", 1240.0, 1228.9))
        # loss alone allows 405 (1500 / 3.70) but Rs 3 lakh max order value caps it at 242
        order = make_order(plan, CFG)
        self.assertEqual((order["qty"], order["sized_by"]), (242, "max order value"))
        self.assertLessEqual(order["max_loss_inr"], 1500)
        roomy = config_mod.merged({"max_order_value_inr": 1000000})
        self.assertEqual(make_order(plan, roomy)["qty"], 405)

    def test_lottery_premium_refused(self):
        with self.assertRaises(ValueError):
            opt_order(premium=3.0)

    def test_stale_signal_refused(self):
        with self.assertRaises(ValueError):
            opt_order(now=at("10:40"))
        with self.assertRaises(ValueError):
            opt_order(now=at("10:12", day="2026-12-22"))

    def test_padded_limit_still_fits_max_loss(self):
        cfg = config_mod.merged({"max_loss_per_trade_inr": 1000})
        order = opt_order(cfg=cfg)
        self.assertLessEqual(order["max_loss_inr"], 1000)
        self.assertAlmostEqual(order["max_loss_inr"], abs(order["limit_price"] - order["stop"]) * order["qty"], places=2)

    def test_futures_need_lot_size(self):
        with self.assertRaises(ValueError):
            make_plan(nifty_short_signal(), config_mod.merged({"allow": {"futures": True}}), "FUT", 1.5,
                      "price:25610", symbol="NIFTYFUT", now=at("10:12"))

    def test_untriggered_signal_needs_entry(self):
        sig = signal_check(parse_bars(NIFTY), "NIFTY", at("10:07"), CFG).to_dict()
        with self.assertRaises(ValueError):
            make_plan(sig, CFG, "OPT", 1.5, premium=95, lot_size=65, expiry="2026-12-22")


class RiskTests(unittest.TestCase):
    def test_pass(self):
        verdict, blocks, _ = risk_check(opt_order(), CFG, session(), [], at("10:12"))
        self.assertEqual((verdict, blocks), (PASS, []))

    def test_no_session_blocks(self):
        verdict, blocks, _ = risk_check(opt_order(), CFG, {}, [], at("10:12"))
        self.assertEqual(verdict, BLOCK)
        self.assertIn("no session record", blocks[0])

    def test_holiday_blocks(self):
        verdict, blocks, _ = risk_check(opt_order(), CFG, session(trading=False), [], at("10:12"))
        self.assertTrue(any("not a trading day" in b for b in blocks))

    def test_entry_window_and_square_off(self):
        self.assertEqual(risk_check(opt_order(), CFG, session(), [], at("09:20"))[0], BLOCK)
        blocks = risk_check(opt_order(), CFG, session(), [], at("14:58"))[1]
        self.assertTrue(any("square-off" in b for b in blocks))

    def test_option_selling_off_by_default(self):
        order = dict(opt_order(), side="SELL", stop=110.0, target=70.0)
        blocks = risk_check(order, CFG, session(), [], at("10:12"))[1]
        self.assertTrue(any("options_sell" in b for b in blocks))

    def test_futures_off_by_default(self):
        order = dict(opt_order(), kind="FUT", outlay_inr=None)
        blocks = risk_check(order, CFG, session(), [], at("10:12"), margin_required=10000)[1]
        self.assertTrue(any("allow.futures" in b for b in blocks))

    def test_expiry_day_cutoff(self):
        order = opt_order(expiry="2026-12-21")
        blocks = risk_check(order, CFG, session(), [], at("13:30"))[1]
        self.assertTrue(any("expiry day" in b for b in blocks))
        verdict, _, warns = risk_check(order, CFG, session(), [], at("10:12"))
        self.assertEqual(verdict, PASS)
        self.assertTrue(any("expiry day" in w for w in warns))

    def test_margin(self):
        blocks = risk_check(opt_order(), CFG, session(margin=1000), [], at("10:12"))[1]
        self.assertTrue(any("available" in b for b in blocks))

    def test_daily_loss_limit(self):
        order = opt_order()
        lost = [
            {"at": "2026-12-21 09:40", "event": "approved", "id": "a", "order": dict(order, symbol="X")},
            {"at": "2026-12-21 09:41", "event": "filled", "id": "a", "price": 100.0, "qty": 65},
            {"at": "2026-12-21 09:50", "event": "exited", "id": "a", "price": 70.0, "pnl_inr": -2500.0},
        ]
        blocks = risk_check(order, CFG, session(), lost, at("10:12"))[1]
        self.assertTrue(any("daily limit" in b for b in blocks))

    def test_trade_count_limit(self):
        order = opt_order()
        many = []
        for i in range(3):
            many += [{"at": "2026-12-21 09:4%d" % i, "event": "approved", "id": str(i), "order": dict(order, symbol=str(i))},
                     {"at": "2026-12-21 09:4%d" % i, "event": "filled", "id": str(i), "price": 95.0, "qty": 65},
                     {"at": "2026-12-21 09:5%d" % i, "event": "exited", "id": str(i), "price": 96.0, "pnl_inr": 65.0}]
        blocks = risk_check(order, CFG, session(), many, at("10:12"))[1]
        self.assertTrue(any("trade(s) today" in b for b in blocks))

    def test_tampered_order_is_recomputed(self):
        order = dict(opt_order(), qty=650, lots=10, max_loss_inr=1.0)
        blocks = risk_check(order, CFG, session(), [], at("10:12"))[1]
        self.assertTrue(any("loss at the stop" in b for b in blocks))

    def test_lot_cap(self):
        cfg = config_mod.merged({"max_lots_per_order": 1, "max_loss_per_trade_inr": 100000,
                                 "max_daily_loss_inr": 200000})
        order = dict(opt_order(), qty=130, lots=2)
        blocks = risk_check(order, cfg, session(), [], at("10:12"))[1]
        self.assertTrue(any("lots is over" in b for b in blocks))

    def test_margin_counts_open_trades(self):
        order = opt_order()
        held = [{"at": "2026-12-21 09:40", "event": "approved", "id": "a", "order": dict(order, symbol="X")}]
        need = order["limit_price"] * order["qty"]
        blocks = risk_check(order, CFG, session(margin=need * 1.5), held, at("10:12"))[1]
        self.assertTrue(any("available" in b for b in blocks))

    def test_sold_option_needs_groww_margin(self):
        cfg = config_mod.merged({"allow": {"options_sell": True}})
        order = dict(opt_order(), side="SELL", stop=110.0, target=72.0)
        blocks = risk_check(order, cfg, session(), [], at("10:12"))[1]
        self.assertTrue(any("margin figure" in b for b in blocks))
        blocks = risk_check(order, cfg, session(), [], at("10:12"), margin_required=200000)[1]
        self.assertTrue(any("available" in b for b in blocks))

    def test_missing_margin_warns(self):
        warns = risk_check(opt_order(), CFG, session(margin=None), [], at("10:12"))[2]
        self.assertTrue(any("no available margin" in w for w in warns))

    def test_negative_cash_warns(self):
        warns = risk_check(opt_order(), CFG, session(cash=-31500.58), [], at("10:12"))[2]
        self.assertTrue(any("negative" in w for w in warns))


class TicketAndMonitorTests(unittest.TestCase):
    def test_yes_words(self):
        for r in ("yes", "Yes!", "yes place it", "approve", "confirmed"):
            self.assertTrue(is_yes(r), r)
        for r in ("no", "yes but not now", "wait", "", "maybe", "cancel it"):
            self.assertFalse(is_yes(r), r)
        self.assertEqual([read_reply(r) for r in ("ok", "sure", "", "no", "yes")],
                         ["unclear", "unclear", "unclear", "no", "yes"])

    def test_render_shows_groww_fields(self):
        text = render(opt_order(), "PASS", [], [], "abc")
        for bit in ("READY", "Intraday, Limit at 95.00", "trigger 80.35", "Rs 952.25", "Out by 15:10"):
            self.assertIn(bit, text)

    def test_pnl_signs(self):
        self.assertEqual(journal.pnl({"side": "BUY"}, 95.5, 117.0, 65), 1397.5)
        self.assertEqual(journal.pnl({"side": "SELL"}, 1236.3, 1240.0, 405), -1498.5)

    def test_monitor_actions(self):
        trade = {"id": "x", "order": opt_order(), "fill_price": 95.5, "fill_qty": 65}
        self.assertEqual(status(trade, 101.0, at("10:40"), CFG)["action"], "HOLD")
        self.assertEqual(status(trade, 80.0, at("10:40"), CFG)["action"], "STOP HIT")
        self.assertEqual(status(trade, 118.0, at("10:40"), CFG)["action"], "TARGET HIT")
        self.assertEqual(status(trade, 99.0, at("15:02"), CFG)["action"], "SQUARE OFF SOON")
        self.assertEqual(status(trade, 99.0, at("15:11"), CFG)["action"], "SQUARE OFF NOW")
        short = {"id": "y", "order": dict(opt_order(), side="SELL", stop=110.0, target=70.0), "fill_price": 95.0}
        self.assertEqual(status(short, 111.0, at("10:40"), CFG)["action"], "STOP HIT")

    def test_missing_price_never_hides_square_off(self):
        trade = {"id": "x", "order": opt_order(), "fill_price": 95.5, "fill_qty": 65}
        self.assertEqual(status(trade, None, at("10:40"), CFG)["action"], "NO PRICE")
        self.assertEqual(status(trade, None, at("15:02"), CFG)["action"], "SQUARE OFF SOON")
        self.assertEqual(status(trade, None, at("15:11"), CFG)["action"], "SQUARE OFF NOW")


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["NSE_TRADER_DATA"] = self.tmp.name
        from nse_trader import cli
        self.cli = cli
        self.fx = str(HERE / "fixtures" / "nifty-2026-12-21-5m.json")

    def tearDown(self):
        os.environ.pop("NSE_TRADER_DATA", None)
        self.tmp.cleanup()

    def run_cli(self, *argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.cli.main(list(argv))
        return buf.getvalue()

    def prepare(self):
        self.run_cli("day", "start", "--trading-day", "yes", "--available-margin", "156160", "--now", "2026-12-21 09:10")
        out = self.run_cli("signal", "--candles", self.fx, "--symbol", "NIFTY", "--write", "--now", "2026-12-21 10:12")
        self.assertIn("TRIGGERED SHORT", out)
        self.run_cli("plan", "--kind", "OPT", "--stop", "price:25610", "--symbol", "NIFTY26D2225600PE",
                     "--premium", "95", "--delta", "0.48", "--lot-size", "65", "--expiry", "2026-12-22",
                     "--write", "--now", "2026-12-21 10:12")

    def test_full_day(self):
        self.prepare()
        with self.assertRaises(SystemExit):  # approve before a risk check
            self.run_cli("ticket", "approve", "--reply", "yes", "--now", "2026-12-21 10:12")
        self.assertIn("PASS", self.run_cli("risk", "--write", "--now", "2026-12-21 10:12"))
        self.assertIn("READY", self.run_cli("ticket", "show", "--now", "2026-12-21 10:12"))
        self.assertIn("approved", self.run_cli("ticket", "approve", "--reply", "yes", "--now", "2026-12-21 10:13"))
        with self.assertRaises(SystemExit):  # same ticket twice
            self.run_cli("ticket", "approve", "--reply", "yes", "--now", "2026-12-21 10:13")
        self.run_cli("ticket", "fill", "--price", "95.5", "--now", "2026-12-21 10:14")
        self.assertIn("TARGET HIT", self.run_cli("monitor", "--ltp", "NIFTY26D2225600PE=118", "--now", "2026-12-21 10:45"))
        self.assertIn("1,397.50", self.run_cli("ticket", "exit", "--price", "117", "--reason", "target", "--now", "2026-12-21 10:46"))
        self.assertIn("Trades today      1 of 3", self.run_cli("day", "show", "--now", "2026-12-21 10:47"))

    def test_no_reply_is_recorded_as_no(self):
        self.prepare()
        self.run_cli("risk", "--write", "--now", "2026-12-21 10:12")
        self.assertIn("NO", self.run_cli("ticket", "approve", "--reply", "not now", "--now", "2026-12-21 10:13"))

    def test_stale_risk_check_is_not_ready(self):
        self.prepare()
        self.run_cli("risk", "--write", "--now", "2026-12-21 10:12")
        self.assertIn("NOT READY", self.run_cli("ticket", "show", "--now", "2026-12-22 10:12"))

    def test_unclear_reply_records_nothing(self):
        self.prepare()
        self.run_cli("risk", "--write", "--now", "2026-12-21 10:12")
        with self.assertRaises(SystemExit):
            self.run_cli("ticket", "approve", "--reply", "ok", "--now", "2026-12-21 10:13")
        self.assertEqual(journal.load(), [])
        self.assertIn("approved", self.run_cli("ticket", "approve", "--reply", "yes", "--now", "2026-12-21 10:13"))

    def test_declined_ticket_cannot_be_approved_or_filled(self):
        self.prepare()
        self.run_cli("risk", "--write", "--now", "2026-12-21 10:12")
        self.run_cli("ticket", "approve", "--reply", "no", "--now", "2026-12-21 10:13")
        with self.assertRaises(SystemExit):
            self.run_cli("ticket", "approve", "--reply", "yes", "--now", "2026-12-21 10:14")
        tid = journal.load()[0]["id"]
        with self.assertRaises(SystemExit):
            self.run_cli("ticket", "fill", "--id", tid, "--price", "95", "--now", "2026-12-21 10:14")

    def test_fill_qty_over_order_refused(self):
        self.prepare()
        self.run_cli("risk", "--write", "--now", "2026-12-21 10:12")
        self.run_cli("ticket", "approve", "--reply", "yes", "--now", "2026-12-21 10:13")
        with self.assertRaises(SystemExit):
            self.run_cli("ticket", "fill", "--price", "95.5", "--qty", "130", "--now", "2026-12-21 10:14")

    def test_missing_signal_file_is_a_clean_error(self):
        with self.assertRaises(SystemExit) as ctx:
            self.run_cli("plan", "--kind", "EQ", "--signal", os.path.join(self.tmp.name, "nope.json"))
        self.assertIn("no signal", str(ctx.exception))

    def test_config_set_validates(self):
        self.run_cli("config", "init")
        self.run_cli("config", "set", "max_loss_per_trade_inr", "1000")
        self.assertEqual(config_mod.load()["max_loss_per_trade_inr"], 1000)
        with self.assertRaises(SystemExit):
            self.run_cli("config", "set", "max_daily_loss_inr", "500")
        self.run_cli("config", "set", "allow.futures", "true")
        self.assertTrue(config_mod.load()["allow"]["futures"])


if __name__ == "__main__":
    unittest.main()
