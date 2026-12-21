"""The risk gate. Every entry order passes here before the user sees a ticket.

A BLOCK is final for that order. The rules keep each loss and each day's
losses small; they do not make a trade win. Exits are never blocked.
"""

from datetime import timedelta

from . import journal
from .clock import market_is_open, parse_date, parse_hhmm, today_str
from .plan import economics

PASS, BLOCK, WARN = "PASS", "BLOCK", "WARN"

KIND_RULE = {"EQ": "equity_intraday", "FUT": "futures"}


def _allowed(order, cfg):
    allow = cfg["allow"]
    if order["kind"] == "OPT":
        key = "options_buy" if order["side"] == "BUY" else "options_sell"
    else:
        key = KIND_RULE[order["kind"]]
    return bool(allow.get(key)), key


def check(order, cfg, session, events, now, margin_required=None):
    """Return (verdict, reasons, warnings)."""
    blocks, warns = [], []
    day = today_str(now)

    # the trading day, as Groww reported it this morning
    if not session or session.get("date") != day:
        blocks.append("no session record for %s: run `day start` with Groww's calendar first" % day)
    elif not session.get("trading_day"):
        blocks.append("Groww says %s is not a trading day" % day)
    elif not market_is_open(now):
        blocks.append("market is closed at %s IST" % now.strftime("%H:%M"))

    # time window
    t = now.time()
    if t < parse_hhmm(cfg["no_entries_before"]):
        blocks.append("before your first entry time %s" % cfg["no_entries_before"])
    if t > parse_hhmm(cfg["no_entries_after"]):
        blocks.append("after your last entry time %s" % cfg["no_entries_after"])
    flat_by = parse_hhmm(cfg["flat_by"])
    if (now + timedelta(minutes=15)).time() > flat_by:
        blocks.append("less than 15 minutes to your square-off time %s" % cfg["flat_by"])

    ok, key = _allowed(order, cfg)
    if not ok:
        blocks.append("%s is switched off in your rules (allow.%s)" % (order["kind"], key))
    if order["underlying"].upper() in [b.upper() for b in cfg.get("blocked", [])]:
        blocks.append("%s is on your blocked list" % order["underlying"])

    # the plan itself, with every money figure recomputed from the prices
    entry, stop, target = order.get("limit_price") or order["entry"], order.get("stop"), order["target"]
    if stop is None:
        blocks.append("no stop-loss")
    elif order["side"] == "BUY" and stop >= entry:
        blocks.append("stop %.2f is not below the entry %.2f" % (stop, entry))
    elif order["side"] == "SELL" and stop <= entry:
        blocks.append("stop %.2f is not above the entry %.2f" % (stop, entry))
    lot = order.get("lot_size") or 1
    if order["qty"] <= 0 or order["qty"] % lot:
        blocks.append("quantity %s is not a whole number of lots of %s" % (order["qty"], lot))
    econ = economics(order)
    risk = abs(entry - stop) if stop is not None else 0
    rr = abs(target - entry) / risk if risk else 0
    if rr + 1e-9 < cfg["min_reward_risk"]:
        blocks.append("reward:risk %.2f is under your %.2f minimum" % (rr, cfg["min_reward_risk"]))
    if econ["max_loss_inr"] > cfg["max_loss_per_trade_inr"] + 0.01:
        blocks.append("loss at the stop Rs %.0f is over your Rs %s per trade"
                      % (econ["max_loss_inr"], cfg["max_loss_per_trade_inr"]))
    if order["kind"] in ("OPT", "FUT") and econ["lots"] > cfg["max_lots_per_order"]:
        blocks.append("%d lots is over your %d per order" % (econ["lots"], cfg["max_lots_per_order"]))
    if order["kind"] in ("EQ", "FUT") and econ["notional_inr"] > cfg["max_order_value_inr"] + 0.01:
        blocks.append("order value Rs %.0f is over your Rs %s max" % (econ["notional_inr"], cfg["max_order_value_inr"]))

    # options specifics
    if order["kind"] == "OPT":
        if entry < cfg["min_option_premium"]:
            blocks.append("premium %.2f under the %.2f minimum" % (entry, cfg["min_option_premium"]))
        if order.get("expiry"):
            exp = parse_date(order["expiry"])
            if exp < now.date():
                blocks.append("contract expired on %s" % order["expiry"])
            elif exp == now.date() and t > parse_hhmm(cfg["expiry_day_no_option_buys_after"]):
                blocks.append("expiry day: no new option buys after %s" % cfg["expiry_day_no_option_buys_after"])
            elif exp == now.date():
                warns.append("expiry day: premium decays fast, the stop can be hit by time alone")
        else:
            blocks.append("option order has no expiry date")
        budget = cfg["capital_inr"] * cfg["max_capital_per_trade_pct"] / 100
        if econ["outlay_inr"] > budget + 0.01:
            blocks.append("premium outlay Rs %.0f is over your Rs %.0f per trade" % (econ["outlay_inr"], budget))

    # the day so far
    summary = journal.day_summary(events, day)
    taken = summary["entries"] + len(summary["approved_unfilled"])
    if taken >= cfg["max_trades_per_day"]:
        blocks.append("already %d trade(s) today, your limit is %d" % (taken, cfg["max_trades_per_day"]))
    lost = -min(summary["realised_pnl_inr"], 0)
    committed_risk = summary["open_risk_inr"] + sum(
        economics(t["order"])["max_loss_inr"] for t in summary["approved_unfilled"])
    at_risk = lost + committed_risk + econ["max_loss_inr"]
    if lost >= cfg["max_daily_loss_inr"]:
        blocks.append("daily loss limit hit: down Rs %.0f today" % lost)
    elif at_risk > cfg["max_daily_loss_inr"] + 0.01:
        blocks.append("today's loss Rs %.0f + open risk Rs %.0f + this trade Rs %.0f is over your Rs %s daily limit"
                      % (lost, committed_risk, econ["max_loss_inr"], cfg["max_daily_loss_inr"]))
    for t_ in summary["open"] + summary["approved_unfilled"]:
        if t_.get("order", {}).get("symbol") == order["symbol"]:
            blocks.append("already holding or waiting on %s" % order["symbol"])

    # money: the morning's margin less what today's open trades already use
    avail = (session or {}).get("available_margin_inr")
    used = sum((economics(t_["order"])["outlay_inr"] or 0)
               for t_ in summary["open"] + summary["approved_unfilled"] if "order" in t_)
    leveraged = order["kind"] == "FUT" or (order["kind"] == "OPT" and order["side"] == "SELL")
    if leveraged and margin_required is None:
        # premium or price x qty is far below what Groww blocks for these: never guess
        blocks.append("futures and option selling need Groww's margin figure: "
                      "pass --margin-required from calculate_fno_margin")
    need = margin_required if margin_required is not None else (None if leveraged else econ["outlay_inr"])
    if avail is None:
        warns.append("no available margin recorded: run `day start --available-margin` from Groww")
    elif need is not None and need > avail - used:
        blocks.append("needs Rs %.0f, only Rs %.0f available (Groww margin Rs %.0f less Rs %.0f in today's open trades)"
                      % (need, avail - used, avail, used))
    if need is None and order["kind"] in ("EQ", "FUT"):
        warns.append("margin not checked: pass --margin-required from Groww's margin calculator")
    if ((session or {}).get("clear_cash_inr") or 0) < 0:
        warns.append("Groww clear cash is negative (Rs %.0f): interest is likely being charged"
                     % session["clear_cash_inr"])

    verdict = BLOCK if blocks else PASS
    return verdict, blocks, warns
