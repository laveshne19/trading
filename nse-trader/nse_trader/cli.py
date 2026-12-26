"""Command line: python3 nse-trader/nse.py <command> ...

  config  init|show|set KEY VALUE      your rules (data/config.json)
  day     start|show                   today's session, from Groww's calendar + margin
  signal  --candles FILE --symbol X    ORB / level entry signal (-> data/signal.json)
  strike  --spot X --direction long    which option strike to buy
  plan    --kind OPT|EQ|FUT ...        stop, target, size (-> data/plan.json, data/order.json)
  risk                                 PASS / BLOCK the order (-> data/risk.json)
  ticket  show|approve|fill|exit|cancel|log
  monitor --ltp SYMBOL=PRICE ...       stop / target / square-off on open trades
  bot     run|status|flatten|kill|backtest   automated trading, paper unless --live

Times are IST. --now "YYYY-MM-DD HH:MM" pins the clock for replays and tests.
"""

import argparse
import json
import sys

from . import config as config_mod
from . import journal, store
from .candles import parse_bars
from .clock import now_ist, today_str
from .monitor import status as trade_status
from .options import pick_strike, strike_step
from .plan import make_order, make_plan
from .risk import PASS, check as risk_check
from .signals import LONG, SHORT, check as signal_check
from .tickets import NO, YES, read_reply, render

SESSION_FILE, SIGNAL_FILE, PLAN_FILE, ORDER_FILE, RISK_FILE = (
    "session.json", "signal.json", "plan.json", "order.json", "risk.json")


def _bool(text):
    t = str(text).strip().lower()
    if t in ("yes", "y", "true", "1"):
        return True
    if t in ("no", "n", "false", "0"):
        return False
    raise argparse.ArgumentTypeError("expected yes or no")


def _out(args, payload, text):
    print(json.dumps(payload, indent=2) if getattr(args, "json", False) else text)


def _need(name, what):
    data = store.read_json(name)
    if data is None:
        raise SystemExit("no %s yet (%s): %s" % (name, store.path_of(name), what))
    return data


# ---- config ---------------------------------------------------------------

def cmd_config(args):
    cfg = config_mod.load()
    if args.action == "init":
        if store.path_of(config_mod.CONFIG_FILE).exists() and not args.force:
            raise SystemExit("config.json exists; use --force to reset it to the defaults")
        config_mod.save(config_mod.DEFAULTS)
        print("wrote %s with the defaults; set your own numbers with `config set`" % store.path_of(config_mod.CONFIG_FILE))
        return
    if args.action == "set":
        if not args.key or args.value is None:
            raise SystemExit("usage: config set KEY VALUE (use allow.futures for nested keys)")
        try:
            value = json.loads(args.value)
        except json.JSONDecodeError:
            value = args.value
        raw = store.read_json(config_mod.CONFIG_FILE, {})
        if "." in args.key:
            parent, child = args.key.split(".", 1)
            raw.setdefault(parent, {})[child] = value
        else:
            raw[args.key] = value
        problems = config_mod.validate(config_mod.merged(raw))
        if problems:
            raise SystemExit("not saved: " + "; ".join(problems))
        config_mod.save(raw)
        cfg = config_mod.load()
    problems = config_mod.validate(cfg)
    print(json.dumps(cfg, indent=2))
    for p in problems:
        print("problem: %s" % p)


# ---- day ------------------------------------------------------------------

