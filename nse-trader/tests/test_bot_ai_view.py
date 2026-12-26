"""AI view: what is sent, how the answer is checked, and that it cannot reach trading. No network."""

import json
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest import mock

from bot_helpers import TempDataTest, at

from nse_trader import store
from nse_trader.bot import ai_view, dashboard_view

NOW = at("11:00")
STAMP = NOW.strftime("%Y-%m-%d %H:%M")
GOOD = {"view": "down", "summary": "Banks are weak.", "risks": ["A bounce"], "watch": [
    {"symbol": "SBIN", "side": "PUT", "reason": "Weak", "risk": "Above 800"},
    {"symbol": "MADEUP", "side": "CALL", "reason": "x", "risk": "y"},
    {"symbol": "SBIN", "side": "CALL", "reason": "again", "risk": "y"}]}


def reply(payload):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return {"choices": [{"message": {"content": text}}]}


def report(**extra):
    row = {"symbol": "SBIN", "sector": "Banks", "last": 790.0, "change_pct": -2.0, "score": -60, "secret_field": "LEAK"}
    return dict({"at": NOW.strftime("%Y-%m-%d %H:%M"), "rows": [row], "news": [{"title": "Banks fall"}],
                 "positions": "LEAK"}, **extra)


class AiViewTests(TempDataTest):
    def test_only_public_market_fields_are_sent(self):
        sent = json.dumps(ai_view.build_facts(report()))
        self.assertIn("Banks fall", sent)
        self.assertNotIn("LEAK", sent)

    def test_drops_unknown_and_repeated_stocks(self):
        out = ai_view.parse_answer("```json\n%s\n```" % json.dumps(GOOD), {"SBIN"})
        self.assertEqual([(w["symbol"], w["side"]) for w in out["watch"]], [("SBIN", "PUT")])

    def test_rejects_unusable_answers(self):
        for bad in (None, "", "no json", "{broken}", "[1]", '{"view":"moon","summary":"x"}', '{"view":"up"}'):
            with self.assertRaises(ai_view.AiError):
                ai_view.parse_answer(bad, {"SBIN"})

    def test_falls_back_to_the_second_model(self):
        used = []

        def post(body, key):
            used.append(body["model"])
            return reply("busy" if len(used) == 1 else GOOD)
        self.assertEqual(ai_view.ask(ai_view.build_facts(report()), "k", post)["model"], ai_view.MODELS[1])

    def test_failure_keeps_last_view(self):
        store.write_json("research.json", report())
        self.assertTrue(ai_view.run_once(NOW, "k", lambda b, k: reply(GOOD)))

        def down(body, key):
            raise OSError("offline")
        self.assertIs(ai_view.run_once(NOW, "k", down), False)
        saved = store.read_json(ai_view.AI_FILE)
        self.assertEqual(saved["summary"], "Banks are weak.")
        self.assertIn("offline", saved["error"])

    def test_old_research_is_not_sent(self):
        store.write_json("research.json", report(at="2020-01-01 10:00"))
        self.assertIsNone(ai_view.run_once(NOW, "k", lambda b, k: self.fail("must not call")))

    def test_broken_unicode_is_made_safe(self):
        out = ai_view.parse_answer('{"view":"up","summary":"bad \\ud800 text"}', set())
        out["summary"].encode("utf-8")

    def test_cut_off_reply_tries_the_next_model(self):
        used = []

        def post(body, key):
            used.append(1)
            if len(used) == 1:
                raise IncompleteRead(b"")
            return reply(GOOD)
        self.assertEqual(ai_view.ask(ai_view.build_facts(report()), "k", post)["view"], "down")

    def test_old_view_is_hidden(self):
        out = dashboard_view.ai_html(dict(GOOD, at="2020-01-01 10:00"), NOW)
        self.assertNotIn("SBIN", out)
        self.assertIn("too old", out)

    def test_key_is_read_from_the_key_file(self):
        with mock.patch.dict("os.environ", {ai_view.KEY_ENV: "old-key"}):
            self.assertEqual(ai_view.load_key(), "old-key")
            store.path_of(ai_view.KEY_FILE).write_text("GROWW_API_KEY=g\nBLUESMINDS_API_KEY= new-key \n", encoding="utf-8")
            self.assertEqual(ai_view.load_key(), "new-key")

    def test_redirects_are_refused(self):
        self.assertIsNone(ai_view._NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.example"))

    def test_dashboard_escapes_the_answer(self):
        out = dashboard_view.ai_html(dict(GOOD, at=STAMP, summary="<script>x</script>", watch=[]), NOW)
        self.assertIn("&lt;script&gt;", out)
        self.assertNotIn("<script>", out)
        self.assertEqual(dashboard_view.ai_html(None), "")

    def test_no_trading_code_reads_the_view(self):
        bot = Path(ai_view.__file__).parent
        users = {p.name for p in bot.rglob("*.py") if "ai_view" in p.read_text(encoding="utf-8")}
        self.assertEqual(users, {"ai_view.py", "dashboard.py"})


if __name__ == "__main__":
    unittest.main()
