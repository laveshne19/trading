"""What the bot remembers between restarts, the kill switch, and order tags.

data/bot/<mode>/state.json holds open and closed positions, every order tag
already sent, the day's halt reason and the date live trading was confirmed.
A tag is a hash of (day, strategy, symbol, purpose), so a restart recomputes
the same tag and finds the order instead of sending a second one.
"""

import hashlib
import json

from .. import journal, store
from . import notify
from .creds import redact

KILL_FILE = "KILL"


def tag_for(day, strategy, symbol, purpose, seq=0):
    """Groww order_reference_id: 16 alphanumeric characters, stable for the same inputs."""
    raw = "%s|%s|%s|%s|%s" % (day, strategy, symbol, purpose, seq)
    return "NT" + hashlib.sha256(raw.encode()).hexdigest()[:14].upper()


# -- kill switch -------------------------------------------------------------

def kill_status():
    """None when off, else 'stop' (no new orders) or 'flatten' (also close all)."""
    path = store.path_of(KILL_FILE)
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8").strip().lower()
    return "flatten" if "flatten" in text else "stop"


def set_kill(mode):
    path = store.path_of(KILL_FILE)
    if mode is None:
        if path.exists():
            path.unlink()
        return None
    path.write_text(mode + "\n", encoding="utf-8")
    return mode


# -- strategy switches (the Algo tab turns each strategy on or off) ----------

STRATEGY_SWITCH_FILE = "bot/strategies_off.json"


def strategies_off():
    """Names of strategies switched off from the dashboard."""
    data = store.read_json(STRATEGY_SWITCH_FILE, [])
    return {str(x) for x in data} if isinstance(data, list) else set()


def set_strategy(name, on):
    off = strategies_off()
    (off.discard if on else off.add)(name)
    store.write_json(STRATEGY_SWITCH_FILE, sorted(off))
    return off


# -- persistent state --------------------------------------------------------

class BotState:
    def __init__(self, mode="paper"):
        self.mode = mode
        self.file = "bot/%s/state.json" % mode
        self.journal_file = journal.JOURNAL_FILE if mode == "live" else "bot/%s/journal.json" % mode
        raw = store.read_json(self.file, {}) or {}
        self.positions = raw.get("positions", {})
        self.tags = raw.get("tags", {})
        self.halted = raw.get("halted", {})
        self.confirmed_live = raw.get("confirmed_live")

    def save(self):
        store.write_json(self.file, {"positions": self.positions, "tags": self.tags, "halted": self.halted,
                                     "confirmed_live": self.confirmed_live})

    def open_positions(self):
        return [p for p in self.positions.values() if p.get("status") == "open"]

    def put(self, position):
        self.positions[position["tag"]] = position
        self.save()

    def remember_tag(self, tag, order_id):
        self.tags[tag] = order_id
        self.save()

    def halt(self, day, reason):
        if day not in self.halted:
            self.halted[day] = reason
            self.save()
            notify.send({"event": "halted", "at": day, "reason": reason})

    # -- journal (reuses nse_trader.journal so `day show` and risk see bot trades) --
    def log(self, at, event, **fields):
        """A decision or order event, appended to the mode's journal (secrets redacted)."""
        record = json.loads(redact(json.dumps(dict(fields, at=at, event=event, source="bot"), default=str)))
        journal.append(record, self.journal_file)
        notify.send(record)
        return record

    def events(self):
        return journal.load(self.journal_file)

    def day_summary(self, day):
        return journal.day_summary(self.events(), day)
