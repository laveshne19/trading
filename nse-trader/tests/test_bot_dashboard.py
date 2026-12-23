import base64
import os
import tempfile
import unittest
from unittest import mock

from nse_trader.bot import dashboard


def basic(password, user="me"):
    return "Basic " + base64.b64encode(("%s:%s" % (user, password)).encode()).decode()


class DashboardAuthTests(unittest.TestCase):
    def test_right_password_passes(self):
        self.assertTrue(dashboard.authorized(basic("correct-horse-battery"), "correct-horse-battery"))

    def test_wrong_or_missing_password_fails(self):
        self.assertFalse(dashboard.authorized(basic("nope"), "correct-horse-battery"))
        self.assertFalse(dashboard.authorized(None, "correct-horse-battery"))
        self.assertFalse(dashboard.authorized("Basic !!!notbase64", "correct-horse-battery"))
        self.assertFalse(dashboard.authorized(basic(""), ""))

    def test_refuses_to_start_without_strong_password(self):
        with self.assertRaises(SystemExit):
            dashboard.serve(port=0, password="short")


class DashboardRenderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"NSE_TRADER_DATA": self.tmp.name, "NTFY_TOPIC": ""})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_snapshot_and_page_with_no_data(self):
        snap = dashboard.snapshot()
        self.assertEqual(snap["mode"], "paper")
        self.assertEqual(snap["open_positions"], [])
        page = dashboard.render(snap)
        self.assertIn("PAPER", page)
        self.assertIn("No events yet today", page)

    def test_page_escapes_html_in_values(self):
        snap = dashboard.snapshot()
        snap["open_positions"] = [{"symbol": "<script>x</script>", "qty": 1}]
        page = dashboard.render(snap)
        self.assertNotIn("<script>x</script>", page)
        self.assertIn("&lt;script&gt;", page)


class DashboardControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"NSE_TRADER_DATA": self.tmp.name, "NTFY_TOPIC": ""})
        self.env.start()
        import threading
        from http.server import ThreadingHTTPServer
        self.pw = "correct-horse-battery"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.make_handler(self.pw))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.env.stop()
        self.tmp.cleanup()

    def post(self, data, password=None, path="/control", headers=None):
        import urllib.request, urllib.error, urllib.parse
        hdrs = {"Authorization": basic(password or self.pw)}
        hdrs.update(headers or {})
        req = urllib.request.Request(self.base + path, data=urllib.parse.urlencode(data).encode(), headers=hdrs)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            return opener.open(req).status
        except urllib.error.HTTPError as exc:
            return exc.code

    def test_stop_and_resume_with_token(self):
        from nse_trader.bot.state import kill_status
        token = dashboard.control_token(self.pw)
        self.assertEqual(self.post({"token": token, "action": "stop"}), 200)
        self.assertEqual(kill_status(), "stop")
        self.post({"token": token, "action": "resume"})
        self.assertIsNone(kill_status())

    def test_refuses_bad_token_action_or_password(self):
        from nse_trader.bot.state import kill_status
        self.assertEqual(self.post({"token": "nope", "action": "stop"}), 403)
        self.assertEqual(self.post({"token": dashboard.control_token(self.pw), "action": "rm"}), 403)
        self.assertEqual(self.post({"token": dashboard.control_token(self.pw), "action": "stop"},
                                   password="wrong-password-123"), 401)
        self.assertIsNone(kill_status())


    def get(self, path):
        import urllib.request
        req = urllib.request.Request(self.base + path, headers={"Authorization": basic(self.pw)})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        r = opener.open(req)
        return r.status, r.read().decode("utf-8")

    def test_algo_tab_renders_with_switches(self):
        status, body = self.get("/algo")
        self.assertEqual(status, 200)
        self.assertIn("Algo engine", body)
        self.assertIn("Opening Range Breakout", body)
        self.assertIn("/algo/toggle", body)
        self.assertIn('href="/algo"', self.get("/")[1])

    def test_algo_toggle_turns_a_strategy_off_and_on(self):
        from nse_trader.bot.state import strategies_off
        token = dashboard.control_token(self.pw)
        self.assertEqual(self.post({"token": token, "strategy": "orb", "action": "off"}, path="/algo/toggle"), 200)
        self.assertEqual(strategies_off(), {"orb"})
        self.post({"token": token, "strategy": "orb", "action": "on"}, path="/algo/toggle")
        self.assertEqual(strategies_off(), set())

    def test_algo_toggle_refuses_unknown_strategy_or_bad_token(self):
        from nse_trader.bot.state import strategies_off
        token = dashboard.control_token(self.pw)
        self.assertEqual(self.post({"token": token, "strategy": "../x", "action": "off"}, path="/algo/toggle"), 403)
        self.assertEqual(self.post({"token": "bad", "strategy": "orb", "action": "off"}, path="/algo/toggle"), 403)
        self.assertEqual(strategies_off(), set())

    def test_trade_refused_on_plain_http(self):
        from nse_trader.bot import manual
        form = {"token": dashboard.control_token(self.pw), "action": "buy", "symbol": "RELIANCE",
                "qty": "10", "stop": "990", "target": "1020"}
        self.assertEqual(self.post(form, path="/trade"), 403)
        self.assertEqual(list(manual.requests_dir("paper").glob("*.json")), [])

    def test_trade_queued_over_https_gateway(self):
        from nse_trader.bot import manual
        form = {"token": dashboard.control_token(self.pw), "action": "buy", "symbol": "RELIANCE",
                "qty": "10", "stop": "990", "target": "1020"}
        self.assertEqual(self.post(form, path="/trade", headers={"X-Forwarded-Proto": "https"}), 200)
        self.assertEqual(len(list(manual.requests_dir("paper").glob("*.json"))), 1)

    def test_trade_needs_token(self):
        form = {"token": "nope", "action": "buy", "symbol": "RELIANCE", "qty": "10", "stop": "990", "target": "1020"}
        self.assertEqual(self.post(form, path="/trade", headers={"X-Forwarded-Proto": "https"}), 403)