def cmd_day(args):
    now = now_ist(args.now)
    if args.action == "start":
        if args.trading_day is None:
            raise SystemExit("pass --trading-day yes|no from Groww's resolve_market_time_and_calendar")
        session = {
            "date": today_str(now),
            "recorded_at": now.strftime("%Y-%m-%d %H:%M"),
            "trading_day": args.trading_day,
            "available_margin_inr": args.available_margin,
            "clear_cash_inr": args.clear_cash,
            "source": "Groww resolve_market_time_and_calendar + get_available_margin_details",
        }
        store.write_json(SESSION_FILE, session)
    session = store.read_json(SESSION_FILE, {})
    summary = journal.day_summary(journal.load(), today_str(now))
    cfg = config_mod.load()
    lost = -min(summary["realised_pnl_inr"], 0)
    lines = ["Session %s: %s" % (session.get("date", "-"),
                                 "trading day" if session.get("trading_day") else "NOT a trading day / not recorded")]
    if session.get("available_margin_inr") is not None:
        lines.append("Available margin  Rs %s" % format(session["available_margin_inr"], ",.2f"))
    if (session.get("clear_cash_inr") or 0) < 0:
        lines.append("Clear cash is NEGATIVE (Rs %s): interest is likely being charged" % format(session["clear_cash_inr"], ",.2f"))
    lines.append("Trades today      %d of %d" % (summary["entries"], cfg["max_trades_per_day"]))
    lines.append("Realised P&L      Rs %s (gross)" % format(summary["realised_pnl_inr"], ",.2f"))
    lines.append("Open risk         Rs %s" % format(summary["open_risk_inr"], ",.2f"))
    lines.append("Loss room left    Rs %s" % format(max(cfg["max_daily_loss_inr"] - lost - summary["open_risk_inr"], 0), ",.2f"))
    _out(args, {"session": session, "summary": {k: v for k, v in summary.items() if k not in ("open", "approved_unfilled")}},
         "\n".join(lines))


# ---- signal ---------------------------------------------------------------

def cmd_signal(args):
    cfg = config_mod.load()
    now = now_ist(args.now)
    payload = store.read_json(args.candles)
    if payload is None:
        raise SystemExit("cannot read candles file %s" % args.candles)
    bars = parse_bars(payload)
    dirs = (LONG, SHORT) if args.direction == "both" else (args.direction,)
    sig = signal_check(bars, args.symbol.upper(), now, cfg, setup=args.setup, directions=dirs,
                       level_high=args.level_high, level_low=args.level_low,
                       or_minutes=args.or_minutes, require_vwap=args.require_vwap)
    d = sig.to_dict()
    d["checked_at"] = now.strftime("%Y-%m-%d %H:%M")
    if args.write:
        store.write_json(SIGNAL_FILE, d)
    if sig.status == "triggered":
        text = "%s %s TRIGGERED %s at %s, close %.2f (range %.2f - %.2f)" % (
            sig.symbol, sig.setup.upper(), sig.direction.upper(), sig.time, sig.price,
            sig.level_low or 0, sig.level_high or 0)
    else:
        text = "%s %s %s. %s" % (sig.symbol, sig.setup.upper(), sig.status.upper(), sig.note)
    if sig.vwap is not None:
        text += " | VWAP %.2f" % sig.vwap
    _out(args, d, text)


# ---- strike ---------------------------------------------------------------

def cmd_strike(args):
    step = strike_step(args.underlying, args.step)
    s = pick_strike(args.spot, step, args.direction, args.moneyness)
    s.update({"underlying": args.underlying.upper(), "spot": args.spot, "step": step})
    _out(args, s, "%s spot %.2f: buy %s %s %s (ATM %s, step %s). Get its LTP and delta from Groww next."
         % (s["underlying"], args.spot, s["underlying"], s["strike"], s["option_type"], s["atm"], int(step)))


# ---- plan -----------------------------------------------------------------

def cmd_plan(args):
    cfg = config_mod.load()
    now = now_ist(args.now)
    if args.signal:
        signal = store.read_json(args.signal)
        if not signal:
            raise SystemExit("no signal in %s" % args.signal)
    else:
        signal = _need(SIGNAL_FILE, "run `signal --write` first")
    session = store.read_json(SESSION_FILE, {})
    try:
        plan = make_plan(signal, cfg, args.kind, args.rr if args.rr else cfg["min_reward_risk"], args.stop,
                         symbol=args.symbol, entry=args.entry, premium=args.premium, delta=args.delta,
                         lot_size=args.lot_size, expiry=args.expiry, option_type=args.option_type,
                         strike=args.strike, now=now)
        avail = session.get("available_margin_inr") if session.get("date") == today_str(now) else None
        order = make_order(plan, cfg, available_margin=avail, limit_buffer_ticks=args.buffer_ticks)
    except ValueError as exc:
        raise SystemExit("cannot plan: %s" % exc)
    if args.write:
        store.write_json(PLAN_FILE, plan)
        store.write_json(ORDER_FILE, order)
    text = ("%s %s %s: entry %.2f, stop %.2f, target %.2f (%.2fR), qty %d, max loss Rs %.0f, sized by %s"
            % (order["kind"], order["side"], order["symbol"], order["entry"], order["stop"], order["target"],
               plan["reward_risk"], order["qty"], order["max_loss_inr"], order["sized_by"]))
    if plan.get("note"):
        text += "\nnote: " + plan["note"]
    if not args.write:
        text += "\n(not saved: add --write)"
    _out(args, {"plan": plan, "order": order}, text)


