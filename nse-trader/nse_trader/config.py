"""The user's trading rules, in rupees and IST.

Defaults are deliberately small. The user sets their own numbers once with
`config init` / by editing data/config.json; anything missing falls back to
these values so an old config never breaks a newer tool.
"""

import copy

from . import store

DEFAULTS = {
    "capital_inr": 150000,
    "max_loss_per_trade_inr": 1500,
    "max_daily_loss_inr": 3000,
    "max_trades_per_day": 3,
    "min_reward_risk": 1.5,
    "no_entries_before": "09:30",
    "no_entries_after": "14:30",
    "flat_by": "15:10",
    "max_capital_per_trade_pct": 50,
    "max_order_value_inr": 300000,
    "max_lots_per_order": 10,
    "allow": {
        "equity_intraday": True,
        "futures": False,
        "options_buy": True,
        "options_sell": False,
    },
    "expiry_day_no_option_buys_after": "13:00",
    "min_option_premium": 5.0,
    "max_option_stop_pct": 40,
    "tick_size": 0.05,
    "max_signal_age_min": 15,
    "blocked": [],
}

CONFIG_FILE = "config.json"


def merged(user):
    cfg = copy.deepcopy(DEFAULTS)
    for key, value in (user or {}).items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key].update(value)
        else:
            cfg[key] = value
    return cfg


def load():
    return merged(store.read_json(CONFIG_FILE, {}))


def save(cfg):
    return store.write_json(CONFIG_FILE, cfg)


def validate(cfg):
    """Return a list of problems; empty means the config is usable."""
    problems = []
    for key in ("capital_inr", "max_loss_per_trade_inr", "max_daily_loss_inr"):
        if not isinstance(cfg.get(key), (int, float)) or cfg[key] <= 0:
            problems.append("%s must be a positive number" % key)
    if cfg.get("max_daily_loss_inr", 0) < cfg.get("max_loss_per_trade_inr", 0):
        problems.append("max_daily_loss_inr is below max_loss_per_trade_inr")
    if not isinstance(cfg.get("max_trades_per_day"), int) or cfg["max_trades_per_day"] < 1:
        problems.append("max_trades_per_day must be a whole number, 1 or more")
    if cfg.get("min_reward_risk", 0) <= 0:
        problems.append("min_reward_risk must be above 0")
    if not 0 < cfg.get("max_option_stop_pct", 0) <= 100:
        problems.append("max_option_stop_pct must be between 0 and 100")
    return problems
