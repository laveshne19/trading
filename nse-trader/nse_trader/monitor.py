"""Watching open trades: stop, target and the square-off time.

Claude fetches LTPs from Groww (get_ltp) and passes them in. Each open trade
gets one line: HOLD, STOP HIT, TARGET HIT or SQUARE OFF NOW. For an option,
the premium decides; the underlying is shown as context.
"""

from datetime import timedelta

from .clock import parse_hhmm

HOLD, STOP, TARGET, SQUARE_OFF, WARN_TIME = "HOLD", "STOP HIT", "TARGET HIT", "SQUARE OFF NOW", "SQUARE OFF SOON"
NO_PRICE = "NO PRICE"


def status(trade, ltp, now, cfg):
    order = trade["order"]
    fill = trade.get("fill_price", order["entry"])
    qty = trade.get("fill_qty", order["qty"])
    buy = order["side"] == "BUY"
    flat_by = parse_hhmm(order.get("flat_by") or cfg["flat_by"])
    if ltp is not None and ((buy and ltp <= order["stop"]) or (not buy and ltp >= order["stop"])):
        action = STOP
    elif ltp is not None and ((buy and ltp >= order["target"]) or (not buy and ltp <= order["target"])):
        action = TARGET
    elif now.time() >= flat_by:
        action = SQUARE_OFF  # the clock wins even when no price came back
    elif (now + timedelta(minutes=10)).time() >= flat_by:
        action = WARN_TIME
    elif ltp is None:
        action = NO_PRICE
    else:
        action = HOLD
    open_pnl = None
    if ltp is not None:
        open_pnl = round((ltp - fill) * qty if buy else (fill - ltp) * qty, 2)
    return {
        "id": trade["id"],
        "symbol": order["symbol"],
        "action": action,
        "ltp": ltp,
        "fill": fill,
        "stop": order["stop"],
        "target": order["target"],
        "open_pnl_inr": open_pnl,
    }
