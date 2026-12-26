"""What a strategy is: something that looks at the market and returns signals.

To add a strategy: subclass Strategy, set `name`, implement `scan(ctx)`
returning a list of Signal, and register it in strategies/__init__.py.
A strategy never places orders and never sizes: the risk gate sizes, the
order manager places the entry and its stop.
"""

from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class Signal:
    strategy: str
    underlying: str
    symbol: str          # what is traded (stock, future or option trading symbol)
    exchange: str
    segment: str         # CASH | FNO
    kind: str            # EQ | FUT | OPT
    side: str            # BUY | SELL (entry side)
    entry: float
    stop: float
    target: float
    reason: str
    lot_size: int = 1
    product: str = "MIS"
    hold: str = "intraday"   # intraday | overnight
    expiry: Optional[str] = None
    meta: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


class Strategy:
    name = "base"

    def __init__(self, cfg):
        self.cfg = cfg
        self.bot = cfg["bot"]

    def wants_scan(self, now):
        """Cheap time check before any data is fetched."""
        return True

    def scan(self, ctx):
        raise NotImplementedError
