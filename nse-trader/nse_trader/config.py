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
    # the automated bot (python3 nse.py bot ...). Paper trading unless live_enabled
    # is true AND --live is passed AND Groww credentials are in .env.
    "bot": {
        "live_enabled": False,
        "max_loss_per_trade_inr": 3000,
        "max_daily_loss_inr": 5000,
        "max_trades_per_day": 5,
        "capital_inr": 100000,
        # most money the bot may have in open trades at once (stock value or option premium)
        "max_open_value_inr": 100000,
        # no fixed profit target: winners run, and the trailing stop takes the exit
        "let_profits_run": True,
        "strategies": ["orb", "btst"],
        "orb_watchlist": ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "SBIN", "TCS",
                          "INDIGO", "BPCL", "ONGC", "ASIANPAINT"],
        "btst_watchlist": ["NIFTY", "BANKNIFTY", "RELIANCE", "HDFCBANK", "ICICIBANK", "SBIN",
                           "INFY", "INDIGO", "BPCL", "HINDPETRO", "IOC", "ONGC", "ASIANPAINT"],
        "intraday_entry_from": "09:30",
        "intraday_entry_to": "14:30",
        "square_off": "15:10",
        "min_reward_risk": 1.5,
        "poll_seconds": 20,
        "max_orders_per_sec": 2,
        "fill_timeout_sec": 20,
        "option_stop_limit_buffer_pct": 5.0,
        "option_stop_grace_sec": 30,
        "trail": {"breakeven_at_r": 1.0, "trail_by_r": 1.0},
        # trade only with Nifty's direction and the stock's daily trend
        "trend_filter": {"enabled": True, "ema_days": 20, "market_symbol": "NIFTY",
                         "market_threshold_pct": 0.25},
        # options: once the premium is up at_pct, the stop locks keep_pct profit; it then trails
        "profit_lock": {"at_pct": 12.0, "keep_pct": 5.0},
        # entry limits: options buy this far under the live price, stocks never chase past the signal
        "option_entry_discount_pct": 2.0,
        "stock_entry": "limit",
        "holidays": [],
        # opening gap on the indices: overnight news shows up as a gap; ride it while it holds
        "gap": {
            "watchlist": ["NIFTY", "BANKNIFTY"],
            "entry_from": "09:20",
            "entry_to": "09:45",
            "gap_pct": 0.5,
            "premium_stop_pct": 30,
            "target_pct": 150,
            "max_premium_inr": 400,
        },
        "btst": {
            "scan_from": "15:00",
            "entry_from": "15:15",
            "entry_to": "15:25",
            "exit_from": "09:15",
            "exit_by": "09:45",
            "range_pct": 20,
            "ema_days": 20,
            "premium_stop_pct": 30,
            "target_pct": 45,
            "overnight_risk_pct": 50,
            "min_oi": 50000,
            "min_volume": 5000,
            "max_premium_inr": 400,
        },
        "crude": {
            "exchange": "MCX",
            "trading_symbol": "",
            "groww_symbol": "",
            "threshold_pct": 1.0,
            "consumers": ["INDIGO", "ASIANPAINT", "BERGEPAINT", "BPCL", "HINDPETRO", "IOC", "PIDILITIND"],
            "producers": ["ONGC", "OIL"],
        },
        "paper": {"slippage_pct": 0.1},
    },
}

CONFIG_FILE = "config.json"


def _deep_merge(base, override):
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def merged(user):
    """Defaults with the user's values on top, nested sections merged key by key."""
    return _deep_merge(DEFAULTS, user)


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
    bot = cfg.get("bot") or {}
    for key in ("max_loss_per_trade_inr", "max_daily_loss_inr", "capital_inr"):
        if not isinstance(bot.get(key), (int, float)) or bot[key] <= 0:
            problems.append("bot.%s must be a positive number" % key)
    if bot.get("max_daily_loss_inr", 0) < bot.get("max_loss_per_trade_inr", 0):
        problems.append("bot.max_daily_loss_inr is below bot.max_loss_per_trade_inr")
    if not isinstance(bot.get("max_trades_per_day"), int) or bot.get("max_trades_per_day", 0) < 1:
        problems.append("bot.max_trades_per_day must be a whole number, 1 or more")
    if not 0 < bot.get("max_orders_per_sec", 0) <= 5:
        problems.append("bot.max_orders_per_sec must be above 0 and at most 5 (exchange limit is 10/sec)")
    return problems
