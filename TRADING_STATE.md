# TRADING STATE — read this FIRST, before CLAUDE.md

Purpose: a new session starts here and knows the book, the standing orders and
the live rules without re-reading a whole conversation. CLAUDE.md holds the
standing mandate and the full rule history; this file holds CURRENT STATE.

**Last updated: 26 December 2026.** If today is materially later than that, the
book below is stale: call `get_my_trading_positions_today` before quoting it.

---

## BOOK — as of the 24 Dec 2026 close

**FLAT. Zero open positions.** Every position was closed on 24 Dec.

```
24 Dec realised   -Rs 7,497.75   (-7.5% on a ~Rs 1 lakh account, 4% limit breached)
clear_cash        -Rs   8,615.78 (24 Dec 09:30)
collateral_avail   Rs 184,970.59
```

Market was shut Fri 25 Dec (Christmas) and the weekend. **Reopens Mon 28 Dec.**

## STANDING ORDER — for Monday 28 Dec

The only name that passed the full gate on 24 Dec. **Re-verify before placing;
do not assume it still holds.**

```
BUY  UNITDSPR 27 Jan 1400 PE · 1 lot (400) · LIMIT 76.00
STOP    UNITDSPR closes ABOVE 1,366   (its last lower high)
TARGET  215.00                        (stock 1,185 = supertrend lower band)
```

Why it passed on 24 Dec: five lower weekly highs AND five lower weekly lows;
the new low (1,263.10) came on the LIGHTEST weekly volume in four months, so it
is not capitulation support; ADX 35.29; -DI/+DI 5.65x; ~89% intrinsic; and the
whole January put chain was being bought — 1200 PE OI **+2,692%**, 1300 PE
**+877%**, 1320 PE **+695%**, all on rising prices (= buying, not writing).

**Caveat to repeat every time:** no catalyst was ever identified for the fall.
Searched: CLSA holds it with a Rs 1,300 target, CFO handover 1 Feb, ~26% off the
52-week high. No single December trigger found.

## ALERTS — both live, both fire into this session

```
trig_01QgSwtR5yaRbvwvHGpHefku   09:18 IST Mon-Fri   morning open check
trig_01Bfp3dbXoM8wgK3GZ1bupHk   15:12 IST Mon-Fri   pre-close stop check
```

Both now check `resolve_market_time_and_calendar` FIRST and stop on a holiday.
Both carry the flat book, the UNITDSPR level, and the 24 Dec exit lesson.
**When positions change, UPDATE THE TRIGGER PROMPTS.** They have twice fired
carrying levels for positions closed days earlier (AUROPHARMA, ENRIN, NYKAA,
NIFTY 24500).

## ACCOUNT FACTS

- Broker **Groww**, working capital ~Rs 1,00,000. NSE F&O + cash.
- **Groww MCP is READ-ONLY.** No order placement. I give trades; the user places them.
- **Kite MCP has place_order but is a DIFFERENT account. Never fire an order there.**
- Groww Live Data is a paid add-on; the free tier excludes live quotes/chain.
- Dev branch: `claude/indian-trading-skills-install-fy13k5`. PR #3 open.
- `laveshne19/trading` is NOT indexed in Graphify (token covers uttar-darpan,
  ilets, ECC only). Graph tools cannot answer about this repo.

## LOT SIZES VERIFIED (never guess one — resolve it or refuse to size)

```
UNITDSPR    400     CIPLA      425     LAURUSLABS  425     LUPIN     425
MARUTI       50     DIVISLAB   100     CUMMINSIND  100     GLENMARK  375
ENRIN       175     INDIGO     150     DATAPATTNS  125     SUNPHARMA 700
NYKAA     3,125     ETERNAL  2,425     PATANJALI 1,075     CUB     2,325
BANKBARODA 2,925    AUROPHARMA 550     BHARTIARTL  475     SBIN      750
NIFTY        65     BANKNIFTY   30
```

Errors that cost money: quoted SUNPHARMA at 350 (it is 700 — the position was
46% of capital, not 23%) and CUB at 1,750 (it is 2,325).
