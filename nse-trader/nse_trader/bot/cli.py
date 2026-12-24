"""`python3 nse.py bot ...`: run, status, flatten, kill, backtest.

  bot run [--live] [--yes-live] [--once]   trade through the day (paper unless --live)
  bot status [--live]                      limits, today's P&L, open positions
  bot flatten [--live]                     close every position the bot opened
  bot kill [--flatten | --off]             stop new orders (and optionally close all)
  bot backtest --strategy orb|btst|gap --days 60 [--data-dir DIR]
"""

import json
import sys

from .. import config as config_mod
from ..clock import now_ist, today_str
from .backtest import FileData, backtest_btst, backtest_gap, backtest_orb, fetch_history, report
from .broker import BrokerError, PaperBroker
from .creds import Credentials, load_dotenv
from .runner import Bot
from .state import kill_status, set_kill

PAPER_BROKER_FILE = "bot/paper/broker.json"


def live_problems(args, cfg, creds):
    """Every reason live trading may not start. Empty list means all three gates are open."""
    problems = []
    if not getattr(args, "live", False):
        problems.append("--live flag not given")
    if not cfg["bot"].get("live_enabled"):
        problems.append("bot.live_enabled is false in data/config.json "
                        "(set it with: python3 nse.py config set bot.live_enabled true)")
    if not creds.present:
        problems.append("no Groww credentials in .env (see nse-trader/.env.example)")
    return problems


def confirm_live(state, cfg, now, yes_live=False, ask=input, out=print):
    """Show the limits and ask for today's phrase once a day. Returns True when confirmed."""
    day = today_str(now)
    if state.confirmed_live == day:
        return True
    b = cfg["bot"]
    out("LIVE TRADING on your Groww account. Real money.")
    out("  max loss per trade  Rs %s" % b["max_loss_per_trade_inr"])
    out("  max loss per day    Rs %s" % b["max_daily_loss_inr"])
    out("  max entries per day %s" % b["max_trades_per_day"])
    out("  strategies          %s" % ", ".join(b["strategies"]))
    out("  intraday square-off %s; BTST exit by %s next morning" % (b["square_off"], b["btst"]["exit_by"]))
    out("No strategy guarantees a profit. Every entry gets an exchange stop that is only ever tightened.")
    if not yes_live:
        phrase = "LIVE %s" % day
        if ask("Type '%s' to start: " % phrase).strip() != phrase:
            return False
    state.confirmed_live = day
    state.save()
    return True


def _data_source(args, creds, cfg):
    if getattr(args, "data_dir", None):
        data = FileData(args.data_dir)
        data.now = now_ist(args.now)
        return data
    if creds.present:
        from .groww_broker import GrowwBroker, connect_client
        return GrowwBroker(connect_client(creds), cfg["bot"]["max_orders_per_sec"])
    return None


def make_broker(args, cfg, need_data=True):
    """(broker, mode). Live only when all three gates are open; paper otherwise."""
    load_dotenv()
    creds = Credentials()
    if getattr(args, "live", False):
        problems = live_problems(args, cfg, creds)
        if args.action in ("flatten", "status"):  # closing and reading are never blocked by live_enabled
            problems = [p for p in problems if "live_enabled" not in p]
        if problems:
            raise SystemExit("live trading not started:\n  - " + "\n  - ".join(problems))
        from .groww_broker import GrowwBroker, connect_client
        return GrowwBroker(connect_client(creds), cfg["bot"]["max_orders_per_sec"]), "live"
    data = _data_source(args, creds, cfg) if need_data else None
    if need_data and data is None:
        raise SystemExit("paper trading needs prices: put Groww credentials in nse-trader/.env "
                         "(used read-only in paper mode) or pass --data-dir with candle files")
    return PaperBroker(data, cfg["bot"]["paper"]["slippage_pct"], cfg["bot"]["capital_inr"],
                       state_file=PAPER_BROKER_FILE), "paper"


