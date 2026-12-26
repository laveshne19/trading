"""Free public price feed (Yahoo Finance chart API) for the dashboard's research.

Used because Groww serves market data only with a paid Trading API subscription
("Access forbidden" without one). Read-only, no login, no account data. Prices
can lag the exchange by up to about a minute, so the bot never trades on them:
they are for the dashboard's live view and analysis only.

Two calls:
  spark(symbols)  last price, previous close and today's 5-minute closes for many
                  symbols in one request (live ticker, every ~30 s)
  chart(symbol)   OHLCV bars for one symbol: today's 5-minute bars or daily bars
"""

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from urllib.request import Request, urlopen

from ..candles import Bar

BASE = "https://query1.finance.yahoo.com"
TIMEOUT = 12
SPARK_BATCH = 20
IST = timezone(timedelta(hours=5, minutes=30))
SPECIAL = {"NIFTY": "^NSEI", "BANKNIFTY": "^NSEBANK", "INDIAVIX": "^INDIAVIX", "BRENT": "BZ=F",
           "USDINR": "INR=X", "SPFUT": "ES=F", "NIKKEI": "^N225"}


def ysym(symbol):
    return SPECIAL.get(symbol, symbol + ".NS")


def _get(url, fetch=None):
    if fetch:
        return json.loads(fetch(url))
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)", "Accept": "application/json"})
    with urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read(5_000_000).decode("utf-8", "replace"))


def _clean(values):
    return [v for v in (values or []) if v is not None]


def _spark_entries(payload):
    """Yield (yahoo_symbol, meta, timestamps, closes) from either spark response shape."""
    if isinstance(payload, dict) and "spark" in payload:
        for item in (payload["spark"] or {}).get("result") or []:
            for resp in item.get("response") or []:
                quote_ = ((resp.get("indicators") or {}).get("quote") or [{}])[0]
                yield item.get("symbol"), resp.get("meta") or {}, resp.get("timestamp") or [], quote_.get("close") or []
        return
    if isinstance(payload, dict):
        for sym, body in payload.items():
            if isinstance(body, dict) and "close" in body:
                meta = {"chartPreviousClose": body.get("chartPreviousClose"),
                        "previousClose": body.get("previousClose")}
                yield sym, meta, body.get("timestamp") or [], body.get("close") or []


def spark(symbols, fetch=None):
    """{symbol: {last, prev_close, change_pct, closes}} for our symbols; missing ones are left out."""
    back = {ysym(s): s for s in symbols}
    out = {}
    ys = list(back)
    for i in range(0, len(ys), SPARK_BATCH):
        chunk = ys[i:i + SPARK_BATCH]
        url = "%s/v8/finance/spark?symbols=%s&range=1d&interval=5m" % (BASE, ",".join(quote(s, safe="") for s in chunk))
        try:
            payload = _get(url, fetch)
        except Exception:  # one failed batch should not blank the rest
            continue
        for ysym_, meta, _, closes in _spark_entries(payload):
            sym = back.get(ysym_)
            closes = _clean(closes)
            if not sym or not closes:
                continue
            last = float(meta.get("regularMarketPrice") or closes[-1])
            prev = meta.get("chartPreviousClose") or meta.get("previousClose")
            row = {"last": round(last, 2), "closes": [round(float(c), 2) for c in closes[-78:]]}
            if prev:
                row["prev_close"] = round(float(prev), 2)
                row["change_pct"] = round((last / float(prev) - 1) * 100, 2)
            out[sym] = row
    return out


def chart(symbol, range_="1d", interval="5m", fetch=None):
    """(bars, meta) for one symbol. Bars are candles.Bar in IST, gaps skipped."""
    url = "%s/v8/finance/chart/%s?range=%s&interval=%s" % (BASE, quote(ysym(symbol), safe=""), range_, interval)
    payload = _get(url, fetch)
    result = ((payload.get("chart") or {}).get("result") or [None])[0] or {}
    q = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    bars = []
    for i, ts in enumerate(result.get("timestamp") or []):
        try:
            o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        except (KeyError, IndexError):
            continue
        if None in (o, h, l, c):
            continue
        vol = (q.get("volume") or [0] * (i + 1))[i] or 0
        start = datetime.fromtimestamp(ts, IST).replace(tzinfo=None)
        bars.append(Bar(start, float(o), float(h), float(l), float(c), float(vol)))
    return bars, result.get("meta") or {}
