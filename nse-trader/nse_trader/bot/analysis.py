"""Deep analysis of each stock for the dashboard: trend, momentum, room and a score.

Pure functions on candles.Bar lists, no network, so they are easy to test.

score (-100 .. +100), built from:
  trend      price vs daily EMA20 (+/-25), EMA20 vs EMA50 (+/-15), daily supertrend (+/-20)
  momentum   today's change (+/-20) and where price sits in today's range (+/-20)
  stretch    RSI above 75 or below 25 pulls the score back toward 0 (late entries hurt)
verdict: Strong bullish (>=50), Bullish (>=20), Neutral, Bearish (<=-20), Strong bearish (<=-50).
A CALL or PUT idea is offered only when the score agrees AND there is room left
to the 20-day high (calls) or low (puts), or price is breaking out past it.
"""

from datetime import date, timedelta

from ..candles import vwap
from .indicators import ema, supertrend_up

MIN_ROOM_PCT = 1.0
SECTORS = {
    "Banks": ["HDFCBANK", "ICICIBANK", "SBIN", "AXISBANK", "KOTAKBANK", "BANKBARODA", "PNB"],
    "Finance": ["BAJFINANCE", "BAJAJFINSV", "SHRIRAMFIN"],
    "IT": ["INFY", "TCS", "HCLTECH", "WIPRO", "TECHM"],
    "Pharma": ["SUNPHARMA", "CIPLA", "DRREDDY", "DIVISLAB", "LAURUSLABS", "GLENMARK", "AUROPHARMA", "LUPIN"],
    "Oil & Gas": ["RELIANCE", "ONGC", "BPCL", "HINDPETRO", "IOC"],
    "Auto": ["MARUTI", "M&M", "BAJAJ-AUTO", "EICHERMOT", "HEROMOTOCO"],
    "Metals": ["TATASTEEL", "JSWSTEEL", "HINDALCO", "VEDL"],
    "FMCG": ["ITC", "HINDUNILVR", "NESTLEIND", "BRITANNIA"],
    "Capital goods": ["LT", "SIEMENS", "CUMMINSIND", "BEL", "HAL"],
    "Consumer": ["TITAN", "ASIANPAINT", "BERGEPAINT", "PIDILITIND", "TRENT"],
    "Aviation & Telecom": ["INDIGO", "BHARTIARTL"],
}
SECTOR_OF = {s: name for name, syms in SECTORS.items() for s in syms}
UNIVERSE = [s for syms in SECTORS.values() for s in syms]
INDEX_SYMBOLS = ["NIFTY", "BANKNIFTY", "INDIAVIX", "BRENT"]


def rsi(closes, period=14):
    if len(closes) <= period:
        return None
    gains = losses = 0.0
    for a, b in zip(closes[:period], closes[1:period + 1]):
        d = b - a
        gains += max(d, 0)
        losses += max(-d, 0)
    avg_g, avg_l = gains / period, losses / period
    for a, b in zip(closes[period:], closes[period + 1:]):
        d = b - a
        avg_g = (avg_g * (period - 1) + max(d, 0)) / period
        avg_l = (avg_l * (period - 1) + max(-d, 0)) / period
    if avg_l == 0:
        return 100.0
    return round(100 - 100 / (1 + avg_g / avg_l), 1)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def verdict_of(score):
    if score >= 50:
        return "Strong bullish"
    if score >= 20:
        return "Bullish"
    if score <= -50:
        return "Strong bearish"
    if score <= -20:
        return "Bearish"
    return "Neutral"