def cmd_bot(args):
    cfg = config_mod.load()
    problems = config_mod.validate(cfg)
    if problems:
        raise SystemExit("fix your config first: " + "; ".join(problems))
    now = now_ist(args.now)
    action = args.action
    if action == "kill":
        mode = None if args.off else ("flatten" if args.flatten else "stop")
        set_kill(mode)
        print("kill switch %s" % (mode or "OFF"))
        if mode == "flatten":
            print("a running bot closes its positions at its next tick; if no bot is running, use `bot flatten`")
        return
    if action == "backtest":
        return _backtest(args, cfg, now)
    if action == "status" and not args.live:
        bot = Bot(PaperBroker(None), cfg, "paper", strategies=[])
        print(json.dumps(bot.status(now), indent=2))
        return
    broker, mode = make_broker(args, cfg, need_data=action in ("run", "flatten", "status"))
    bot = Bot(broker, cfg, mode, clock=(lambda: now_ist(args.now)) if args.now else None)
    if action == "status":
        out = bot.status(now)
        out["broker_positions"] = broker.positions()
        out["available_margin_inr"] = broker.available_margin()
        print(json.dumps(out, indent=2, default=str))
    elif action == "flatten":
        print(json.dumps(bot.flatten(now), indent=2, default=str))
    elif action == "run":
        if mode == "live" and not confirm_live(bot.state, cfg, now, args.yes_live):
            raise SystemExit("not confirmed: no orders sent")
        print("bot running in %s mode (kill switch: %s)" % (mode.upper(), kill_status() or "off"))
        if args.once:
            bot.reconcile(now)
            print(json.dumps(bot.tick(now), indent=2, default=str))
        else:
            print(bot.run())


def _backtest(args, cfg, now):
    load_dotenv()
    creds = Credentials()
    if args.data_dir:
        source = FileData(args.data_dir)
    elif creds.present:
        from .groww_broker import BACKTEST_CANDLE_WAITS, GrowwBroker, connect_client
        source = GrowwBroker(connect_client(creds), cfg["bot"]["max_orders_per_sec"],
                             candle_waits=BACKTEST_CANDLE_WAITS)
    else:
        raise SystemExit("backtest needs candles: --data-dir DIR (SYMBOL-5m.json, SYMBOL-1d.json) or Groww credentials")
    if args.symbols:
        names = args.symbols.split(",")
    elif args.strategy == "gap":
        names = cfg["bot"]["gap"]["watchlist"]
    else:
        names = cfg["bot"]["%s_watchlist" % args.strategy]
    lots = dict((kv.split("=")[0].upper(), int(kv.split("=")[1])) for kv in (args.lot_size or []))
    data = {}
    for sym in names:
        try:
            data[sym] = fetch_history(source, sym, args.days, now)
        except BrokerError as exc:
            print("skip %s: %s" % (sym, exc), file=sys.stderr)
    market = None
    tcfg = cfg["bot"].get("trend_filter") or {}
    if args.strategy == "orb" and tcfg.get("enabled"):
        try:
            market = fetch_history(source, tcfg.get("market_symbol", "NIFTY"), args.days, now)
        except BrokerError as exc:
            print("no market data for the trend filter: %s" % exc, file=sys.stderr)
    if args.strategy == "orb":
        trades = backtest_orb(cfg, {s: d[0] for s, d in data.items()}, {s: d[1] for s, d in data.items()}, market)
    elif args.strategy == "gap":
        trades = backtest_gap(cfg, data, lot_sizes=lots)
    else:
        trades = backtest_btst(cfg, data, args.atm_premium_pct, theta_pct=args.theta_pct, lot_sizes=lots)
    result = report(trades)
    result.update(strategy=args.strategy, days=args.days, symbols=sorted(data),
                  trend_filter=bool(tcfg.get("enabled")), market_data=bool(market and market[0]))
    if args.trades:
        result["trade_list"] = trades
    print(json.dumps(result, indent=2))


def add_parser(sub, common):
    b = common(sub.add_parser("bot", help="automated trading (paper by default)"))
    b.add_argument("action", choices=["run", "status", "flatten", "kill", "backtest"])
    b.add_argument("--live", action="store_true", help="trade the real Groww account (needs bot.live_enabled + .env)")
    b.add_argument("--yes-live", action="store_true", help="skip the daily typed confirmation (scheduled runs)")
    b.add_argument("--once", action="store_true", help="run a single tick and exit")
    b.add_argument("--data-dir", help="candle files for paper replay / backtest")
    b.add_argument("--flatten", action="store_true", help="with kill: also close all bot positions")
    b.add_argument("--off", action="store_true", help="with kill: switch the kill switch off")
    b.add_argument("--strategy", choices=["orb", "btst", "gap"], default="btst")
    b.add_argument("--days", type=int, default=60)
    b.add_argument("--symbols", help="comma-separated, default: the strategy's watchlist")
    b.add_argument("--lot-size", action="append", help="SYMBOL=N for BTST sizing, repeatable")
    b.add_argument("--atm-premium-pct", type=float, default=1.0, help="BTST model: ATM premium as %% of spot")
    b.add_argument("--theta-pct", type=float, default=5.0, help="BTST model: overnight decay, %% of premium")
    b.add_argument("--trades", action="store_true", help="backtest: include every trade")
    b.set_defaults(fn=cmd_bot)
    return b

