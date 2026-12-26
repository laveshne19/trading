"""Market research for the dashboard: live prices, deep analysis, picks, sectors and news.

Runs on the server in its own loop (python -m nse_trader.bot.research). It only
reads public market data and headlines; it never places, changes or cancels an
order, and the bot does not trade on these prices.

Files it writes (in the data folder):
  live.json       every LIVE_SEC in market hours: last price, change and a 5-minute
                  sparkline for indices, Brent, India VIX and ~60 F&O stocks
  research.json   every DEEP_SEC: per-stock deep analysis (analysis.analyze), sector
                  strength, breadth, overnight (BTST) picks, gainers/losers, news

Prices come from the public feed in marketfeed.py, because Groww serves market
data only with a paid Trading API subscription.
"""

import time
import xml.etree.ElementTree as ET
from datetime import time as dtime
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

from .. import store
from ..clock import now_ist
from . import analysis, marketfeed, mood
from .creds import get_logger

LIVE_SEC = 30
DEEP_SEC = 300
NEWS_SEC = 900
IDLE_SEC = 900
NEWS_TIMEOUT = 10
NEWS_MAX = 12
RESEARCH_FILE = "research.json"
LIVE_FILE = "live.json"
NEWS_QUERIES = ("NSE stock market India today", "Nifty Bank Nifty outlook", "crude oil price India stocks",
                "global markets overnight Wall Street", "geopolitical crisis markets")
SOURCE_NOTE = "Public quotes (Yahoo Finance), may lag the exchange by up to a minute"


def parse_rss(xml_text, limit=NEWS_MAX):
    """Headlines from an RSS document: [{title, source, link, published}], https links only."""
    out = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link.startswith("https://"):
            continue
        src = item.find("source")
        out.append({"title": title[:220], "link": link, "source": (src.text or "").strip()[:60] if src is not None else "",
                    "published": (item.findtext("pubDate") or "")[:40]})
        if len(out) >= limit:
            break
    return out


def _fetch(url):
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (research bot)"})
    with urlopen(req, timeout=NEWS_TIMEOUT) as resp:
        return resp.read(2_000_000).decode("utf-8", "replace")


def news(queries=NEWS_QUERIES, fetch=None):
    fetch = fetch or _fetch
    seen, out = set(), []
    for q in queries:
        url = "https://news.google.com/rss/search?q=%s&hl=en-IN&gl=IN&ceid=IN:en" % quote_plus(q)
        try:
            items = parse_rss(fetch(url))
        except Exception:  # network or decode errors: headlines are optional
            continue
        for it in items:
            if it["title"] not in seen:
                seen.add(it["title"])
                out.append(it)
    return out[:NEWS_MAX]


def live_snapshot(now, fetch=None):
    quotes = marketfeed.spark(analysis.INDEX_SYMBOLS + list(mood.GLOBAL) + analysis.UNIVERSE, fetch=fetch)
    return {"at": now.strftime("%Y-%m-%d %H:%M:%S"), "source": SOURCE_NOTE, "quotes": quotes,
            "breadth": analysis.breadth(quotes)}


class DailyCache:
    """Daily bars per symbol, fetched once per trading day."""

    def __init__(self):
        self.day, self.bars = None, {}

    def get(self, symbol, today, fetch=None):
        if self.day != today:
            self.day, self.bars = today, {}
        if symbol not in self.bars:
            bars, _ = marketfeed.chart(symbol, "6mo", "1d", fetch=fetch)
            self.bars[symbol] = [b for b in bars if b.start.date() < today]
        return self.bars[symbol]


def deep_scan(now, live, cache, fetch=None, errors=None):
    rows = []
    quotes = live.get("quotes", {})
    for sym in analysis.UNIVERSE:
        q = quotes.get(sym) or {}
        try:
            daily = cache.get(sym, now.date(), fetch)
            today, _ = marketfeed.chart(sym, "1d", "5m", fetch=fetch)
            today = [b for b in today if b.start.date() == now.date()]
        except Exception as exc:  # one bad symbol must not stop the scan
            if errors is not None and len(errors) < 5:
                errors.append("%s: %s" % (sym, str(exc)[:80]))
            continue
        row = analysis.analyze(sym, daily, today, q.get("last"), q.get("prev_close"))
        if row:
            rows.append(row)
    return rows


def build_report(now, live, rows, headlines, errors=None):
    rows = sorted(rows, key=lambda r: r["score"], reverse=True)
    by_change = sorted(rows, key=lambda r: r["change_pct"], reverse=True)
    picks = analysis.overnight_picks(rows, now.date()) if now.time() >= dtime(13, 0) else []
    return {"at": now.strftime("%Y-%m-%d %H:%M"), "source": SOURCE_NOTE, "rows": rows,
            "gainers": by_change[:6], "losers": list(reversed(by_change[-6:])) if by_change else [],
            "sectors": analysis.sectors(rows), "breadth": live.get("breadth"), "picks": picks,
            "news": headlines, "errors": errors or [],
            "mood": mood.build(now, live.get("quotes") or {}, headlines)}


def market_hours(now):
    return now.weekday() < 5 and dtime(9, 0) <= now.time() <= dtime(15, 40)


def main():
    log = get_logger()
    cache = DailyCache()
    last_deep = last_news = 0.0
    headlines = []
    while True:
        now, t = now_ist(), time.time()
        try:
            live = live_snapshot(now)
            store.write_json(LIVE_FILE, live)
            if t - last_news >= NEWS_SEC:
                headlines = news() or headlines
                last_news = t
            if t - last_deep >= DEEP_SEC:
                errors = []
                rows = deep_scan(now, live, cache, errors=errors)
                store.write_json(RESEARCH_FILE, build_report(now, live, rows, headlines, errors))
                last_deep = t
                print("research: %d quotes, %d stocks analysed, %d headlines%s" % (
                    len(live["quotes"]), len(rows), len(headlines), "; errors: " + " | ".join(errors) if errors else ""),
                    flush=True)
        except Exception as exc:  # keep the loop alive; the dashboard shows the last good files
            log.warning("research failed: %s", exc)
        time.sleep(LIVE_SEC if market_hours(now) else IDLE_SEC)


if __name__ == "__main__":
    main()