class TradeGateTests(unittest.TestCase):
    def test_only_private_gateway_with_https(self):
        self.assertTrue(dashboard.trades_allowed("172.18.0.1", "https"))
        self.assertFalse(dashboard.trades_allowed("172.18.0.1", "http"))
        self.assertFalse(dashboard.trades_allowed("49.36.10.20", "https"))  # straight from the internet
        self.assertFalse(dashboard.trades_allowed("not-an-ip", "https"))

    def test_buttons_only_render_when_allowed(self):
        from nse_trader.bot import dashboard_view as view
        pos = {"status": "open", "tag": "ABCD1234", "symbol": "X", "side": "BUY", "stop": 90, "entry_price": 100}
        self.assertEqual(view.position_buttons(pos, "t", False), "")
        html_on = view.position_buttons(pos, "t", True)
        self.assertIn("Exit now", html_on)
        self.assertIn("Stop to cost", html_on)
        self.assertNotIn("Buy at market", view.buy_form("t", False))

    def test_research_panel_escapes_and_drops_unsafe_links(self):
        from nse_trader.bot import dashboard_view as view
        row = {"symbol": "<b>X</b>", "sector": "Pharma", "last": 100, "change_pct": 2.0, "rsi": 60, "score": 55,
               "verdict": "Strong bullish", "side": "CALL", "room_pct": 3.2, "range_pos": 90, "why": "w",
               "contract_hint": "X 29 Dec ATM CE"}
        report = {"at": "2026-12-22 15:00", "rows": [row], "gainers": [row], "losers": [], "picks": [row],
                  "sectors": [{"sector": "Pharma", "change_pct": 1.2, "leader": "X"}],
                  "news": [{"title": "ok", "link": "https://example.com/a", "source": "s"},
                           {"title": "bad", "link": "javascript:alert(1)", "source": "s"}]}
        live = {"at": "15:00:01", "source": "test", "breadth": {"mood": 70, "label": "Bullish", "advancers": 7, "decliners": 3},
                "quotes": {"NIFTY": {"last": 25400, "change_pct": -0.7, "closes": [1, 2, 3], "prev_close": 2},
                           "<i>Y</i>": {"last": 10, "change_pct": 1.0, "closes": [1, 2]}}}
        out = view.research_html(report, live, "t", True)
        self.assertIn("&lt;b&gt;X&lt;/b&gt;", out)
        self.assertNotIn("<i>Y</i>", out)
        self.assertNotIn("javascript:", out)
        self.assertIn("https://example.com/a", out)
        self.assertIn("X 29 Dec ATM CE", out)
        self.assertIn("Strong bullish", out)


if __name__ == "__main__":
    unittest.main()


class TrackRecordTests(unittest.TestCase):
    def test_cards_for_waiting_error_and_result(self):
        from nse_trader.bot import dashboard_view as view
        out = view.track_record({"orb": None, "btst": {"error": "Access forbidden"}}, [])
        self.assertIn("Runs automatically", out)
        self.assertIn("Access forbidden", out)
        self.assertIn("No paper trades yet", out)
        out = view.track_record({"orb": {"days": 60, "net_pnl_inr": 4200, "trades": 31, "win_rate_pct": 48.4,
                                         "avg_win_inr": 900, "avg_loss_inr": -500, "max_drawdown_inr": 3100,
                                         "charges_inr": 1800}}, [{"day": "2026-12-23", "trades": 2, "wins": 1,
                                                                  "pnl_inr": -350.0}])
        self.assertIn("4,200", out)
        self.assertIn("2026-12-23", out)
