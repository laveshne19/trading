"""Market research for the dashboard: movers, overnight (BTST) picks, crude and headlines.

Runs on the server in its own loop (python -m nse_trader.bot.research), every
REFRESH_SEC in market hours and once an hour outside them, and writes
data/research.json for the dashboard to show. It only reads market data: it
never places, changes or cancels an order.

What it builds:
  * indices      NIFTY / BANKNIFTY last price and day change
  * movers       day change of every name on the bot's watchlists, ranked
  * picks        BTST call/put setups from the same rules the bot trades
                 (strategies.btst.evaluate), with the nearest liquid option
  * crude        MCX crude day change and which oil-linked names it favours
  * news         market headlines from Google News RSS (title, source, link)
"""

import time
import xml.etree.ElementTree as ET
from datetime import time as dtime
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

from .. import store
from ..clock import now_ist
from ..config import load as load_config
from .broker import BrokerError
from .context import MarketContext
from .creds import Credentials, get_logger, load_dotenv
from .strategies.btst import evaluate as btst_evaluate

REFRESH_SEC = 300
IDLE_SEC = 3600
NEWS_TIMEOUT = 10
NEWS_MAX = 12
RESEARCH_FILE = "research.json"
INDICES = ("NIFTY", "BANKNIFTY")
EXTRA_FNO = ("DIVISLAB", "LAURUSLABS", "GLENMARK", "SUNPHARMA", "CIPLA", "DRREDDY", "AUROPHARMA",
             "TATAMOTORS", "MARUTI", "AXISBANK", "KOTAKBANK", "BAJFINANCE", "LT", "TITAN", "CUMMINSIND")
NEWS_QUERIES = ("NSE stock market India today", "Nifty Sensex", "crude oil price India")


def universe(cfg):
    bot = cfg["bot"]
    names = list(bot.get("btst_watchlist", [])) + list(bot.get("orb_watchlist", [])) + list(EXTRA_FNO)
    seen, out = set(), []
    for n in names:
        if n not in seen and n not in INDICES:
            seen.add(n)
            out.append(n)
    return out


def movers(broker, names):
    rows = []
    for sym in names:
        try:
            pct = broker.day_change_pct("NSE", "CASH", sym)
        except BrokerError:
            continue
        rows.append({"symbol": sym, "change_pct": round(float(pct), 2)})
    if rows:
        prices = {}
        try:
            prices = broker.ltp([("NSE", "CASH", r["symbol"]) for r in rows])
        except BrokerError:
            pass
        for r in rows:
            r["ltp"] = prices.get(r["symbol"])
    rows.sort(key=lambda r: r["change_pct"], reverse=True)
    return rows


def indices(broker):
    out = []
    for sym in INDICES:
        row = {"symbol": sym}
        try:
            row["change_pct"] = round(float(broker.day_change_pct("NSE", "CASH", sym)), 2)
        except BrokerError:
            row["change_pct"] = None
        try:
            row["ltp"] = broker.ltp([("NSE", "CASH", sym)]).get(sym)
        except BrokerError:
            row["ltp"] = None
        out.append(row)
    return out


def picks(broker, cfg, now, names, limit=6):
    """BTST setups by the bot's own rules, best first (closest to the day's high/low)."""
    ctx = MarketContext(broker, cfg, now)
    found = []
    for sym in list(INDICES) + list(names):
        try:
            setup, why = btst_evaluate(sym, ctx.bars(sym), ctx.daily(sym), cfg["bot"]["btst"])
        except (BrokerError, ValueError):
            continue
        if not setup:
            continue
        row = {"underlying": sym, "view": setup["view"], "option_type": setup["option_type"],
               "spot": round(setup["spot"], 2), "why": why}
        try:
            c = ctx.option(sym, setup["option_type"], setup["spot"])
            row.update(contract=c["symbol"], expiry=c["expiry"], strike=c["strike"], premium=c["ltp"],
                       lot_size=c["lot_size"], oi=c["oi"], volume=c["volume"])
            b = cfg["bot"]["btst"]
            prem = float(c["ltp"] or 0)
            if prem > 0:
                row["stop"] = round(prem * (1 - b["premium_stop_pct"] / 100.0), 2)
                row["target"] = round(prem * (1 + b["target_pct"] / 100.0), 2)
        except BrokerError as exc:
            row["contract_error"] = str(exc)[:120]
        found.append(row)
    return found[:limit]


def crude(broker, cfg, movers_rows):
    c = cfg["bot"]["crude"]
    if not c.get("trading_symbol"):
        return {"configured": False}
    try:
        pct = round(float(broker.day_change_pct(c.get("exchange", "MCX"), "COMMODITY", c["trading_symbol"])), 2)
    except BrokerError as exc:
        return {"configured": True, "error": str(exc)[:120]}
    thr = float(c.get("threshold_pct", 1.0))
    if pct >= thr:
        hint = "Crude up %.1f%%: weak for %s; better for %s" % (pct, ", ".join(c["consumers"]), ", ".join(c["producers"]))
    elif pct <= -thr:
        hint = "Crude down %.1f%%: good for %s; weak for %s" % (abs(pct), ", ".join(c["consumers"]), ", ".join(c["producers"]))
    else:
        hint = "Crude flat (%.1f%%): no oil tilt today" % pct
    linked = {r["symbol"]: r["change_pct"] for r in movers_rows if r["symbol"] in c["consumers"] + c["producers"]}
    return {"configured": True, "change_pct": pct, "hint": hint, "linked": linked}


def parse_rss(xml_text, limit=NEWS_MAX):
    """Headlines from an RSS document: [{title, source, link, published}]."""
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


def _fetch(url):
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (research bot)"})
    with urlopen(req, timeout=NEWS_TIMEOUT) as resp:
        return resp.read(2_000_000).decode("utf-8", "replace")


def build(broker, cfg, now, fetch=None):
    names = universe(cfg)
    mv = movers(broker, names)
    report = {"at": now.strftime("%Y-%m-%d %H:%M"), "indices": indices(broker),
              "gainers": mv[:8], "losers": list(reversed(mv[-8:])) if mv else [],
              "picks": [], "crude": crude(broker, cfg, mv), "news": news(fetch=fetch)}
    if now.time() >= dtime(13, 0):
        report["picks"] = picks(broker, cfg, now, names)
    return report


def connect(cfg):
    """A Groww broker from the server's keys, or None when there are none."""
    load_dotenv()
    creds = Credentials()
    if not creds.present:
        return None
    from .groww_broker import GrowwBroker, connect_client
    return GrowwBroker(connect_client(creds), cfg["bot"]["max_orders_per_sec"])


def run_once(broker, cfg=None, now=None):
    cfg = cfg or load_config()
    now = now or now_ist()
    report = build(broker, cfg, now)
    store.write_json(RESEARCH_FILE, report)
    return report


def main():
    log = get_logger()
    broker = None
    while True:
        now = now_ist()
        try:
            cfg = load_config()
            if broker is None:  # log in once and reuse the session; log in again only after a failure
                broker = connect(cfg)
            if broker is None:
                store.write_json(RESEARCH_FILE, {"at": now.strftime("%Y-%m-%d %H:%M"),
                                                 "error": "No Groww login on the server yet"})
            else:
                run_once(broker, cfg, now)
        except Exception as exc:  # keep the loop alive; the dashboard shows the last good report
            log.warning("research failed: %s", exc)
            broker = None
        market = now.weekday() < 5 and dtime(9, 10) <= now.time() <= dtime(15, 35)
        time.sleep(REFRESH_SEC if market else IDLE_SEC)


if __name__ == "__main__":
    main()
