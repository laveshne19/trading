"""Strategy registry. Add a new strategy class here and name it in config bot.strategies."""

from .btst import BTSTOptions
from .gap import OpeningGap
from .orb import OpeningRangeBreakout

REGISTRY = {cls.name: cls for cls in (OpeningRangeBreakout, BTSTOptions, OpeningGap)}


def build(cfg, names=None):
    names = names or cfg["bot"].get("strategies", [])
    unknown = [n for n in names if n not in REGISTRY]
    if unknown:
        raise ValueError("unknown strategy %s (known: %s)" % (", ".join(unknown), ", ".join(sorted(REGISTRY))))
    return [REGISTRY[n](cfg) for n in names]
