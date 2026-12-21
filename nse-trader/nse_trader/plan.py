"""Exit plan and position size, set before the entry.

Three kinds of trade:
  EQ   intraday (MIS) stock, long or short; stop and target on the share price
  FUT  index or stock future, long or short; stop and target on the future
  OPT  buying a call (for a long view) or a put (for a short view). The stop
       and target are on the PREMIUM, worked out from the underlying's stop
       distance times the option's delta, and the stop is capped at
       max_option_stop_pct of the premium.

Selling options is not planned here: a naked short option has open-ended
risk, which this pack does not size.
"""

import math
from datetime import datetime

from .signals import LONG, SHORT

KINDS = ("EQ", "FUT", "OPT")


def round_tick(price, tick, direction):
    """Round to the exchange tick: 'down' or 'up'."""
    steps = price / tick
    steps = math.floor(steps + 1e-9) if direction == "down" else math.ceil(steps - 1e-9)
    return round(steps * tick, 2)


def underlying_stop(signal, rule, entry):
    """Stop on the underlying for a long or short entry."""
    direction = signal["direction"]
    if rule == "or-mid":
        if signal.get("or_mid") is None:
            raise ValueError("or-mid needs an opening-range signal")
        return signal["or_mid"]
    if rule == "or-far":
        level = signal.get("level_low") if direction == LONG else signal.get("level_high")
        if level is None:
            raise ValueError("or-far needs both sides of the range")
        return level
    if rule.startswith("price:"):
        return float(rule.split(":", 1)[1])
    if rule.startswith("pct:"):
        pct = float(rule.split(":", 1)[1]) / 100
        return entry * (1 - pct) if direction == LONG else entry * (1 + pct)
    raise ValueError("stop rule must be or-mid, or-far, price:X or pct:X")


def make_plan(signal, cfg, kind, rr, stop_rule="or-mid", symbol=None, entry=None,
              premium=None, delta=None, lot_size=None, expiry=None, option_type=None,
              strike=None, now=None):
    if kind not in KINDS:
        raise ValueError("kind must be EQ, FUT or OPT")
    if signal.get("status") != "triggered" and entry is None:
        raise ValueError("signal has not triggered; pass --entry to plan ahead")
    direction = signal.get("direction")
    if direction not in (LONG, SHORT):
        raise ValueError("signal has no direction")
    if rr <= 0:
        raise ValueError("reward:risk must be above 0")
    tick = cfg["tick_size"]
    u_entry = float(entry if entry is not None else signal["price"])
    u_stop = underlying_stop(signal, stop_rule, u_entry)

    if direction == LONG and u_stop >= u_entry:
        raise ValueError("stop %.2f is not below the entry %.2f" % (u_stop, u_entry))
    if direction == SHORT and u_stop <= u_entry:
        raise ValueError("stop %.2f is not above the entry %.2f" % (u_stop, u_entry))
    u_risk = abs(u_entry - u_stop)
    if u_risk < u_entry * 0.0005:
        raise ValueError("stop is %.2f away: too tight to survive the spread" % u_risk)

    plan = {
        "created": (now or datetime.now()).strftime("%Y-%m-%d %H:%M"),
        "underlying": signal["symbol"],
        "setup": signal.get("setup"),
        "view": direction,
        "kind": kind,
        "stop_rule": stop_rule,
        "reward_risk": rr,
        "flat_by": cfg["flat_by"],
        "underlying_entry": round(u_entry, 2),
        "underlying_stop": round(u_stop, 2),
    }
    sign = 1 if direction == LONG else -1
    plan["underlying_target"] = round(u_entry + sign * rr * u_risk, 2)

    if kind in ("EQ", "FUT"):
        plan.update({
            "symbol": symbol or signal["symbol"],
            "side": "BUY" if direction == LONG else "SELL",
            "entry": round(u_entry, 2),
            "stop": round_tick(u_stop, tick, "down" if direction == LONG else "up"),
        })
        risk = abs(plan["entry"] - plan["stop"])
        plan["target"] = round_tick(plan["entry"] + sign * rr * risk, tick, "up" if direction == LONG else "down")
        plan["risk_per_unit"] = round(risk, 2)
        plan["lot_size"] = int(lot_size) if kind == "FUT" else 1
        if kind == "FUT" and not lot_size:
            raise ValueError("FUT needs --lot-size")
        if expiry:
            plan["expiry"] = expiry
        return plan

    # OPT: buy a call for a long view, a put for a short view
    if premium is None or premium <= 0:
        raise ValueError("OPT needs --premium (the option's LTP from Groww)")
    if not lot_size:
        raise ValueError("OPT needs --lot-size")
    if not expiry:
        raise ValueError("OPT needs --expiry YYYY-MM-DD")
    want = "CE" if direction == LONG else "PE"
    if option_type and option_type.upper() != want:
        raise ValueError("a %s view is taken with a %s, not a %s" % (direction, want, option_type.upper()))
    d = abs(float(delta)) if delta is not None else 0.5
    if not 0 < d <= 1:
        raise ValueError("delta must be between 0 and 1")
    if premium < cfg["min_option_premium"]:
        raise ValueError("premium %.2f is under the %.2f minimum: too illiquid / lottery-ticket" % (premium, cfg["min_option_premium"]))
    raw_risk = d * u_risk
    cap = premium * cfg["max_option_stop_pct"] / 100
    capped = raw_risk > cap
    p_risk = min(raw_risk, cap)
    stop = round_tick(premium - p_risk, tick, "down")
    if stop <= 0:
        raise ValueError("premium stop works out at or below zero")
    p_risk = round(premium - stop, 2)
    plan.update({
        "symbol": symbol or "%s %s %s" % (signal["symbol"], strike or "", want),
        "option_type": want,
        "strike": strike,
        "expiry": expiry,
        "side": "BUY",
        "entry": round(premium, 2),
        "stop": stop,
        "target": round_tick(premium + rr * p_risk, tick, "up"),
        "risk_per_unit": p_risk,
        "delta_used": d,
        "lot_size": int(lot_size),
        "note": ("premium stop capped at %s%% of premium" % cfg["max_option_stop_pct"]) if capped else "",
    })
    return plan


