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


if __name__ == "__main__":
    unittest.main()
