"""One-shot check of the Groww market-data calls the research panel uses.

Prints the shape (keys and a short sample) of each response, or its error, to the
server log. Market data only: no orders, no account data, secrets redacted.
Run: python -m nse_trader.bot.probe
"""

import json
from datetime import datetime, timedelta

from .creds import Credentials, load_dotenv, redact


def show(name, fn):
    try:
        r = fn()
        text = json.dumps(r, default=str)
        print("PROBE %s OK %s" % (name, redact(text[:700])), flush=True)
    except Exception as exc:  # report every failure; this is a diagnostic
        print("PROBE %s ERR %s" % (name, redact(str(exc))[:300]), flush=True)


def main():
    load_dotenv()
    creds = Credentials()
    if not creds.present:
        print("PROBE no creds", flush=True)
        return
    from .groww_broker import connect_client
    c = connect_client(creds)
    end = datetime.now()
    fmt = "%Y-%m-%d %H:%M:%S"
    show("quote_RELIANCE", lambda: c.get_quote(trading_symbol="RELIANCE", exchange="NSE", segment="CASH", timeout=10))
    show("quote_NIFTY", lambda: c.get_quote(trading_symbol="NIFTY", exchange="NSE", segment="CASH", timeout=10))
    show("ltp_batch", lambda: c.get_ltp(exchange_trading_symbols=("NSE_RELIANCE", "NSE_NIFTY", "NSE_BANKNIFTY"),
                                        segment="CASH", timeout=10))
    show("ohlc_batch", lambda: c.get_ohlc(exchange_trading_symbols=("NSE_RELIANCE", "NSE_NIFTY"), segment="CASH",
                                          timeout=10))
    show("daily_RELIANCE", lambda: c.get_historical_candles(exchange="NSE", segment="CASH", groww_symbol="NSE-RELIANCE",
                                                            start_time=(end - timedelta(days=10)).strftime(fmt),
                                                            end_time=end.strftime(fmt), candle_interval="1day",
                                                            timeout=10))
    show("daily_NIFTY", lambda: c.get_historical_candles(exchange="NSE", segment="CASH", groww_symbol="NSE-NIFTY",
                                                         start_time=(end - timedelta(days=10)).strftime(fmt),
                                                         end_time=end.strftime(fmt), candle_interval="1day",
                                                         timeout=10))
    exp = {}
    show("expiries_NIFTY", lambda: exp.setdefault("r", c.get_expiries(exchange="NSE", underlying_symbol="NIFTY",
                                                                      timeout=10)))
    try:
        e = sorted(str(x)[:10] for x in (exp["r"].get("expiries") or []) if str(x)[:10] > end.strftime("%Y-%m-%d"))[0]
        show("chain_NIFTY", lambda: c.get_option_chain(exchange="NSE", underlying="NIFTY", expiry_date=e, timeout=10))
    except Exception as exc:  # diagnostic only
        print("PROBE chain skipped %s" % exc, flush=True)


if __name__ == "__main__":
    main()
