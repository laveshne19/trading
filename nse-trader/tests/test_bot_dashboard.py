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

    def post(self, data, password=None):
        import urllib.request, urllib.error, urllib.parse
        req = urllib.request.Request(self.base + "/control", data=urllib.parse.urlencode(data).encode(),
                                     headers={"Authorization": basic(password or self.pw)})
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


if __name__ == "__main__":
    unittest.main()