def size(plan, cfg, available_margin=None):
    """Whole lots/shares inside every limit. Returns (qty_units, lots, decided_by, notes)."""
    risk = plan["risk_per_unit"]
    lot = plan["lot_size"]
    price = plan["entry"]
    by = {}
    by["max loss"] = math.floor(cfg["max_loss_per_trade_inr"] / (risk * lot) + 1e-9)
    budget = cfg["capital_inr"] * cfg["max_capital_per_trade_pct"] / 100
    if plan["kind"] == "OPT":
        by["capital per trade"] = math.floor(budget / (price * lot) + 1e-9)
        if available_margin is not None:
            by["available margin"] = math.floor(available_margin / (price * lot) + 1e-9)
    else:
        by["max order value"] = math.floor(cfg["max_order_value_inr"] / (price * lot) + 1e-9)
    if plan["kind"] in ("OPT", "FUT"):
        by["max lots"] = int(cfg["max_lots_per_order"])
    decided_by = min(by, key=by.get)
    lots = max(by[decided_by], 0)
    notes = []
    if lots == 0:
        notes.append("1 %s risks Rs %.0f at the stop, over your Rs %s max loss"
                     % ("lot" if lot > 1 else "share", risk * lot, cfg["max_loss_per_trade_inr"])
                     if decided_by == "max loss" else "limited to zero by %s" % decided_by)
    return lots * lot, lots, decided_by, notes


def make_order(plan, cfg, available_margin=None, limit_buffer_ticks=0):
    qty, lots, decided_by, notes = size(plan, cfg, available_margin)
    if qty == 0:
        raise ValueError("no size fits: " + "; ".join(notes))
    product = "MIS"
    tick = cfg["tick_size"]
    buffer = limit_buffer_ticks * tick
    limit = plan["entry"] + buffer if plan["side"] == "BUY" else plan["entry"] - buffer
    order = {
        "symbol": plan["symbol"],
        "underlying": plan["underlying"],
        "kind": plan["kind"],
        "segment": "CASH" if plan["kind"] == "EQ" else "FNO",
        "side": plan["side"],
        "product": product,
        "order_type": "LIMIT",
        "limit_price": round(limit, 2),
        "qty": qty,
        "lots": lots if plan["kind"] != "EQ" else None,
        "lot_size": plan["lot_size"],
        "entry": plan["entry"],
        "stop": plan["stop"],
        "target": plan["target"],
        "max_loss_inr": round(plan["risk_per_unit"] * qty, 2),
        "reward_inr": round(abs(plan["target"] - plan["entry"]) * qty, 2),
        "outlay_inr": round(plan["entry"] * qty, 2) if plan["kind"] == "OPT" else None,
        "expiry": plan.get("expiry"),
        "flat_by": plan["flat_by"],
        "sized_by": decided_by,
        "underlying_stop": plan["underlying_stop"],
        "underlying_target": plan["underlying_target"],
        "view": plan["view"],
        "created": plan["created"],
    }
    return order
