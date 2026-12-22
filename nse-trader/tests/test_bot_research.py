"""Research scan: RSS parsing, mover ranking and the report shape, with no network."""

import unittest

from bot_helpers import FakeData, TempDataTest, at, cfg

from nse_trader.bot import research
from nse_trader.bot.broker import BrokerError, PaperBroker

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Nifty slips as banks drag</title><link>https://news.example/1</link>
<source url="https://x">Example Times</source><pubDate>Mon, 22 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Bad link</title><link>javascript:alert(1)</link></item>
</channel></rss>"""


class StubBroker(PaperBroker):
    def __init__(self, changes):
        super().__init__(FakeData(prices={k: 100.0 for k in changes}), slippage_pct=0.0)
        self.changes = changes

    def day_change_pct(self, exchange, segment, symbol):
        if symbol not in self.changes:
            raise BrokerError("no quote")
        return self.changes[symbol]


class ResearchTests(TempDataTest):
    def test_rss_keeps_only_https_items(self):
        items = research.parse_rss(RSS)
        self.assertEqual([i["title"] for i in items], ["Nifty slips as banks drag"])
        self.assertEqual(items[0]["source"], "Example Times")
        self.assertEqual(research.parse_rss("not xml"), [])

    def test_movers_ranked_and_missing_quotes_skipped(self):
        rows = research.movers(StubBroker({"A": 1.5, "B": -2.0, "C": 3.1}), ["A", "B", "C", "D"])
        self.assertEqual([r["symbol"] for r in rows], ["C", "A", "B"])

    def test_build_report_shape_without_network(self):
        broker = StubBroker({"RELIANCE": 1.0, "SBIN": -1.0, "NIFTY": -0.5, "BANKNIFTY": 0.2})
        report = research.build(broker, cfg(), at("11:00"), fetch=lambda url: RSS)
        for key in ("at", "indices", "gainers", "losers", "picks", "crude", "news"):
            self.assertIn(key, report)
        self.assertEqual(report["picks"], [])  # picks only from 1 PM
        self.assertEqual(report["news"][0]["link"], "https://news.example/1")

    def test_news_survives_fetch_errors(self):
        def boom(url):
            raise OSError("offline")
        self.assertEqual(research.news(fetch=boom), [])


if __name__ == "__main__":
    unittest.main()
