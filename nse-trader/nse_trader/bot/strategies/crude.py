"""Crude-oil correlation filter. A bias on other setups, never an entry by itself.

When MCX crude is down more than threshold_pct on the day, oil CONSUMERS
(airlines, paints, oil marketing companies) tend to be bid and PRODUCERS
offered: only long views on consumers and short views on producers pass.
When crude is up more than threshold_pct, the reverse. Names on neither list,
and every name on a quiet crude day, pass unchanged. The link is a tendency,
not a law: it filters out trades that fight it, it does not create trades.
"""

LONG, SHORT = "long", "short"


def bias_for(underlying, crude_change_pct, crude_cfg):
    """The view crude favours for this name: 'long', 'short' or None (no opinion)."""
    if crude_change_pct is None:
        return None
    limit = float(crude_cfg.get("threshold_pct", 1.0))
    name = underlying.upper()
    consumer = name in [s.upper() for s in crude_cfg.get("consumers", [])]
    producer = name in [s.upper() for s in crude_cfg.get("producers", [])]
    if not (consumer or producer):
        return None
    if crude_change_pct <= -limit:
        return LONG if consumer else SHORT
    if crude_change_pct >= limit:
        return SHORT if consumer else LONG
    return None


def allows(signal, crude_change_pct, crude_cfg):
    """(ok, note). Blocks only a signal whose view fights a clear crude move."""
    favoured = bias_for(signal.underlying, crude_change_pct, crude_cfg)
    view = signal.meta.get("view")
    if favoured is None or view is None:
        return True, ""
    if view == favoured:
        return True, "crude %+.2f%% supports a %s view on %s" % (crude_change_pct, view, signal.underlying)
    return False, "crude %+.2f%% argues against a %s view on %s" % (crude_change_pct, view, signal.underlying)
