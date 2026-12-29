"""Research: public feed parsing, deep analysis, picks and RSS, with no network."""

import json
import unittest
from datetime import date, datetime, timedelta

from bot_helpers import TempDataTest, at

from nse_trader.bot import analysis, marketfeed, research
from nse_trader.candles import Bar

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Nifty slips as banks drag</title><link>https://news.example/1</link>
<source url="https://x">Example Times</source><pubDate>Mon, 22 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Bad link</title><link>javascript:alert(1)</link></item>
</channel></rss>"""


def trend_bars(n=60, start=100.0, step=1.0):
    d0 = datetime(2026, 9, 1, 0, 0)
    out, p = [], start
    for i in range(n):
        out.append(Bar(d0 + timedelta(days=i), p, p + 1.5, p - 0.5, p + step * 0.8, 1000.0))
        p += step
    return out


class FeedTests(unittest.TestCase):
    def test_spark_both_shapes(self):
        a = {"spark": {"result": [{"symbol": "RELIANCE.NS", "response": [{"meta": {"regularMarketPrice": 102,
             "chartPreviousClose": 100}, "timestamp": [1, 2], "indicators": {"quote": [{"close": [101, None, 102]}]}}]}]}}
        b = {"^NSEI": {"timestamp": [1, 2], "close": [25000, 25100], "chartPreviousClose": 25200}}
        self.assertEqual(marketfeed.spark(["RELIANCE"], fetch=lambda u: json.dumps(a))["RELIANCE"]["change_pct"], 2.0)
        q = marketfeed.spark(["NIFTY"], fetch=lambda u: json.dumps(b))["NIFTY"]
        self.assertEqual(q["last"], 25100)
        self.assertLess(q["change_pct"], 0)

    def test_spark_survives_bad_batch(self):
        def boom(u):
            raise OSError("down")
        self.assertEqual(marketfeed.spark(["RELIANCE"], fetch=boom), {})

    def test_chart_skips_gaps(self):
        payload = {"chart": {"result": [{"meta": {}, "timestamp": [1797913800, 1797914100],
                   "indicators": {"quote": [{"open": [1, None], "high": [2, 3], "low": [0.5, 1], "close": [1.5, 2],
                                             "volume": [10, 20]}]}}]}}
        bars, _ = marketfeed.chart("RELIANCE", fetch=lambda u: json.dumps(payload))
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars[0].close, 1.5)


class AnalysisTests(unittest.TestCase):
    def test_uptrend_scores_bullish_with_call(self):
        daily = trend_bars()
        last = daily[-1].high + 1  # breaking out above the 20-day high
        today = [Bar(datetime(2026, 12, 22, 9, 15), last - 2, last, last - 2.5, last - 0.1, 500)]
        r = analysis.analyze("SUNPHARMA", daily, today, last=last, prev_close=daily[-1].close)
        self.assertGreater(r["score"], 20)
        self.assertEqual(r["side"], "CALL")
        self.assertIn("20-day high", r["why"])
        self.assertEqual(r["sector"], "Pharma")

    def test_no_call_without_room(self):
        daily = trend_bars()
        last = daily[-1].close + 0.5  # just under the 20-day high: no room
        today = [Bar(datetime(2026, 12, 22, 9, 15), last - 2, last, last - 2.5, last - 0.1, 500)]
        r = analysis.analyze("SUNPHARMA", daily, today, last=last, prev_close=daily[-1].close)
        self.assertIsNone(r["side"])
        self.assertIn("little room", r["why"])

    def test_downtrend_scores_bearish(self):
        daily = trend_bars(step=-1.0, start=200.0)
        last = daily[-1].low - 1
        today = [Bar(datetime(2026, 12, 22, 9, 15), last + 2, last + 2.5, last, last + 0.1, 500)]
        r = analysis.analyze("SBIN", daily, today, last=last, prev_close=daily[-1].close)
        self.assertLess(r["score"], -20)
        self.assertEqual(r["side"], "PUT")

    def test_too_little_history(self):
        self.assertIsNone(analysis.analyze("X", trend_bars(10), []))

    def test_rsi_bounds(self):
        self.assertEqual(analysis.rsi(list(range(1, 40))), 100.0)
        self.assertIsNone(analysis.rsi([1, 2, 3]))

    def test_monthly_expiry_is_last_tuesday(self):
        self.assertEqual(analysis.monthly_expiry(date(2026, 12, 22)), date(2026, 12, 29))
        self.assertEqual(analysis.monthly_expiry(date(2026, 12, 29)), date(2027, 1, 26))

    def test_breadth_and_sectors(self):
        b = analysis.breadth({"A": {"change_pct": 1}, "B": {"change_pct": -1}, "C": {"change_pct": 2},
                              "NIFTY": {"change_pct": -5}})
        self.assertEqual((b["advancers"], b["decliners"]), (2, 1))
        s = analysis.sectors([{"symbol": "INFY", "sector": "IT", "change_pct": 1, "score": 10},
                              {"symbol": "SBIN", "sector": "Banks", "change_pct": -1, "score": -10}])
        self.assertEqual(s[0]["sector"], "IT")

    def test_picks_need_edge_of_range(self):
        rows = [{"symbol": "A", "side": "CALL", "score": 60, "range_pos": 90},
                {"symbol": "B", "side": "CALL", "score": 60, "range_pos": 40},
                {"symbol": "C", "side": "PUT", "score": -70, "range_pos": 10}]
        picks = analysis.overnight_picks(rows, date(2026, 12, 22))
        self.assertEqual([p["symbol"] for p in picks], ["C", "A"])
        self.assertIn("29 Dec", picks[0]["contract_hint"])


class ResearchTests(TempDataTest):
    def test_rss_keeps_only_https_items(self):
        items = research.parse_rss(RSS)
        self.assertEqual([i["title"] for i in items], ["Nifty slips as banks drag"])
        self.assertEqual(research.parse_rss("not xml"), [])

    def test_news_survives_fetch_errors(self):
        def boom(url):
            raise OSError("offline")
        self.assertEqual(research.news(fetch=boom), [])

    def test_report_shape(self):
        rows = [{"symbol": "A", "change_pct": 1.0, "score": 30, "side": None, "range_pos": 50, "sector": "IT"}]
        rep = research.build_report(at("11:00"), {"breadth": {"mood": 50}}, rows, [])
        for key in ("at", "rows", "gainers", "losers", "sectors", "breadth", "picks", "news"):
            self.assertIn(key, rep)
        self.assertEqual(rep["picks"], [])  # only from 1 PM


if __name__ == "__main__":
    unittest.main()
