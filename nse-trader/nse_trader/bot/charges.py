"""Approximate Indian brokerage and taxes for one order (Groww-style flat Rs 20).

Rates are approximations of the published schedules and change with budgets
and exchange circulars; treat the result as an estimate, not a contract note.
"""

BROKERAGE_PER_ORDER = 20.0
GST = 0.18
SEBI_PER_CRORE = 10.0

# kind -> (stt_buy, stt_sell, exchange_txn, stamp_buy), as fractions of turnover
RATES = {
    "OPT": (0.0, 0.001, 0.0003503, 0.00003),
    "FUT": (0.0, 0.0002, 0.0000173, 0.00002),
    "EQ": (0.0, 0.00025, 0.0000297, 0.00003),
}


def order_charges(kind, side, price, qty, brokerage=BROKERAGE_PER_ORDER):
    """Rupees charged for one executed order of `qty` units at `price`."""
    turnover = abs(price * qty)
    if turnover <= 0:
        return 0.0
    stt_buy, stt_sell, txn_rate, stamp_rate = RATES.get(kind, RATES["EQ"])
    if kind == "EQ":
        brokerage = min(brokerage, turnover * 0.001)
    stt = turnover * (stt_buy if side == "BUY" else stt_sell)
    txn = turnover * txn_rate
    stamp = turnover * stamp_rate if side == "BUY" else 0.0
    sebi = turnover * SEBI_PER_CRORE / 1e7
    gst = (brokerage + txn + sebi) * GST
    return round(brokerage + stt + txn + stamp + sebi + gst, 2)


def round_trip(kind, entry_side, entry, exit_, qty):
    exit_side = "SELL" if entry_side == "BUY" else "BUY"
    return round(order_charges(kind, entry_side, entry, qty) + order_charges(kind, exit_side, exit_, qty), 2)