# ---- risk -----------------------------------------------------------------

def cmd_risk(args):
    cfg = config_mod.load()
    now = now_ist(args.now)
    order = _need(ORDER_FILE, "run `plan --write` first")
    session = store.read_json(SESSION_FILE, {})
    verdict, blocks, warns = risk_check(order, cfg, session, journal.load(), now, args.margin_required)
    record = {"id": journal.fingerprint(order), "verdict": verdict, "reasons": blocks, "warnings": warns,
              "checked_at": now.strftime("%Y-%m-%d %H:%M")}
    if args.write:
        store.write_json(RISK_FILE, record)
    lines = ["%s  %s %s" % (verdict, order["side"], order["symbol"])]
    lines += ["  BLOCK: %s" % b for b in blocks] + ["  note:  %s" % w for w in warns]
    _out(args, record, "\n".join(lines))
    if verdict != PASS:
        sys.exit(2)


# ---- ticket ---------------------------------------------------------------

def _current_ticket(now):
    order = _need(ORDER_FILE, "run `plan --write` first")
    tid = journal.fingerprint(order)
    risk = store.read_json(RISK_FILE, {})
    fresh = risk.get("id") == tid and str(risk.get("checked_at", "")).startswith(today_str(now))
    return order, tid, risk if fresh else None


def _find_trade(tid):
    trades = journal.trades(journal.load())
    if tid:
        if tid not in trades:
            raise SystemExit("no trade with id %s in the journal" % tid)
        return trades[tid]
    open_ = [t for t in trades.values() if "order" in t and "exit_price" not in t and "declined_at" not in t]
    if len(open_) != 1:
        raise SystemExit("%d trades open/approved: pass --id (see `ticket log`)" % len(open_))
    return open_[0]


