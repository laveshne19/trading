"""Picking an option strike from the spot price."""

from .signals import LONG

# NSE strike steps for the index contracts. Stocks vary: pass --step.
INDEX_STEPS = {"NIFTY": 50, "BANKNIFTY": 100, "FINNIFTY": 50, "MIDCPNIFTY": 25, "SENSEX": 100, "BANKEX": 100}


def strike_step(underlying, step=None):
    if step:
        return float(step)
    key = underlying.upper().replace(" ", "")
    key = {"NIFTY50": "NIFTY", "NIFTYBANK": "BANKNIFTY"}.get(key, key)
    if key not in INDEX_STEPS:
        raise ValueError("no known strike step for %s: pass --step" % underlying)
    return float(INDEX_STEPS[key])


def pick_strike(spot, step, direction, moneyness="atm"):
    """ATM, one strike in the money (itm1) or one out of the money (otm1)."""
    atm = round(spot / step) * step
    option_type = "CE" if direction == LONG else "PE"
    shift = {"atm": 0, "itm1": -1, "otm1": 1}.get(moneyness)
    if shift is None:
        raise ValueError("moneyness must be atm, itm1 or otm1")
    # for a call, in the money is a LOWER strike; for a put, a HIGHER one
    strike = atm + shift * step if option_type == "CE" else atm - shift * step
    strike = int(strike) if float(strike).is_integer() else strike
    return {"strike": strike, "option_type": option_type, "atm": int(atm) if float(atm).is_integer() else atm}
