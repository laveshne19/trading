# Trading bot — setup

Three files in this folder:

| File | Use it when |
|---|---|
| `TradingBot-ALL-IN-ONE.gs` | **Start here.** One paste, 25 modules, 6,540 lines. |
| `trading-bot-appsscript.zip` | You want the 25 files separately (via `clasp`). |
| `appsscript.json` | The manifest. Needed either way. |

The bot ships in **`DRY_RUN` mode**: it logs orders and sends nothing.

---

## Step 1 — Create the project (5 min)

1. Open a new Google Sheet: **sheets.new**
2. **Extensions → Apps Script**
3. Delete the stub `function myFunction() {}` in `Code.gs`
4. Paste **all** of `TradingBot-ALL-IN-ONE.gs` into `Code.gs`. Save (Ctrl+S).
5. Click the gear (**Project Settings**) → tick **"Show appsscript.json manifest
   file in editor"**
6. Back in the editor, open `appsscript.json` and replace it with:

```json
{
  "timeZone": "Asia/Kolkata",
  "dependencies": {},
  "exceptionLogging": "STACKDRIVER",
  "runtimeVersion": "V8",
  "oauthScopes": [
    "https://www.googleapis.com/auth/spreadsheets.currentonly",
    "https://www.googleapis.com/auth/script.external_request",
    "https://www.googleapis.com/auth/script.scriptapp",
    "https://www.googleapis.com/auth/script.send_mail"
  ]
}
```

7. Save, then **reload the Google Sheet tab**. A **Trading Bot** menu appears.

> Timezone must be `Asia/Kolkata`. Every session window in `00_Config.gs`
> (`NO_ENTRY_AFTER: '14:45'`, `INTRADAY_FLAT_BY: '15:15'`) is IST. A project on
> US time will try to enter at the Indian close.

---

## Step 2 — Prove the maths before trusting the money

Run this FIRST, before any credential:

**Trading Bot → Diagnostics → Run all self-tests**

It needs no network and no keys. It checks the TOTP implementation against
RFC 6238's published vectors, the cost model, the hold rules and the gate.
**If this fails, stop.** Nothing downstream is worth debugging.

---

## Step 3 — Credentials

**Trading Bot → Setup → 2. Set credentials**

| Prompt | Where it comes from |
|---|---|
| `GROWW_API_KEY` | Groww → Profile → Trading APIs |
| `GROWW_API_SECRET` | the **TOTP seed** shown when you create the key |
| `CLAUDE_API_KEY` | optional — leave blank to run rules-only |

**The TOTP seed mints live trading sessions.** It goes into `PropertiesService`
via this dialog and nowhere else: never a spreadsheet cell, never a prompt,
never Zapier or Rube. Anyone holding it can open a session on your account.

Then: **Diagnostics → Test Groww auth**. You want a token and an expiry.

### Using a non-Anthropic model

`04_Claude.gs` is a plain HTTPS call. To point it at NVIDIA, OpenAI or anything
else, change the endpoint and the response path in that module. Confirm the
exact model ID with your provider first — NVIDIA's family is **Nemotron**.

The LLM is **optional and advisory**. Every gate rule is arithmetic on prices
and must never be overridden by a model. Set `REQUIRE_AI_CONFIRMATION: false`
in `00_Config.gs` to run rules-only.

---

## Step 4 — The two blockers (do not skip)

**4a. `Diagnostics → Verify endpoints`**

Several Groww REST paths in `00_Config.gs` are best-known, not confirmed from
docs — positions, order status, live data. A wrong path fails at *order* time,
not setup. Send me the output and I will correct them.

**4b. Confirm the Groww Live Data add-on**

It is a **paid add-on**. The free tier covers orders, positions, margins and
holdings but **excludes** live LTP, OHLC, quotes and the option chain. The gate
cannot run without the chain. If `Verify endpoints` shows 401/403 on the
live-data rows, that is the cause.

---

## Step 5 — Build the sheets, then the scheduler

1. **Setup → 1. Build sheets** — creates Dashboard, Config, Watchlist,
   Signals, Orders, Positions, TradeLog, MarketData.
2. Fill **Watchlist** with the underlyings to screen (one symbol per row).
   The compression scan reads this sheet, so the universe is yours.
3. **Setup → 3. Install scheduler**

| Job | When | Does |
|---|---|---|
| `jobPreOpen` | ~09:00 IST | token, margins, kill-switch reset |
| `jobTick` | market hours | signals, entries, position monitoring |
| `jobEodReport` | after close | the report **plus `jobDiscovery`** |

`jobDiscovery` checks every stored trigger against the day's **closes** and
scans the watchlist for compression. Stops and triggers are measured on the
close, never an intraday touch — BANKBARODA traded 289.25 on 9 Dec against a
286.45 stop and closed 292.45.

Run it on demand any time: **Trading Bot → Run discovery now**.

---

## Step 6 — Paper for one session, then decide

Leave `DRY_RUN: true`. Watch the gate's verdicts against a live board for one
full session. You are checking that it refuses the right things — most
candidates should fail, and the failure reason should read like a sentence.

To go live, in the **Config** sheet:

```
DRY_RUN              FALSE
PLACE_EXCHANGE_STOP  TRUE     <- the gate refuses to trade live without it
ENABLE_EOD_CARRY     FALSE    <- a stop cannot protect across an overnight gap
```

---

## What the risk gate enforces

Thirteen pass/fail checks. One failure = no trade. No score, because a score
invites trading a 68/100 where two mandatory conditions failed.

```
MIN_ADX                  40      no trend, no trade
MIN_DI_RATIO             2.5     directional conviction, both directions
MIN_INTRINSIC_PCT        0.40    0%-intrinsic strikes lost money every time
MIN_HEADROOM_RS          0       strike must sit inside the trend ceiling
MAX_OPTION_DAY_MOVE      0.25    never buy an option already up 25% today
MAX_POSITIONS_PER_SECTOR 2       13 Nov: six banks, one CPI print
MIN_LOW_DECLINE_PCT      0.02    the ITC floor test for puts
MAX_TRADE_RISK_PCT       0.20    loss AT THE STOP, not premium deployed
```

Plus, as of this build: a compression screen that flags coils *before* they
break, a capitulation-volume rule, a trigger book that checks itself daily, an
ITM time-value test that judges delta separately from inflated volatility, and
a lot-size resolver that returns `unknown` rather than a guess.

**207 tests pass across six suites.** Every fixture is a real price from
October–December 2026.

---

## Honest limits

Apps Script is not a real-time trading host:

- triggers fire at ~1-minute granularity and can be delayed or skipped
- 6 minutes per execution, ~90 min/day total on a consumer account
- no websockets — prices are polled, never streamed
- `UrlFetchApp` quota ~20,000 calls/day

**So the script is never your first line of protection.** The moment an entry
fills, an SL-M stop goes **on the exchange**. If the script dies, the trigger is
skipped or your laptop is shut, that stop is still sitting at the broker.

And no screen catches every move. This one now sees setups it was blind to,
checks its own levels daily, and refuses to size a trade on a guessed lot.