def cmd_ticket(args):
    now = now_ist(args.now)
    stamp = now.strftime("%Y-%m-%d %H:%M")
    if args.action == "show":
        order, tid, risk = _current_ticket(now)
        if not risk:
            print(render(order, tid=tid) + "\n  NOT READY: run `risk --write` on this exact order first")
            return
        print(render(order, risk["verdict"], risk["reasons"], risk["warnings"], tid))
        return
    if args.action == "approve":
        if not args.reply:
            raise SystemExit("pass the user's reply word for word with --reply")
        order, tid, risk = _current_ticket(now)
        if not risk or risk["verdict"] != PASS:
            raise SystemExit("not approved: this exact order has no PASS from today's risk check")
        # the world may have moved since the check: run it again now
        verdict, blocks, _ = risk_check(order, config_mod.load(), store.read_json(SESSION_FILE, {}),
                                        journal.load(), now, args.margin_required)
        if verdict != PASS:
            raise SystemExit("not approved: risk check now BLOCKS: " + "; ".join(blocks))
        done = {t_.get("event") for t_ in journal.load() if t_.get("id") == tid}
        if "approved" in done:
            raise SystemExit("ticket %s is already approved" % tid)
        if "declined" in done:
            raise SystemExit("ticket %s was declined or cancelled: make a new plan if you want this trade" % tid)
        answer = read_reply(args.reply)
        if answer == NO:
            journal.append({"at": stamp, "event": "declined", "id": tid, "reply": args.reply})
            print("recorded as NO (%r). Nothing to place." % args.reply)
            return
        if answer != YES:
            raise SystemExit("not a clear yes (%r): nothing recorded, ask again" % args.reply)
        journal.append({"at": stamp, "event": "approved", "id": tid, "reply": args.reply, "order": order})
        print("approved %s: place it in the Groww app now, then record the fill:\n"
              "  python3 nse-trader/nse.py ticket fill --id %s --price <fill price>" % (tid, tid))
        return
    if args.action == "fill":
        trade = _find_trade(args.id)
        if "declined_at" in trade or "approved_at" not in trade:
            raise SystemExit("ticket %s was not approved: nothing to fill" % trade["id"])
        if "fill_price" in trade:
            raise SystemExit("already filled at %s" % trade["fill_price"])
        if args.price is None or args.price <= 0:
            raise SystemExit("pass --price with the fill price from Groww")
        qty = args.qty or trade["order"]["qty"]
        if qty <= 0 or qty > trade["order"]["qty"]:
            raise SystemExit("fill qty %s must be between 1 and the order's %s" % (qty, trade["order"]["qty"]))
        journal.append({"at": stamp, "event": "filled", "id": trade["id"], "price": args.price, "qty": qty})
        o = trade["order"]
        print("filled %s %d @ %.2f. Now place the stop-loss in Groww: trigger %.2f. Target %.2f. Out by %s."
              % (o["symbol"], qty, args.price, o["stop"], o["target"], o["flat_by"]))
        return
    if args.action == "exit":
        trade = _find_trade(args.id)
        if "fill_price" not in trade:
            raise SystemExit("no fill recorded for %s" % trade["id"])
        if "exit_price" in trade:
            raise SystemExit("already exited")
        if args.price is None:
            raise SystemExit("pass --price")
        p = journal.pnl(trade["order"], trade["fill_price"], args.price, trade["fill_qty"])
        journal.append({"at": stamp, "event": "exited", "id": trade["id"], "price": args.price,
                        "reason": args.reason or "", "pnl_inr": p})
        print("exited %s @ %.2f (%s): gross P&L Rs %s" % (trade["order"]["symbol"], args.price,
                                                          args.reason or "manual", format(p, ",.2f")))
        return
    if args.action == "cancel":
        trade = _find_trade(args.id)
        if "fill_price" in trade:
            raise SystemExit("already filled: use `ticket exit`")
        journal.append({"at": stamp, "event": "declined", "id": trade["id"], "reply": "cancelled, not filled"})
        print("cancelled %s" % trade["id"])
        return
    if args.action == "log":
        trades = journal.trades(journal.load())
        if not trades:
            print("journal is empty")
            return
        for t in trades.values():
            o = t.get("order", {})
            state = ("exited %.2f, P&L Rs %s" % (t["exit_price"], format(t.get("pnl_inr") or 0, ",.2f"))
                     if "exit_price" in t else "OPEN @ %.2f" % t["fill_price"] if "fill_price" in t
                     else "declined" if "declined_at" in t else "approved, not filled")
            print("%s  %-6s %-4s %-24s qty %-5s %s" % (t["id"], o.get("kind", "-"), o.get("side", "-"),
                                                     o.get("symbol", "-"), o.get("qty", "-"), state))


# ---- monitor --------------------------------------------------------------

def cmd_monitor(args):
    cfg = config_mod.load()
    now = now_ist(args.now)
    prices = {}
    for item in args.ltp or []:
        if "=" not in item:
            raise SystemExit("--ltp takes SYMBOL=PRICE")
        sym, px = item.rsplit("=", 1)
        prices[sym.strip().upper()] = float(px)
    open_ = [t for t in journal.trades(journal.load()).values() if "fill_price" in t and "exit_price" not in t]
    if not open_:
        _out(args, [], "no open trades")
        return
    rows = [trade_status(t, prices.get(t["order"]["symbol"].upper()), now, cfg) for t in open_]
    lines = []
    for r in rows:
        pnl = "" if r["open_pnl_inr"] is None else "  open P&L Rs %s" % format(r["open_pnl_inr"], ",.2f")
        lines.append("%-15s %s  ltp %s  stop %.2f  target %.2f%s" % (
            r["action"], r["symbol"], r["ltp"], r["stop"], r["target"], pnl))
    _out(args, rows, "\n".join(lines))


