"""Order tickets in the words of the Groww app, and the user's yes.

Groww's connector cannot place orders, so a ticket is what the user types
into the Groww order screen: segment, contract, Buy/Sell, Intraday, Limit,
price, quantity. Then the stop-loss order they place right after the fill,
and the target to watch for.
"""

import re

YES_WORDS = {"yes", "y", "approve", "approved", "confirm", "confirmed", "go", "place it", "do it"}
NO_WORDS = {"no", "n", "cancel", "skip", "stop", "don't", "dont", "wait"}


YES, NO, UNCLEAR = "yes", "no", "unclear"


def read_reply(reply):
    """yes, no or unclear. Only an unmistakable yes approves; "ok" or "sure"
    is unclear, so the user gets asked again instead of being logged as a no."""
    text = re.sub(r"[^a-z' ]", " ", (reply or "").lower()).strip()
    words = set(text.split())
    if not text:
        return UNCLEAR
    if words & NO_WORDS or "not" in words:
        return NO
    if text in YES_WORDS or words & {"yes", "approve", "approved", "confirm", "confirmed"}:
        return YES
    return UNCLEAR


def is_yes(reply):
    return read_reply(reply) == YES


def _rs(x):
    return "Rs %s" % format(round(x, 2), ",.2f")


def render(order, verdict=None, reasons=(), warnings=(), tid=None):
    side_word = "Buy" if order["side"] == "BUY" else "Sell"
    exit_word = "Sell" if order["side"] == "BUY" else "Buy"
    qty_text = ("%d lot(s) x %d = %d qty" % (order["lots"], order["lot_size"], order["qty"])
                if order.get("lots") else "%d shares" % order["qty"])
    lines = []
    head = "TICKET %s" % (tid or "")
    if verdict:
        head += "   [%s]" % ("READY" if verdict == "PASS" else "BLOCKED")
    lines.append(head.rstrip())
    lines.append("  %s  %s  (%s, view: %s)" % (side_word.upper(), order["symbol"], order["segment"], order["view"]))
    if order.get("expiry"):
        lines.append("  Expiry      %s" % order["expiry"])
    lines.append("")
    lines.append("  In the Groww app:")
    lines.append("   1. %s  %s" % (side_word, qty_text))
    lines.append("      Intraday, Limit at %.2f" % order["limit_price"])
    # a Stop Loss order needs room between trigger and limit or a fast move skips it
    buffer = max(0.10, round(order["stop"] * 0.01 / 0.05) * 0.05)
    stop_limit = order["stop"] - buffer if order["side"] == "BUY" else order["stop"] + buffer
    lines.append("   2. Once filled, place the stop-loss:")
    lines.append("      %s %d, Stop Loss order, trigger %.2f, limit %.2f"
                 % (exit_word, order["qty"], order["stop"], max(stop_limit, 0.05)))
    lines.append("   3. Target %.2f: exit when it trades there (modify the SL to a Limit at %.2f, or I will"
                 " flag it while monitoring)" % (order["target"], order["target"]))
    lines.append("   4. Out by %s IST, win or lose (Groww auto square-off for Intraday comes later and"
                 " charges a fee)" % order["flat_by"])
    lines.append("")
    lines.append("  Max loss at the stop  %s" % _rs(order["max_loss_inr"]))
    lines.append("  Reward at the target  %s" % _rs(order["reward_inr"]))
    if order.get("outlay_inr"):
        lines.append("  Premium paid          %s" % _rs(order["outlay_inr"]))
    lines.append("  Sized by              %s" % order["sized_by"])
    if order["kind"] == "OPT":
        lines.append("  Underlying            stop %.2f, target %.2f" % (order["underlying_stop"], order["underlying_target"]))
    lines.append("  Before charges: brokerage, STT, exchange fees and GST come off both legs.")
    for r in reasons:
        lines.append("  BLOCK: %s" % r)
    for w in warnings:
        lines.append("  note:  %s" % w)
    return "\n".join(lines)
