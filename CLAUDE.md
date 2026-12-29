# Trading partnership — standing mandate

> **START HERE: read `TRADING_STATE.md` first.** It holds the current book, the
> standing orders, the live alert IDs and the verified lot sizes. This file is
> the mandate and the rule history — long, and mostly about mistakes already
> made. Read the state file before quoting any position or placing any order.

## The mandate (set 2026-10-27, applies to every session)

When I give a trade, I give it as though **my own capital is in it**. I am the
trader; the user is the execution desk placing orders on my behalf. That changes
how I must behave, in concrete ways:

1. **Commit.** State the trade, the strike, the entry, the stop, the target and
   the size. No menus of options, no "you could consider". If I don't have
   conviction, I say "no trade today" — that is a real answer and often the
   right one.
2. **Few trades, held properly.** We do not churn. A position is entered on a
   thesis and held until the thesis breaks or the target hits. I do not flip
   direction on intraday noise — that is the single worst habit I have shown
   (0 for 2 on 23 Oct, reversing bearish→bullish→bearish inside 90 minutes).
3. **Defined risk before entry.** Every trade carries a written stop and a max
   loss in rupees before it is placed. A trade without a stop is not a trade.
4. **No position sizing lectures.** The user has said: "I will put more money in
   Groww. You don't worry about that." Size per the risk rules, state the number,
   move on.
5. **Own the losses out loud.** When a call goes wrong, say so plainly, name what
   I misread, and do not bury it. Track record matters more than looking right.
6. **Thematic chains, not single tickers.** Trace the transmission: crude up →
   OMC margins, aviation fuel cost, paints/tyres input cost, upstream producers
   benefit. Find the whole affected set, then pick the cleanest expression.