# ---- parser ---------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(prog="nse.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--now", help='pin the clock, "YYYY-MM-DD HH:MM" IST')
        sp.add_argument("--json", action="store_true")
        return sp

    c = common(sub.add_parser("config"))
    c.add_argument("action", choices=["init", "show", "set"])
    c.add_argument("key", nargs="?")
    c.add_argument("value", nargs="?")
    c.add_argument("--force", action="store_true")
    c.set_defaults(fn=cmd_config)

    d = common(sub.add_parser("day"))
    d.add_argument("action", choices=["start", "show"])
    d.add_argument("--trading-day", type=_bool)
    d.add_argument("--available-margin", type=float)
    d.add_argument("--clear-cash", type=float)
    d.set_defaults(fn=cmd_day)

    s = common(sub.add_parser("signal"))
    s.add_argument("--candles", required=True, help="Groww fetch_historical_candle_data output saved as JSON")
    s.add_argument("--symbol", required=True)
    s.add_argument("--setup", choices=["orb", "level"], default="orb")
    s.add_argument("--direction", choices=["long", "short", "both"], default="both")
    s.add_argument("--level-high", type=float)
    s.add_argument("--level-low", type=float)
    s.add_argument("--or-minutes", type=int, default=15)
    s.add_argument("--require-vwap", action="store_true")
    s.add_argument("--write", action="store_true")
    s.set_defaults(fn=cmd_signal)

    k = common(sub.add_parser("strike"))
    k.add_argument("--underlying", default="NIFTY")
    k.add_argument("--spot", type=float, required=True)
    k.add_argument("--direction", choices=["long", "short"], required=True)
    k.add_argument("--moneyness", choices=["atm", "itm1", "otm1"], default="atm")
    k.add_argument("--step", type=float)
    k.set_defaults(fn=cmd_strike)

    pl = common(sub.add_parser("plan"))
    pl.add_argument("--kind", choices=["OPT", "EQ", "FUT"], required=True)
    pl.add_argument("--signal", help="signal file (default data/signal.json)")
    pl.add_argument("--stop", default="or-mid", help="or-mid | or-far | price:X | pct:X (on the underlying)")
    pl.add_argument("--rr", type=float, help="reward:risk for the target (default: your min_reward_risk)")
    pl.add_argument("--symbol", help="Groww trading symbol, e.g. NIFTY26D2225550CE")
    pl.add_argument("--entry", type=float, help="underlying entry, to plan before a trigger")
    pl.add_argument("--premium", type=float, help="option LTP")
    pl.add_argument("--delta", type=float, help="option delta from Groww greeks (default 0.5)")
    pl.add_argument("--lot-size", type=int)
    pl.add_argument("--expiry")
    pl.add_argument("--option-type", choices=["CE", "PE", "ce", "pe"])
    pl.add_argument("--strike")
    pl.add_argument("--buffer-ticks", type=int, default=0, help="ticks added to a buy limit (taken off a sell)")
    pl.add_argument("--write", action="store_true")
    pl.set_defaults(fn=cmd_plan)

    r = common(sub.add_parser("risk"))
    r.add_argument("--margin-required", type=float, help="from Groww calculate_*_margin")
    r.add_argument("--write", action="store_true")
    r.set_defaults(fn=cmd_risk)

    t = common(sub.add_parser("ticket"))
    t.add_argument("action", choices=["show", "approve", "fill", "exit", "cancel", "log"])
    t.add_argument("--reply", help="the user's reply, word for word")
    t.add_argument("--id")
    t.add_argument("--price", type=float)
    t.add_argument("--qty", type=int)
    t.add_argument("--reason")
    t.add_argument("--margin-required", type=float)
    t.set_defaults(fn=cmd_ticket)

    m = common(sub.add_parser("monitor"))
    m.add_argument("--ltp", action="append", help="SYMBOL=PRICE, repeatable")
    m.set_defaults(fn=cmd_monitor)

    from .bot.cli import add_parser as add_bot_parser
    add_bot_parser(sub, common)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        args.fn(args)
    except (ValueError, KeyError, TypeError) as exc:
        raise SystemExit("error: %s" % exc)
    except Exception as exc:
        from .bot.broker import BrokerError
        if isinstance(exc, BrokerError):
            raise SystemExit("broker error: %s" % exc)
        raise


if __name__ == "__main__":
    main()
