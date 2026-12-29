"""The trade journal: every approval, fill and exit, in order.

data/journal.json is a list of events. Each trade has an id (a fingerprint
of the exact order), so a fill or exit can only be recorded against an order
the user approved. Today's counts, open positions and realised P&L are all
worked out from this one list.
"""

import hashlib
import json

from . import store

JOURNAL_FILE = "journal.json"

FINGERPRINT_KEYS = ("symbol", "underlying", "segment", "side", "qty", "lot_size", "entry", "limit_price",
                    "stop", "target", "kind", "expiry", "max_loss_inr", "outlay_inr", "created")


def fingerprint(order):
    core = {k: order.get(k) for k in FINGERPRINT_KEYS}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:12]


def load(name=JOURNAL_FILE):
    return store.read_json(name, [])


def append(event, name=JOURNAL_FILE):
    """Add one event. `name` lets the paper-trading bot keep its own journal."""
    events = load(name)
    events.append(event)
    store.write_json(name, events)
    return event


def on_day(events, day):
    return [e for e in events if str(e.get("at", "")).startswith(day)]


def trades(events):
    """id -> {order, approved, filled, exit} built from the event list."""
    out = {}
    for e in events:
        tid = e.get("id")
        if not tid:
            continue
        t = out.setdefault(tid, {"id": tid})
        kind = e.get("event")
        if kind == "approved":
            t["order"] = e["order"]
            t["approved_at"] = e["at"]
        elif kind == "filled":
            t["fill_price"] = e["price"]
            t["fill_qty"] = e["qty"]
            t["filled_at"] = e["at"]
        elif kind == "exited":
            t["exit_price"] = e["price"]
            t["exit_reason"] = e.get("reason", "")
            t["exited_at"] = e["at"]
            t["pnl_inr"] = e.get("pnl_inr")
        elif kind == "declined":
            t["declined_at"] = e["at"]
    return out


def pnl(order, fill_price, exit_price, qty):
    """Gross P&L before charges. Long (BUY) gains when price rises."""
    sign = 1 if order["side"] == "BUY" else -1
    return round(sign * (exit_price - fill_price) * qty, 2)


def _open_risk(trade):
    """Loss if an open trade stops out, from its actual fill and quantity."""
    o = trade["order"]
    return abs(trade.get("fill_price", o["entry"]) - o["stop"]) * trade.get("fill_qty", o["qty"])


def day_summary(events, day):
    ts = trades(events)
    entries = [t for t in ts.values() if str(t.get("filled_at", "")).startswith(day)]
    open_ = [t for t in ts.values() if "fill_price" in t and "exit_price" not in t]
    realised = sum(t.get("pnl_inr") or 0 for t in ts.values() if str(t.get("exited_at", "")).startswith(day))
    open_risk = sum(_open_risk(t) for t in open_ if "order" in t)
    approved_unfilled = [t for t in ts.values()
                         if str(t.get("approved_at", "")).startswith(day)
                         and "fill_price" not in t and "declined_at" not in t]
    return {
        "entries": len(entries),
        "open": open_,
        "realised_pnl_inr": round(realised, 2),
        "open_risk_inr": round(open_risk, 2),
        "approved_unfilled": approved_unfilled,
    }