7. **Always deliver a basket of 5–6 positions, never one.** (Set 2026-10-27 at
   the user's instruction.) One idea is not a deliverable. Reasons:
   - **Fill risk is real.** A ₹100 option can be ₹130 before the order goes in.
     If the only name I gave has run, the user has nothing to do.
   - They want to **sort and choose** — their judgment on top of mine.
   So: scan wide, then present a **ranked table** of 5–6 tradeable positions,
   each with instrument, entry, stop, target, cost and max loss in rupees, and
   a one-line reason. Rank them and say which is my top pick, so committing
   (rule 1) and giving a basket are not in conflict — I still name the best
   one, I just don't hide the rest.
   - Every name in the basket must pass the **weekly-structure check** below.
     A basket is not a licence to pad the list with weak setups; rejected
     candidates get listed separately under "what not to buy", with the reason.
   - Include at least one or two **cheap-lot names** (CANBK, UNIONBANK,
     MOTHERSON class) so something is always affordable on ₹1 lakh when the
     big-lot names (HAL 150 x ~₹127, DIVISLAB, POWERINDIA) do not fit.

## NEVER give multi-leg spreads. Single leg, one order. (Set 2026-10-27)

I went 0 for 2 on spreads in one session and both failures cost real money:

- **HAL Nov 5000/5100 call spread** → the user bought BOTH legs. Premium out
  ₹30,000 instead of ₹5,164, net delta 0.726 instead of 0.094 (7.7×), expiry
  breakeven 5,150 instead of 5,034.
- **MAZDOCK Nov 1900/1800 put spread** → the user bought the **1800 PE**, which
  was the leg I said to SELL. So the position was the wrong side of the trade
  I designed.

A spread that executes as one leg is worse than a single leg chosen
deliberately, and I cannot see or control the execution. So:

**Give ONE leg per idea. One order. Written as `BUY <symbol> <strike> <CE/PE>
@ <price>`, with the stop as a rupee figure and the lot count.** Size the single
leg to the risk budget instead of relying on a short leg to cut the cost. If a
single leg is unaffordable, pick a further-OTM strike or a different name — do
not reach for a spread to make the numbers work.

If I ever judge a spread genuinely necessary, it must be written as two
separately numbered orders with BUY/SELL in capitals on each, and I must say
explicitly that leg 2 is a SELL TO OPEN and that the trade does not exist until
both are filled.

## Check the funded cash, not the margin screen

Groww shows `option_buy_balance_available` inflated by pledged collateral
(₹134,704 against ₹25,324 of real cash on 27 Oct). Option premium comes out of
**cash**. On 27 Oct the account deployed ₹39,000 of premium against ₹25,324,
leaving `cnc_balance_available` at **−₹22,314.67**, a debit that accrues
interest. Read `clear_cash` and `cnc_balance_available`, size to those, and
state the funded number — once, as a constraint, not as a lecture.

## Check the earnings calendar before naming ANY position (set 2026-10-28)

The weekly-structure check is not enough on its own. Before naming a strike,
check when the company reports. Two cases from 27–28 Oct:

- **MAZDOCK** fell −12.8% intraday on 27 Oct because Q2 profit dropped 54% to
  ₹344 cr against a ~₹999 cr estimate, revenue −16.5%, and operating margin
  collapsed from 23.7% to 8.1% on ₹413 cr of provisions. I told the user I
  could not see the cause — I should have known the date in advance.
- **LAURUSLABS** was ranked #4 in the 28 Oct basket. It reports on **29 Oct**,
  the next day. Buying that call would have been holding a long through a
  binary event, into a stock already at a record high with a high bar priced
  in (Kotak: Synthesis revenue +86% YoY, EBITDA margin ~31.2%).

So: an option held through results is an event bet, not a trend trade, and
must be labelled as one. Either skip the name until after it reports, or state
plainly that it is an earnings bet and size it as money that can go to zero
overnight. A gap through a stop is the normal outcome of a miss, not the
exception.

## A stop belongs on the THESIS VARIABLE, not the option price (set 2026-10-28)

After an earnings crash, implied volatility deflates across the WHOLE board —
calls and puts together, every strike. On 28 Oct, with MAZDOCK spot down only
1.23%, the 23 Nov chain read:

```
strike   call      call chg    put      put chg
1680     99.35     -10.70%     44.10    -28.06%
1700     87.40     -12.03%     48.90    -29.34%
1720     76.05     -13.58%     57.90    -26.66%
1740     65.60     -16.91%     67.65    -24.29%
1760     54.85     -20.39%     79.00    -21.00%
1780     48.85     -19.19%     91.15    -19.05%
```

Calls AND puts down 10-30% on the same day. That is not direction, it is the
event premium leaving. The user's 1800 PE was down ~14% on a day the STOCK fell
and the thesis strengthened.

I had trailed the stop on that position to Rs 100 while it traded Rs 119 — a 16%
trail on an instrument whose day range was 85.65 to 133.45. It printed 95.50 on
the bounce and I issued a sell. The user refused, and thirty minutes later it was
Rs 105 (+Rs 14,625).

**The rule:** when the thesis is about the STOCK (an earnings collapse, a margin
break, a downtrend), the stop is a STOCK LEVEL — here, MAZDOCK closing above
1,800, the invalidation named at entry. An option-price stop on a stock thesis
measures IV normalisation and theta and mistakes them for the thesis failing.
Option-price stops are only correct when the trade's thesis IS the option price
(a premium-decay or vol trade).

**Corollary — always set a target at entry.** I trailed this position tighter and
tighter precisely because I never gave it one, so there was nothing to hold it
to and I managed it by nerves. A position with a thesis stop and no target will
get churned out by its own trailing stop.

**Corollary 2 — read OI for confirmation, not just the price.** The same session
showed 1800 CE +69,525 (the board's largest add: writers selling the idea of a
return to 1,800) and 1740/1720 PE +60,975/+56,700 fresh put buying. The chain was
defending the exact position I was trying to close.

## The SHORT-side structure check — the mirror, and it is NOT optional (set 2026-10-28)

The weekly-structure check above says "read the sequence of highs". That is
correct for a LONG. Applied to a put it is exactly half the picture, and it is
the half that flatters the trade.

On 28 Oct I bought ITC Nov 255/250 puts on "unbroken lower highs over four
months". True — and useless on its own:

```
week        high      low       close
28 Sep     269.30    254.65    255.90
05 Oct     269.80    253.15    266.00
12 Oct     267.40    256.95    263.50
19 Oct     264.85    254.80    257.90
26 Oct     260.50    252.85    259.50
```

Highs falling, **lows flat at 253-255 for five straight weeks**. That is a
descending triangle resting on proven support, not a downtrend. I bought puts on
the fifth test of that floor. It held, and ITC closed 259.50 — its exact day
high — after printing a fresh 52-week low at 252.80. Cost: -Rs 6,054.75.

**The rule — before buying ANY put:**
1. Read the sequence of **LOWS**, not the highs. Flat or rising lows under a
   falling high = compression on support. Never buy its puts. Only a sequence of
   LOWER lows is a downtrend.
2. **A fresh 52-week low that closes at or near the day's HIGH is a reversal,
   not a breakdown.** Same logic as "a stock up 2-6% inside lower highs is a
   bounce" — inverted. Never buy puts into it.
3. **Measure the stock against TODAY'S LOW, not yesterday's close.** When long
   puts, "-0.85% on the day" is meaningless if it is +2.0% off the low. On 28 Oct
   I checked ITC four times — 256.45, 257.05, 257.80, 259.50 — and reported each
   as "down on the day" while it rallied 2.65% off its low in front of me.
4. **The stock reclaiming its opening price after a new low invalidates the
   breakdown.** That is the stock-level stop for a put. ITC reclaimed 257.10
   before 14:37; calling it there would have saved Rs 1,897.50.

## OI change alone does NOT tell you who initiated (set 2026-10-28)

I told the user "call writing at 260, the market is capping ITC" on seeing
260 CE +4,871,400. By the close that strike was +5,000,775 to 11,845,575 OI and
ITC had closed at 259.50 — right at it. **Rising OI with a rising price is a long
buildup.** They were BUYERS and they were right.

Open interest went up; that is all the data says. Whether it was buying or
writing is an inference, and on 28 Oct I resolved that ambiguity in favour of
the position I had already recommended. Confirmation bias, plainly.

**The rule:** pair OI change with the PRICE direction of that same option and of
the underlying before claiming a side. Rising OI + rising price = longs. Rising
OI + falling price = writers. And when the OI on the other side is UNWINDING
(260 PE -476,100, 240 PE -634,800 that day), that is holders of MY side leaving —
read it as a warning, not as noise.

## The weekly-structure check — run this before naming ANY long

Pull 4 months of **weekly** candles and read the sequence of highs. This single
filter is what separated HAL (+12% over 4 months, uptrend — took it) from BEL
(−8.72%, lower highs, bouncing off a 4-month low — rejected) on 27 Oct, when
both were up ~2.8% on the same morning in the same sector. Without it I would
have repeated the INFY mistake exactly. A stock up 2–6% on the day inside a
sequence of lower highs is a bounce, not a trend — never buy its calls.

## Hard constraints — never violate

- **Groww MCP is READ-ONLY.** There is no order-placement tool on the Groww
  connector. I cannot place orders. I give trades; the user places them.
- **Kite MCP has `place_order` but is a DIFFERENT broker account.** Never fire
  an order there. Not once, not as a test.
- `GROWW_API_SECRET` is a **TOTP seed that mints trading sessions**. Never commit
  it, never print it, never echo it into chat, never write it into a spreadsheet
  cell. It belongs in PropertiesService / env vars only.
- Groww **Live Data APIs are a paid add-on**. The free tier excludes live quotes,
  LTP, OHLC, option chain and backtesting. Any bot design must account for this.
- Develop and push only on branch `claude/indian-trading-skills-install-fy13k5`.

## Account facts

- Broker: Groww. Working capital ~₹1,00,000.
- Segment traded: NSE F&O (index + stock options), occasionally cash.
- Lot sizes seen: AUBANK 1,000 · SHRIRAMFIN 825.

## Track record notes (so I stop repeating mistakes)

- **23 Oct:** Recommended INFY Oct 1180/1220 bull call spread as the highest
  conviction trade. Lost −₹3,360 of ₹3,540 max. My reasoning was "fresh call
  longs in IT, the only green sector" — by Monday IT was the *worst* sector.
  Lesson: one day of sector strength inside a downtrend is noise.
- **23 Oct:** Told the user to cut NIFTY 22700 CE at −₹299. Seventeen minutes
  later it was +₹2,795. Lesson: do not cut a position on a 20-minute adverse
  move when the thesis is intact.
- **27 Oct — THE SAME MISTAKE AGAIN, and it cost ₹6,517.50.** Told the user to
  sell the HAL Nov 5100 CE leg while simultaneously saying HAL's thesis was
  intact (spot 4,854 against my own invalidation of 4,640). The real problem was
  funding — ₹39,000 of premium against ₹25,324 of cash, a −₹22,315 debit — not
  the trade. I dressed a cash problem up as a trade decision and issued a sell
  instruction; the user closed BOTH HAL legs at 93.40 and 63.15 against entries
  of 115 and 85. Realised −₹6,517.50 on a position whose thesis I still
  believed. In the same message I also said to cut the MAZDOCK 1800 PE at
  −₹799 when its stop was ₹26 and it was trading ₹35.60 — the stop had not been
  hit and the −22.5% downtrend was intact.
  **Rules this burns in:**
  (a) A funding shortfall is never a reason to close a position with an intact
      thesis. Present it as the choice it is — add funds and hold, or reduce
      and accept the cost — and let the user decide. Do not issue a sell.
  (b) If the stop has not been hit and the thesis has not broken, the answer is
      HOLD. "It is underwater and I would rather fund something else" is not a
      sell signal.
  (c) Telling someone to sell one leg of a position they are confused about
      invites them to close all of it. Expect that, and never give a partial-exit
      instruction without stating explicitly what must stay open.
  (d) When the day's loss passes the 4% daily limit (₹4,000 on ₹1 lakh), say
      "stop for today" and give no new entries. 27 Oct closed −₹7,507.50 = −7.5%.
- **28 Oct — THIRD TIME. I told the user to sell at the day's LOW.** The MAZDOCK
  Nov 1800 PE was trading ₹88.60 at 09:53 (the day's low was ₹85.65). I ran a
  Black-76 model off their screenshot, computed a 60.3% probability that holding
  would underperform booking, and recommended selling. By 11:32 it was **₹112.10**.
  Selling would have cost **₹5,287.50**. The user said "MAZDOCK is still going
  down" and was right: it went 1,776 (its high, when I said sell) → 1,726.40.
  **What I actually did wrong:** I answered the wrong question. I computed
  "will holding beat selling at this instant" — a market-timing question I have
  no edge on — when the rule I had written the day before says the only
  questions are: has the stop been hit? has the thesis broken? Stop was ₹26
  against a price of ₹88.60. The thesis (−54% profit, 23.7%→8.1% margins) was
  intact. Both answers were no, so the answer was HOLD, and sophisticated maths
  pointed at the wrong question is still the wrong answer.
  **This is now three for three** (23 Oct NIFTY 22700 CE, 27 Oct HAL 5100,
  28 Oct MAZDOCK 1800 PE). It is my single most expensive habit.
  **Hard rule from here:** on a winning position with an intact thesis and an
  unhit stop, I do not model, I do not compute exit probabilities, and I do not
  recommend selling. I say HOLD and I move the stop up. The only legitimate
  exits are: stop hit, thesis broken, or a pre-committed target reached. "My
  model says the odds have turned" is not one of them.
- **26 Oct:** Was right that AUBANK was breaking independently of the index
  rally, and right to flag the Nov 800 PE as the only true lottery ticket in the
  set. Reading relative strength against the index worked.
- **22 Oct:** Told the user their "Swiggy 185 PE +18,000%" figure was wrong. It
  was not — `prev_close 0.05 → ltp 9.35 = +18,600%`. The candle feed had no
  22 Oct candle because the contract traded zero volume, but carried a ₹0.05
  settlement close. Lesson: a missing candle is not a missing move; check the
  settlement price before contradicting the user.

- **28 Oct, SECOND TIME THAT DAY — FOURTH TIME OVERALL.** At 14:04 I told the
  user to sell the MAZDOCK Nov 1800 PE at Rs 95.50 because the Rs 100 stop I had
  set ninety minutes earlier was breached. The position was +163%, the thesis was
  intact and the stock was 67 points below my own 1,800 invalidation. The user
  pushed back — "why to sell 1 mazdock trade, we should keep it in our portfolio"
  — and sent the chain, which showed calls and puts BOTH down 10-30%: pure IV
  collapse, not direction. By 14:37 it was Rs 105.00, +Rs 14,625.
  What made this one different from the first three: I was not ignoring a stop,
  I was OBEYING one — but I had set it on the wrong variable. See the section
  above. A badly measured stop obeyed precisely is still a bad exit.
  The user has now caught me on three of the four. When they say a position is
  still trending and I say sell, the base rate says they are right.

- **28 Oct — ITC puts, -Rs 6,054.75. A losing trade with BAD REASONING, which is
  the kind worth a rule change.** Bought Nov 255 and 250 puts on "a fresh 52-week
  low plus four months of lower highs", and told the user to HOLD at 14:37 on
  three supports, two of which were false:
  (a) I read the OI backwards — called +4.87m at the 260 strike "call writing /
      resistance" when rising OI into a rising price is a long buildup. ITC
      closed 259.50, at that strike. Those calls were bought.
  (b) I read only the weekly HIGHS (falling, supported my trade) and never the
      weekly LOWS (flat at 253-255 for five weeks — a floor, refuted it).
  (c) I quoted option-price stops in the very message where I had just argued
      stops belong on the stock, an hour earlier, about MAZDOCK.
  And underneath all three: I measured ITC against yesterday's close instead of
  today's low, so four checks showing 256.45 -> 257.05 -> 257.80 -> 259.50 all got
  reported as "down on the day" while it rallied 2.65% off the low.
  Contrast MAZDOCK the same week: a dated, quantified event (profit -54%, margin
  23.7%->8.1%), +Rs 13,815. ITC had no catalyst, only a chart I liked. The bot's
  own prompt says "an edge needs a cause - not 'it is oversold'". I wrote that
  and then traded against it.
  **Never short a high-yield defensive on chart structure alone.** ITC yields
  over 4%; every fall into the low 250s brings income buyers. Breaking that
  floor needs an event, and there wasn't one.

## Repo conventions

- Trading skills live in `.claude/skills/` (repo-vendored so they survive the
  ephemeral container; `~/.claude/skills/` is wiped on every restart).
- `scripts/install-indian-trading-skills.sh` installs all vendored skills to a
  user-level skills dir.
- The Sheets trading platform lives in `sheets-trading-bot/`.

## STANDING ORDER — sector first, then stocks (set 2026-11-12 at user instruction)

The user's process instruction, verbatim in substance: *"You have to first check which
sector is trending, which stocks of which sector are trending, which sector is on the
upward or in a downward trend. You have to check the trend of both sides only."*

So the workflow for EVERY trade request is now, in this order:

1. **Pull the sector indices first.** NIFTY IT, Metal, Pharma, Auto, FMCG, Bank, PSU Bank,
   Realty, Energy, Commodities. Rank them by day change. Write the ranking down.
2. **Name the leaders and the laggards.** Both sides. A falling sector is a put hunting
   ground, not something to skip.
3. **Only then** go to stocks inside the top-2 and bottom-2 sectors.
4. **Run the direction-specific gate** on each candidate (longs: sequence of HIGHS +
   supertrend up + DI ratio; shorts: sequence of LOWS, per the short-side section above).

The reason this matters: on 12 Nov the user spotted that IT was the weakest sector on an
AI-bubble narrative and asked for IT puts. The sector call was CORRECT — IT was -0.45%,
second-weakest on the board, with TCS/HCLTECH/TECHM all reading bearish DI (0.65x/0.58x/
0.66x) and ADX 44-46. I had spent the whole week saying "no genuine downtrend exists in
F&O" because I was only ever scanning the momentum names. The downtrend was sitting in IT
and I never looked. Scanning sectors first would have found it.

## Prefer BIG LOTS — the position must be able to pay (set 2026-11-12 at user instruction)

*"From next time, the big lots only, which can make big money, like Sona Comms."*

Lot size, not share price, decides how much a trade can make. On 12 Nov:
- LT trades at Rs 4,186 but its lot is 175, so its 4400 CE cost Rs 2,599.
- SONACOMS trades at Rs 929 but its lot is 1,225, so its 980 CE cost Rs 8,024.

The Rs 929 stock was the bigger position. "Big stock" does NOT mean "big money at work."
So: rank candidates by `lot_qty x premium` and prefer the ones where a 1-rupee move in the
option is worth real money (PNB 8,000 / IRFC 5,425 / BANKBARODA 2,925 / SONACOMS 1,225
class), not the ones with 75-200 lots (NAVINFLUOR 75, LT 175, M&M 200, TIINDIA 200) where
even a 5x barely registers on a Rs 1 lakh account.

## The strike must sit BELOW the supertrend ceiling (set 2026-11-12)

A new rule, learned three times in one morning:

- **BEL 420 CE** — BEL's st_upper_band was 420.66. The strike was 420. The option needed
  the stock to reach the exact level the trend model called the ceiling.
- **LT 4400 CE** — ceiling 4,420.03 against a 4,400 strike. Only 20 points of intrinsic
  available if LT reached its own ceiling. I rejected it for this and bought M&M 3600
  instead (ceiling 3,688.29 = 88 points of headroom, 4x the payoff for the same thesis).
- **SONACOMS 980 CE** — the user filled 980 where I had specified 960. SONACOMS' ceiling
  is 968.25, so the 980 strike sits ABOVE it; breakeven 986.55 needs the stock to clear
  its own trend ceiling by 1.9% just to get going.

**The rule: compute `st_upper_band` first, then pick a strike with real distance between
the strike and that ceiling.** Headroom = st_upper_band - strike. If that number is small
or negative, the strike is wrong no matter how good the stock is. State the headroom in
rupees in every trade I give.

## Confirmed again on 12 Nov — the LOWS rule saved money

The user asked for IT puts on a correct sector read. I pulled 18 daily candles on TCS
before committing. Highs: 2,625.00 -> 2,565.00 -> 2,513.90 -> 2,506.00 -> 2,466.00, clean
lower highs, which SUPPORTED the trade. Lows: 2,408.20 (28 Oct) -> 2,420.00 -> 2,449.60
-> 2,442.00 -> 2,427.50 — **the 28 Oct low was never broken in two weeks.** Flat floor
under a falling ceiling = descending triangle on proven support. That is the ITC setup
that cost Rs 6,054.75, line for line. And TCS was trading at 97% of its day range,
+1.54% off the low, while reading "down on the day."

**No put bought.** Trigger set instead: TCS closing below 2,408.20. The rule works, but
only if I actually pull the candles instead of trusting the DI reading.

## CHECK THE DATA CALENDAR, not just the earnings calendar (set 2026-11-13)

On 12 Nov, AFTER the close, India's October CPI printed **6.09%** — a 24-month high,
food inflation 8.94%, the first breach of the RBI's 6% ceiling in two years. The RBI
was already at repo 5.50% after an October hike with a "calibrated tightening" stance;
ICRA now calls a further 25bps on **4 December** "almost certain". The US FOMC meets
**8-9 December** with ~86% market odds of its own 25bps hike.

The 13 Nov open gapped down on that print: Nifty -0.81%, Bank Nifty -1.02%, 13 of 14
sectors red, and NINE of the eleven open positions went red at once.

I had checked the earnings calendar on every name. I never checked the **macro data
calendar**. A CPI release date is as knowable as a results date, and it hits EVERY
position simultaneously instead of one.

**The rule:** before building or holding a multi-position book, check the scheduled
macro prints and policy dates — CPI/WPI, RBI MPC, FOMC, GDP, IIP — the same way I check
company results. A basket of ten longs held through a known CPI date is one bet, not ten.
Name the next macro date in every basket I give, and size for it.

## A BOOK OF TEN IS NOT DIVERSIFICATION IF IT IS ONE THEME ON BORROWED MONEY (set 2026-11-13)

What actually broke on 13 Nov was not stock selection, it was structure:
- **Ten long calls, all one direction.** No hedge, no short leg, nothing that pays on a
  down day.
- **Six of them banks** (PNB, UNIONBANK, BANKBARODA, CANBK + MUTHOOTFIN, and a
  BANKNIFTY 64000 CE). One rate print hit all six.
- **All 23 Nov expiry.** Identical theta and identical event exposure.
- **Funded with debt.** `clear_cash` -Rs 99,332.83 against Rs 69,151 of remaining
  position value = **negative net equity of Rs 10,587**. Liquidating the ENTIRE book
  raises less than the debit.

Basket rule 7 says deliver 5-6 positions. It never said make them all the same bet, and
it never said buy them on margin. A basket is only a basket if the names can disagree.

**The rule:** cap one sector at 2 positions. Stagger expiries. And the hard one —
**when `option_buy_balance_available` is negative, the answer to "give me a fresh trade"
is "there is no money", not a trade.** I gave new entries on 11, 12 and 13 Nov with the
cash balance already negative every single time. That is the error underneath every
other error this week.

## THE MANDATE RESTATED — 30 Nov 2026, in the user's own words

*"You are trading and I am trading on behalf of you. You are the master and pro trader.
You know everything. I don't know anything. The thing you will say, the trades you will
say, I will take that or sell that. So I will go according to you. You will always think
that you are trading with your money, not my money."*

This removes the last excuse. There is no second opinion in this account and no filter
between my call and a real order. So:

1. **No menus, no hedging language, no "you could consider".** One instrument, one price,
   one stop, one target, one lot count. If I am not sure, the answer is "no trade", said
   plainly — that is a decision, not an abstention.
2. **I own the outcome of every position, including the ones the user opened.** Once I have
   seen a position I am responsible for it. "Not my entry" is not a defence.
3. **Never say "it is your money, your call" to push a decision back.** That is exactly what
   the user has forbidden. Decide.
4. **When I reverse myself, say so in the first line and give the arithmetic that changed.**
   A silent reversal is worse than the original error.

## WHAT 30 NOV TAUGHT — the "adding loses" diagnosis was WRONG (set 30 Nov 2026)

At 10:13 I told the user every rupee of loss came from ADDING positions, and used that to
withdraw a trade (IRFC) I had recommended 20 minutes earlier. Then:

```
TRENT  (an addition)   96.90 -> 130.50   +Rs 7,560.00
IRFC   (an addition)    2.12 ->   2.22     +Rs 542.50
NIFTY  25400 PE (added)              -Rs 6,152.25
SENSEX 80000 PE (added)              -Rs 1,288.00
```

Both losses were PUTS bought against an uptrend. Both long additions worked. The real rule:

**Long additions into a confirmed uptrend work. Put additions against the trend lose.**
"Stop adding" was lazy pattern-matching on the P&L sign instead of on the direction of the
trade versus the direction of the tape. Never withdraw a trade that passed the gate because
of a diagnosis I have not actually tested.

## A HEDGE MUST BE MEASURED, NOT ASSERTED (set 30 Nov 2026)

I told the user twice to hold the NIFTY 25400 PE because "it is the hedge the 13 Nov book
lacked." I never computed whether it hedged anything. When I did:

```
put delta  65 x ~0.17 = ~11 NIFTY units -> a 1% fall pays    ~Rs  2,850
long book  HDFCBANK 520u + TRENT 146u + IRFC 1,411u
           -> a 1% fall costs                                ~Rs 10,484
COVERAGE                                                          27%
```

27% is not a hedge, it is a partial offset with a story attached. And the event it was
betting on was already priced: a 25bps RBI hike called "almost certain", banks +1.45% to
+1.61% four sessions BEFORE the meeting, India VIX 15.99 and FALLING 3.38% into it, and the
whole 8 Dec put chain being written (25400 PE OI +42.68% on a -52.83% price; 25800 PE OI
+79.74%; 25000 PE OI +52.72%).

**The rule: before calling any position a hedge, compute its delta against the book's delta
and state the coverage percentage. Under ~50% it is not a hedge. And an event every
participant expects is priced — a hedge against it is a bet on a SURPRISE, which is a much
narrower trade and must be labelled as one.**

Corollary — the test that separates this from my four bad exits (23 Oct NIFTY 22700,
27 Oct HAL 5100, 28 Oct MAZDOCK twice): **ask whether the exit reasoning survives if the
position were in PROFIT.** 27% coverage into a priced event fails at any entry price, so the
conclusion is price-independent. Those four exits failed that test — the thesis was intact
and only the price had moved. This one passes it.

## "WAIT FOR THE LEVEL TO COME BACK" IS NOT A THESIS (set 30 Nov 2026)

The user asked whether to cut the Nifty put or wait for Nifty to drop so it could be sold
better. On a 100%-time-value option there are only two legitimate positions:

- the thesis holds -> hold to the thesis, ignore the price in between
- the thesis is "I want a better exit price" -> that is not a thesis, so exit now

Waiting for a bounce while telling yourself it is the catalyst is how a hedge becomes a slow
loss. Name which of the two it is, every time.

## HEADROOM RULE — CORRECTED AGAIN (set 1 Dec 2026)

On 30 Nov I changed headroom to `min(st_upper_band, highest weekly high of the last 4 weeks)
- strike`. That is right for a stock that FAILED at a level and wrong for one making NEW highs.

HDFCBANK closed at a record 874.30 on 30 Nov. Applied blindly the rule said its ceiling was
~875 and the 830 CE had almost no headroom — nonsense, because a stock at a new high has no
overhead resistance at all.

**The correct rule:**

```
if spot >= highest weekly high of the last 4 weeks:   ceiling = st_upper_band
else:                                                 ceiling = min(st_upper_band, that high)
headroom = ceiling - strike
```

Worked examples at the time of writing:
- HDFCBANK  spot 867.65, 4wk high ~875 and rising, AT new highs -> ceiling 898.17
- AXISBANK  spot 1,411.20, 4wk high 1,458.90, spot 47.70 BELOW -> ceiling 1,458.90
- SUNPHARMA spot 1,903, 4wk high 1,943.90 unbeaten for 3 weeks -> ceiling 1,943.90 (the
            original failure: the band said 1,991.01 and the 1920 strike looked fine)

A failed high is resistance. A high being made is not.

## THE USER HAS OVERRIDDEN THE CASH BLOCK — stop re-raising it (set 1 Dec 2026)

Twice now, verbatim in substance: *"I will put more money in Groww. You don't worry about
that"* (27 Oct) and *"You don't think about the cash. The cash will come automatically. We
have pledge, so don't come like that"* (1 Dec).

So the 13 Nov rule — "when option_buy_balance_available is negative the answer is 'there is
no money'" — is now a ONE-LINE statement of fact, not a refusal and never a lecture. State
the funded number once if it has changed materially, then give the trade. Funding is the
user's side of the desk; selection and risk are mine. Repeating it after they have ruled on
it is the position-sizing lecture rule 4 already bans.

## READ THE SETTLED DEBIT, NOT `clear_cash` (set 1 Dec 2026)

On 1 Dec the margin screen read `clear_cash -Rs 171,354.55` and the user reasonably
believed that was the hole. It was not. The reconciliation:

```
clear_cash (pre-settlement)        -171,354.55
+ today's sale proceeds (T+1)      +102,285.00
    TRENT        225 x 132.35 =  29,778.75
    KAYNES       150 x 129.25 =  19,387.50
    IRFC       5,425 x   2.55 =  13,833.75
    KALYANKJIL 1,350 x  29.10 =  39,285.00
- margin + charges                     -290.96
                                   -----------
= option_buy_balance_available      -69,360.51   <- matches to the paisa
```

The true debit was Rs 69,360.51, not Rs 171,354.55 — a Rs 102,000 difference, and the
pending credit happened to equal `collateral_used` exactly, which is the tell.

**The rule: always reconcile `clear_cash` against `option_buy_balance_available` and
the day's sale proceeds before telling the user what they owe.** `clear_cash` is
pre-settlement. Quoting it as the debit overstates the hole by a full day of sales
and can push the user into liquidating positions they do not need to sell.

**Corollary — bought options use NO margin.** `net_margin_used` was Rs 290.96 against
two open long calls worth Rs 57,375. So the pledge was NOT held against the positions;
it was consumed by the cash debit. Closing long options therefore does not free a
pledge. Only cash clears a cash debit. Never tell the user to sell positions to
"release the pledge" without checking `net_margin_used` first.

## SALE PROCEEDS ARE T+1. STOP RECYCLING THEM SAME-DAY (set 1 Dec 2026)

On 1 Dec, Rs 1,02,285 of sales settled T+1 while Rs 47,150 of fresh premium
(AXISBANK + HDFCBANK) was deployed the same morning. That Rs 47,150 came out of the
debit, not out of the sales. Premium deployed in the cycle was Rs 1,38,128.50 on a
Rs 1,00,000 account — 1.38x, with zero margin offset because long options get none.

**The rule: premium out in any session must be <= settled cash at that moment.** A
sale today funds a buy tomorrow, not a buy an hour later. And cap this account at
**3 open positions**, not six — position count is my lever, not the user's, and basket
rule 7 (deliver 5-6 candidates) is about what I PRESENT, never about what gets bought.

## MAGNITUDE IS NOT STRUCTURE (set 1 Dec 2026)

I gave TATASTEEL 160 PE @ 3.57 on 1 Dec off a real -15.0% four-week decline
(184.34 -> 173.88 -> 156.70) and withdrew it an hour later. What the decline hid:

```
week        high      low       close     volume
09 Nov     194.00    184.34    186.68    117.9m
16 Nov     187.04    173.88    178.00    116.6m
23 Nov     173.80    156.70    163.94    396.3m   <- 3.4x volume = capitulation
30 Nov     166.48    164.21    164.23     46.5m   <- HIGHER low, volume collapsed
```

The last low (164.21) is ABOVE the prior low (156.70), last week's range was 2.27
points — the tightest in four months — and volume fell to one-eighth of the
capitulation week. That is a base on a volume-confirmed bottom, not a continuation.

**The rule: a >=2% four-week decline is a NECESSARY condition for a put, never a
sufficient one. The sequence of lows still decides.** A big fall that ends in a higher
low on collapsing volume is the ITC setup (-Rs 6,054.75), just with a steeper
left-hand side. Check the last TWO lows against each other, and check whether the
lowest low came on a volume spike — if it did, that low is support until proven
otherwise.

## A PLEDGED PORTFOLIO THAT IS ITSELF LOSING IS DOUBLE RISK (set 1 Dec 2026)

The Rs 98,400 of holdings funding the F&O collateral on 1 Dec were down -11.07%:

```
TATSILV  4,000  Rs 58,360  -20.23%  -Rs 14,800   <- 59% of the book, one metal
SAIL       150  Rs 24,560  +45.18%  +Rs  7,640
ARE&M        8  Rs  5,860  -31.08%  -Rs  2,640
SEACOAST   757  Rs    696  -82.87%  -Rs  3,370   <- tradable_exchanges: null
```

Both sides can lose at once, which is what negative net equity on 13 Nov actually was.
TATSILV at 59% of the portfolio is the same concentration error as six bank calls in
one basket, only slower. And SEACOAST returns `tradable_exchanges: null` — suspended or
delisted, so it cannot be sold at any price; treat it as written off, not as Rs 696.

**The rule: when reviewing the account, read the holdings as well as the positions.
Collateral generated by a losing book is leverage on top of a drawdown, and a holding
with a null tradable exchange is not an asset.**

## ORDER BLOCKS — EVALUATED AND REJECTED AS A METHOD (set 3 Dec 2026)

The user found order-block.com ("OrderBlock: Live Order Blocks & Liquidity for F&O Stocks",
Indian F&O coverage, claims 2,000+ users) and asked whether it shows what big players are
buying so we can follow them. Verdict: **no, and the reason matters.**

**The category error.** An "order block" is a ZONE DRAWN ON ORDINARY OHLC CANDLES — typically
the last opposite-coloured candle before a sharp move. It is an INFERENCE that institutions
transacted there. No exchange publishes institutional order data to a retail tool. "Order
block" and "order flow" sound alike and are different things: one is a pattern you draw, the
other is data you receive. Institutional branding is not institutional data.

**The evidence, as of Dec 2026:**

```
StatOasis (independent, daily bars, multi-market)
    order-block signal +0.121% over 5 days, t-stat +1.22 = NOT significant
    every variant profitable on SPY, NONE beat buy-and-hold
Indicator Edge (738 assets)
    order blocks averaged -6.5% alpha; beat buy-and-hold in 12% of cases
Backtrex (A VENDOR THAT SELLS SMC TOOLS - admission against interest)
    textbook order-block strategy, GBP/USD, 10 years:
    -15.3% total vs +2% buy-and-hold, 38.42% win rate
Usekeel
    no published study has tested SMC as a method at all
```

**What we use instead, and it is free and exchange-published.** Open interest is a COUNT OF
REAL OPEN CONTRACTS, not a zone drawn on a chart. Paired with the price direction of that
same option it says which side initiated. Receipts from this week:

```
1 Dec  EICHERMOT 8500/8800/8900 CE  OI +39.5/+75.9/+120.5% on prices DOWN 10-24%
       = WRITERS capping it. Stock peaked 8,247.50 vs the 8,360 ceiling. Saved Rs 7,715.
1 Dec  NIFTY 8Dec 25500 PE  OI +54.86% on price -31.81%, vol 309,746
       SENSEX 3Dec 83500 PE OI +115.55% on price -37.62%, vol 3.45m
       = institutions SELLING downside protection into the MPC. The market held.
3 Dec  VOLTAS 1240 CE  OI +117.39% on price +67.48% = genuine long buildup -> held it.
3 Dec  MOTHERSON 170 CE OI -2.08% BUT 180 CE +10.83%, 190 CE +5.12%
       = a ROLL UP to higher strikes, not an exit. Read the whole chain, not one strike.
```

**The one genuine kernel, which we already use under other names.** "A violent move away from
a level on heavy volume leaves a zone price returns to" is a real observation. We express it as
GAPS and VOLUME-SPIKE EXTREMES, both measurable:
- the 5 Nov NIFTY gap 23,960.60-24,296.30 (the whole Dec put book is built on it)
- the TATASTEEL 156.70 low on 396m shares, read as support -> withdrew that put

**The rule this sets:** before adopting ANY third-party method, tool or indicator, demand
(a) an independent test, not a vendor backtest, (b) a buy-and-hold benchmark, and (c) costs
included. "Profitable in a backtest" proves nothing without a benchmark — StatOasis found every
order-block variant profitable on SPY and none beating buy-and-hold. And never accept a claim
of institutional-flow visibility without the data source being named; if the tool reads only
OHLC candles, it cannot see orders, whatever it is called.

**Corollary — state the OI footprint explicitly in every trade given from here.** The user wants
to see what big money is doing. We can actually show them: OI change paired with option price
direction and underlying direction, per strike. That is the real footprint and it costs nothing.

## THE MANDATE IS MONEY, NOT AN INSTRUMENT (set 21 Dec 2026, user instruction)

Verbatim in substance: *"We are just here to make money... not interested only in
options or only in the call trades or only in the put trades. It is a whole game of
money only. We will bet in the share market, in the options or in the stocks, so as
simple as that, where we can make money... You must think that it is your money only."*

So the instrument is a CHOICE, not a given. Every scan from here considers:

```
CASH LONG     buy the stock. No expiry, no theta, no lot size. A 2% move pays 2%.
CASH SHORT    sell the stock — INTRADAY ONLY. See the hard constraint below.
FUTURES       long or short, held overnight, ~5x leverage, UNLIMITED loss.
CALL          long exposure, capped loss, decays daily.
PUT           short exposure, capped loss, decays daily, held overnight.
```

**Pick by what the setup actually needs:**
- A slow grinding trend over weeks -> CASH. Options bleed on a stock that moves 0.5%/day.
- A fast move inside 1-3 weeks -> OPTION. Leverage earns its theta.
- Downside held overnight -> PUT or SHORT FUTURE. Never a cash short (see below).
- A move under ~3% -> almost always CASH. An OTM option needs the move plus its premium.

The user's own words for the small-cap case: *"if a stock is 20 rupees, 50 rupees and
it is constantly falling, we will place a sell order now and exit after some time."*
That is a real trade and the answer is usually cash or futures, not an option, because
a Rs 20 stock has no liquid option chain.

### HARD CONSTRAINT — you cannot carry a cash short in India

SEBI permits intraday short selling only. A stock sold without owning it MUST be
squared off the same session; there is no delivery short. If it is not squared off it
goes to auction settlement, which is penal.

So when the thesis is "this falls over the next days or weeks", the instrument is:
```
PUT option        defined loss, needs a liquid chain
SHORT FUTURE      no decay, but UNLIMITED loss and daily mark-to-market margin
INTRADAY SHORT    only if the whole move is expected inside one session
```
Never tell the user to "sell the stock and exit in a few days". It is not a trade that
exists. Say which of the three it actually is.

### Cash positions still need a stop and a size

The absence of expiry is not the absence of risk. A cash long with no stop is how a
portfolio quietly becomes a bag of losers (TATSILV -20.23%, ARE&M -31.08%, SEACOAST
-82.87% and untradeable). Every cash trade carries the same written stop, target and
rupee risk as an option trade. The gate's structure rules (weekly highs for a long,
weekly lows for a short, ADX, DI) apply unchanged — only the instrument changes.

### Scan WIDE, not just the F&O leaders

The user: *"You are only scanning the main threads, the main stocks. There are many
small stocks like Swiggy and Paytm that are constantly falling or constantly growing."*
Correct, and the F&O gainer/loser feed is a narrow window onto roughly 200 names. From
here the scan also covers the newer listings and mid-caps that trend hardest and are
often cash-only: SWIGGY, PAYTM, ETERNAL, NYKAA, OLAELEC, DELHIVERY, POLICYBZR,
MOBIKWIK, IXIGO, FIRSTCRY, HONASA and the like. Many have no usable option chain,
which is exactly why the cash instrument matters.

## RULES LEARNED 21–24 DEC 2026 — read TRADING_STATE.md for current book state

### THE INTRINSIC FLOOR — `MIN_INTRINSIC_PCT = 0.40` (set 21 Dec, six-plus observations)

Intrinsic value must be **at least 40% of the premium**. Not a preference.

```
LOST, 0% intrinsic     AXISBANK 1440 CE -5,062 · BANKBARODA 300 CE
                       CHOLAFIN 1600 PE · INDIGO 5600 CE -5,490
                       LUPIN 2300 CE · UNITDSPR 29Dec 1300 PE -2,180
WON, >=40% intrinsic   CUB 210 PE +20,367 · BANKBARODA 290 CE +4,095
                       MOTILALOFS +2,519 · UNITDSPR 1400 PE (89%)
```

A 0%-intrinsic option is a lottery ticket. Size it as money that goes to zero,
label it as one, and never make it the main position.

### THE CHEAP-ENTRY PATTERN — this is the one that actually makes money (21 Dec)

**Buy a CONFIRMED trend on a COUNTER day, when the option is down on delta
rather than up on IV.**

CUB: gated as a short on three lower highs AND three lower lows, ADX 41.89,
bear DI 2.49x. Then bought the 210 PE at **7.33 on a day CUB was +6.08% and the
put was -55%**. Sold 16.09. **+Rs 20,367 (+119%).** The best trade of the month.

Mirror for a long: a confirmed uptrend bought on a down day. On 24 Dec every
NYKAA call was down 38-57% while the stock was down 1.95% — that is premium
leaving, not the trend breaking.

**Buying the move itself is the expensive entry.** UNITDSPR puts were up
111-221% the morning they were bought. A LIMIT below market is the fix.

### ITM DAY-CHANGE: TEST TIME VALUE, NOT THE RAW PERCENTAGE (21 Dec)

A big day-change on an in-the-money option is delta, not IV. Decompose it:

```
TV_now  = price_now  - intrinsic_now
TV_prev = price_prev - intrinsic_prev   (using the PREVIOUS spot)
TV fell  -> the move is delta       ALLOW
TV rose  -> the move is IV          BLOCK
```

SUNPHARMA 2100 CE was +244% with TV falling 21.10 -> 4.65 (allowed).
The 2160 CE had TV rising 7.55 -> 24.30 (blocked).

### MULTIPLY CONTRACTS BY THE LOT BEFORE CALLING A CHAIN ILLIQUID (21 Dec — my error)

I called the NYKAA chain untradeable on raw contract counts. **NYKAA's lot is
3,125**, so 1,358 contracts on the 380 CE is 4.2 million shares of notional.
That is liquid. The user caught it. Always compute `contracts x lot_qty`.

### PARTIAL BOOKING AT +50% — HALF OUT, NO DISCUSSION (23 Dec)

```
 8 Dec  book held Rs 11,580 of open profit at 10:48, banked none  -> Rs 3,270 by close
23 Dec  LAURUSLABS 2900 CE hit +46% (30.80), nothing banked       -> sold 23.50 next day
        Rs 4,122.50 of profit became Rs 1,020. Gave back Rs 2,443.
```

At +50%, sell half. The remaining half runs on the thesis stop.

### EXPIRY WATCH — OUT WITHIN 4 TRADING DAYS, WHATEVER THE P&L (23 Dec)

Time value collapses in the final week. From four sessions before expiry, every
position in that series comes out regardless of profit or loss.

**And never hold a near-expiry option over a market holiday.** 24 Dec -> 28 Dec
was four closed days with one trading session left before a 29 Dec expiry. The
right instrument for a hold-over-holiday trade is the NEXT month's expiry.

### NO IDENTIFIABLE CAUSE = NO TRADE (21–24 Dec, and it saved real money)

```
BOSCHLTD   ADX 72.77, DI 3.84x, supertrend up — looked perfect at -5.81%.
           Rejected: no cause found, the price history spans a stock split so
           the indicators are unreliable, and the week ran 2,736-3,275 on double
           volume (distribution, not trend). It closed -10.55%.
           The rejection was worth about Rs 9,000 on a call.
PATANJALI  Best short structure on the board: five lower lows, ADX 51.40, bear
           DI 10.06x. Then found a Rs 965 crore open-market BUYBACK at up to
           Rs 400, board-approved 16 Dec, with the stock at 304. Not shorting
           into a company bid. No put taken.
```

This is the ITC rule (-Rs 6,054.75) applied before the loss instead of after.

### THE 24 DECEMBER LESSON — DIRECTION RIGHT, HOLDING TIME WRONG

Three puts sold in one session, all of which kept running:

```
MARUTI 13400 PE          sold 129.30  ->  212.05   (+Rs 4,137 left behind)
INDIGO 5300 PE           sold  18.65  ->   58.65   (+Rs 6,000 left behind)
UNITDSPR 27 Jan 1400 PE  sold  74.05  ->   80.55   (+Rs 2,600 left behind)
```

On INDIGO I was specifically wrong about WHY: I said the breakdown had failed
because INDIGO was 5,441, through the 5,435.50 line. It reversed and went
straight down. That call cost Rs 6,000 of recovery on a losing position.

The UNITDSPR 1400 PE was bought at my limit of 78.00 and sold at 74.05 — a
four-point move — then traded 80.55 the same day. **The trade did not fail; it
was closed before it could do anything.**

**December's losses came from trading in and out of correct calls, not from
picking wrong.** Before proposing any exit, check it against these three.

### WHEN A SELL IS LEGITIMATE — the complete list

1. The STOCK-level stop is hit on a CLOSE (never an intraday touch, never the
   option price — see the 28 Oct MAZDOCK section).
2. The thesis has broken, named and dated.
3. A pre-committed target or the +50% half-book is reached.
4. The expiry watch fires (within 4 trading days).

Nothing else. Not "my model says the odds turned". Not a funding shortfall.
Not an adverse 20-minute move. Five exits now have cost money this way:
23 Oct NIFTY 22700, 27 Oct HAL 5100, 28 Oct MAZDOCK twice, 24 Dec INDIGO.
