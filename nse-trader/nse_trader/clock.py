"""Time in India and the NSE session.

India has no daylight saving, so IST is a fixed UTC+05:30. Holidays are not
hard-coded: Groww's calendar (resolve_market_time_and_calendar) is the source
of truth and the daily `day start` command records what it said.
"""

from datetime import date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "IST")

MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)


def now_ist(override=None):
    """Current IST time, or the pinned time given as 'YYYY-MM-DD HH:MM'."""
    if override:
        return parse_ist(override)
    return datetime.now(IST).replace(tzinfo=None, microsecond=0)


def parse_ist(text):
    text = text.strip().replace("T", " ")
    if text.endswith("Z"):
        # UTC: move to IST
        return parse_ist(text[:-1]) + IST.utcoffset(None)
    if text[-6:] in ("+05:30",) or text[-5:] == "+0530":
        text = text[:-6] if text[-6] == "+" else text[:-5]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError("expected 'YYYY-MM-DD HH:MM' in IST, got %r" % text)


def parse_hhmm(text):
    hh, mm = text.strip().split(":")[:2]
    return time(int(hh), int(mm))


def today_str(now):
    return now.date().isoformat()


def is_weekday(d):
    return d.weekday() < 5


def market_is_open(now, trading_day=True):
    if not trading_day or not is_weekday(now.date()):
        return False
    return MARKET_OPEN <= now.time() < MARKET_CLOSE


def parse_date(text):
    return date.fromisoformat(text.strip()[:10])
