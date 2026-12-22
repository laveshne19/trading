"""Trade requests from the dashboard, carried out by the running bot.

The dashboard never talks to Groww itself. Each button press writes one small
JSON file into data/bot/<mode>/requests/; the bot picks it up on its next tick
(every ~20 s), checks it, and runs it through the same risk gate and order
manager as its own trades, so every manual entry gets an exchange stop and
counts against the same Rs-per-trade, Rs-per-day and trades-per-day limits.

Actions:
  buy           {symbol, qty, stop, target, hold}   bought at market, exchange stop placed
  exit          {tag}                               close one bot position now
  stop_to_cost  {tag}                               move a winner's stop to its entry

A request older than REQUEST_TTL_SEC is dropped unread, so a page left open
cannot fire a stale order later. Each file is deleted once handled.
"""

import json
import os
import re
import time
import uuid

from .. import store
from .strategies.base import Signal

REQUEST_TTL_SEC = 120
ACTIONS = ("buy", "exit", "stop_to_cost")
SYMBOL_RE = re.compile(r"^[A-Z0-9&_-]{2,40}$")
TAG_RE = re.compile(r"^[A-Z0-9]{4,32}$")
OPTION_RE = re.compile(r"^([A-Z&-]+?)\d{2}[A-Z0-9]{3,5}?(\d+(?:\.\d+)?)(CE|PE)$")


def requests_dir(mode):
    path = store.path_of("bot/%s/requests" % mode)
    path.mkdir(parents=True, exist_ok=True)
    return path


def validate(req):
    """Return a cleaned request, or raise ValueError with a reason a person can read."""
    action = req.get("action")
    if action not in ACTIONS:
        raise ValueError("unknown action")
    if action in ("exit", "stop_to_cost"):
        tag = str(req.get("tag") or "").strip()
        if not TAG_RE.fullmatch(tag):
            raise ValueError("bad position id")
        return {"action": action, "tag": tag}
    symbol = str(req.get("symbol") or "").strip().upper()
    if not SYMBOL_RE.fullmatch(symbol):
        raise ValueError("enter the Groww trading symbol, e.g. LAURUSLABS26DEC2900CE")
    try:
        qty = int(float(req.get("qty") or 0))
        stop = float(req.get("stop") or 0)
        target = float(req.get("target") or 0)
    except (TypeError, ValueError):
        raise ValueError("qty, stop and target must be numbers")
    if qty <= 0:
        raise ValueError("qty must be at least one lot")
    if stop <= 0 or target <= 0:
        raise ValueError("a stop and a target are both required")
    if target <= stop:
        raise ValueError("for a buy, the target must be above the stop")
    hold = req.get("hold") if req.get("hold") in ("intraday", "overnight") else "intraday"
    return {"action": "buy", "symbol": symbol, "qty": qty, "stop": round(stop, 2),
            "target": round(target, 2), "hold": hold}


def submit(mode, req):
    """Validate and queue one request. Returns its id; raises ValueError when invalid."""
    clean = validate(req)
    clean["id"] = uuid.uuid4().hex[:12]
    clean["created"] = time.time()
    folder = requests_dir(mode)
    tmp = folder / (".%s.tmp" % clean["id"])
    tmp.write_text(json.dumps(clean), encoding="utf-8")
    os.replace(tmp, folder / ("%s.json" % clean["id"]))
    return clean["id"]


def take_pending(mode, now_ts=None):
    """Read and remove every queued request, oldest first. Stale or unreadable ones are marked."""
    now_ts = now_ts or time.time()
    out = []
    for path in sorted(requests_dir(mode).glob("*.json"), key=lambda p: p.stat().st_mtime):
        try:
            req = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            req = {"action": "unreadable"}
        try:
            path.unlink()
        except OSError:
            pass
        req["stale"] = now_ts - float(req.get("created") or 0) > REQUEST_TTL_SEC
        out.append(req)
    return out


def underlying_of(symbol):
    m = OPTION_RE.match(symbol)
    return m.group(1) if m else symbol


def to_signal(req, entry, lot_size):
    """A dashboard buy as a Signal the risk gate understands (always a BUY)."""
    symbol = req["symbol"]
    is_option = bool(OPTION_RE.match(symbol))
    return Signal(
        strategy="manual", underlying=underlying_of(symbol), symbol=symbol, exchange="NSE",
        segment="FNO" if is_option else "CASH", kind="OPT" if is_option else "EQ", side="BUY",
        entry=float(entry), stop=req["stop"], target=req["target"],
        reason="manual buy from the dashboard", lot_size=int(lot_size or 1),
        product="NRML" if (is_option or req["hold"] == "overnight") else "MIS", hold=req["hold"],
        meta={"requested_qty": req["qty"], "request_id": req.get("id")})


def lot_size_for(broker, symbol):
    """Lot size from the broker when it can tell (Groww), else None."""
    finder = getattr(broker, "_lot_size", None)
    if finder is None:
        return None
    try:
        return int(finder(symbol))
    except Exception:  # broker errors and odd payloads alike: the caller falls back to the typed qty
        return None