def analyze(symbol, daily, today, last=None, prev_close=None):
    """One stock's read. daily: completed daily bars (oldest first); today: today's intraday bars."""
    closes = [b.close for b in daily]
    if len(closes) < 25:
        return None
    last = float(last if last is not None else (today[-1].close if today else closes[-1]))
    prev = float(prev_close or closes[-1])
    change = (last / prev - 1) * 100 if prev else 0.0
    hi_d = max([b.high for b in today] + [last]) if today else last
    lo_d = min([b.low for b in today] + [last]) if today else last
    pos = 50.0 if hi_d <= lo_d else (last - lo_d) / (hi_d - lo_d) * 100
    series = closes + [last]
    e20, e50 = ema(series, 20), ema(series, 50)
    r = rsi(series)
    st = supertrend_up(list(daily))
    look = daily[-20:]
    hi20, lo20 = max(b.high for b in look), min(b.low for b in look)
    room_up = (hi20 / last - 1) * 100
    room_down = (1 - lo20 / last) * 100
    vw = vwap(today) if today else None

    score = 0.0
    score += 25 if e20 and last > e20 else -25 if e20 else 0
    score += 15 if e20 and e50 and e20 > e50 else -15 if e20 and e50 else 0
    score += 20 if st is True else -20 if st is False else 0
    score += _clamp(change * 8, -20, 20)
    score += (pos - 50) / 50 * 20
    if r is not None and r > 75:
        score -= 15
    if r is not None and r < 25:
        score += 15
    score = round(_clamp(score, -100, 100))

    notes = []
    if e20:
        notes.append("%s EMA20 %.0f" % ("above" if last > e20 else "below", e20))
    if st is not None:
        notes.append("supertrend %s" % ("up" if st else "down"))
    if r is not None:
        notes.append("RSI %.0f%s" % (r, " overbought" if r > 70 else " oversold" if r < 30 else ""))
    if vw:
        notes.append("%s VWAP %.0f" % ("above" if last > vw else "below", vw))
    side, room = None, None
    if score >= 20:
        if last >= hi20:
            side, room = "CALL", None
            notes.append("breaking a new 20-day high")
        elif room_up >= MIN_ROOM_PCT:
            side, room = "CALL", round(room_up, 1)
            notes.append("%.1f%% room to 20-day high %.0f" % (room_up, hi20))
        else:
            notes.append("only %.1f%% below 20-day high: little room" % room_up)
    elif score <= -20:
        if last <= lo20:
            side, room = "PUT", None
            notes.append("breaking a new 20-day low")
        elif room_down >= MIN_ROOM_PCT:
            side, room = "PUT", round(room_down, 1)
            notes.append("%.1f%% room to 20-day low %.0f" % (room_down, lo20))
        else:
            notes.append("only %.1f%% above 20-day low: little room" % room_down)
    return {"symbol": symbol, "sector": SECTOR_OF.get(symbol, ""), "last": round(last, 2),
            "change_pct": round(change, 2), "range_pos": round(pos), "rsi": r,
            "ema20": round(e20, 2) if e20 else None, "trend": "up" if st else "down" if st is False else "flat",
            "hi20": round(hi20, 2), "lo20": round(lo20, 2), "score": score, "verdict": verdict_of(score),
            "side": side, "room_pct": room, "why": "; ".join(notes)}


def sectors(rows):
    groups = {}
    for r in rows:
        if r.get("sector") and r.get("change_pct") is not None:
            groups.setdefault(r["sector"], []).append(r)
    out = [{"sector": name, "change_pct": round(sum(x["change_pct"] for x in g) / len(g), 2),
            "score": round(sum(x.get("score", 0) for x in g) / len(g)), "count": len(g),
            "leader": max(g, key=lambda x: x["change_pct"])["symbol"]} for name, g in groups.items()]
    return sorted(out, key=lambda s: s["change_pct"], reverse=True)


def breadth(quotes):
    """Advancers/decliners and a 0-100 mood from the live quotes of the stock universe."""
    ch = [q["change_pct"] for s, q in quotes.items() if s not in INDEX_SYMBOLS and q.get("change_pct") is not None]
    if not ch:
        return {"advancers": 0, "decliners": 0, "mood": 50, "label": "No data"}
    adv = sum(1 for c in ch if c > 0)
    dec = sum(1 for c in ch if c < 0)
    mood = round(adv / len(ch) * 100)
    label = "Very bullish" if mood >= 75 else "Bullish" if mood >= 58 else "Very bearish" if mood <= 25 \
        else "Bearish" if mood <= 42 else "Mixed"
    return {"advancers": adv, "decliners": dec, "mood": mood, "label": label}


def monthly_expiry(today):
    """NSE monthly stock-option expiry: last Tuesday of the month; past it (or on the day) the next month's."""
    def last_tuesday(y, m):
        nxt = date(y + (m == 12), m % 12 + 1, 1)
        d = nxt - timedelta(days=1)
        while d.weekday() != 1:
            d -= timedelta(days=1)
        return d
    exp = last_tuesday(today.year, today.month)
    if exp <= today:
        y, m = (today.year + (today.month == 12), today.month % 12 + 1)
        exp = last_tuesday(y, m)
    return exp


def overnight_picks(rows, today, limit=6):
    """BTST ideas: strong score, closing at the edge of the day's range, with room left."""
    out = []
    for r in rows:
        if r["side"] == "CALL" and r["score"] >= 40 and r["range_pos"] >= 75:
            out.append(r)
        elif r["side"] == "PUT" and r["score"] <= -40 and r["range_pos"] <= 25:
            out.append(r)
    out.sort(key=lambda r: abs(r["score"]), reverse=True)
    exp = monthly_expiry(today)
    return [dict(r, expiry=exp.strftime("%d %b"), contract_hint="%s %s ATM %s" % (
        r["symbol"], exp.strftime("%d %b"), "CE" if r["side"] == "CALL" else "PE")) for r in out[:limit]]
