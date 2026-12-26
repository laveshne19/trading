"""The Algo tab: what each strategy does, whether it is on, how it has done, and
what it is seeing right now. Pure functions over the dashboard snapshot."""

import html

ALGO_EVENTS = ("candidate", "approved", "declined", "rejected", "filled", "stop_tightened",
               "exited", "exit", "closed", "scan_error", "manual_rejected")

# Plain-words rules for each strategy, shown on the tab. Keep in step with the code.
STRATEGIES = {
    "orb": {
        "title": "Opening Range Breakout (intraday)",
        "when": "09:30 to 14:30, squared off by 15:10",
        "rules": [
            "Marks the high and low of the first 15 minutes (09:15 to 09:30).",
            "Buys when a 5-minute candle closes above that high and above VWAP; "
            "shorts when one closes below the low and below VWAP.",
            "Stop at the middle of the opening range, fixed at entry and never widened.",
            "No fixed target: at +1R the stop moves to the entry price, then trails 1R "
            "behind the best price, so a strong trend keeps paying until it turns.",
            "Sized so one loss costs at most the per-trade limit, and capped by the capital limit.",
        ],
        "knowledge": "Why it can work: the first 15 minutes absorb overnight news; a clean "
                     "break with volume behind it often runs for the session. Why it fails: "
                     "on flat, choppy days breaks reverse, so it loses small and often.",
    },
    "btst": {
        "title": "BTST options (buy today, sell tomorrow)",
        "when": "Scans from 15:00, buys 15:15 to 15:25, sells 09:15 to 09:45 next day",
        "rules": [
            "A CALL when the stock or index closes in the top 20% of its day range, above "
            "VWAP and its 20-day EMA, with the daily supertrend not down.",
            "A PUT for the mirror image: bottom 20% of the range, below VWAP and the EMA.",
            "Only liquid options (open interest and volume floors).",
            "Sized for a 50% overnight gap against it, never more than the per-trade limit.",
            "Sold in the 09:15 to 09:45 window; the trailing stop takes any profit before that.",
        ],
        "knowledge": "Why it can work: strong closes often carry into the next open. Why it "
                     "fails: an overnight gap the other way, and option decay on flat opens.",
    },
    "gap": {
        "title": "Opening gap on news days (Nifty, Bank Nifty)",
        "when": "09:20 to 09:45, squared off by 15:10",
        "rules": [
            "Overnight news (a crisis, an election result, a big global move) shows up as a gap at 09:15.",
            "When the index opens more than 0.5% away from yesterday's close and is still beyond its "
            "open after the first 5-minute bar, it buys the ATM option that way: a PUT on a gap down, "
            "a CALL on a gap up.",
            "The overnight mood (US futures, Nikkei, crisis and relief words in the news, refreshed all "
            "night) can veto a trade against it.",
            "Entry on a limit 2% under the live premium. Stop 30% below entry, fixed.",
            "No fixed target: at +12% the stop locks 5% profit, then trails, so a crisis-day fall can run.",
        ],
        "knowledge": "Why it can work: big overnight news keeps moving the market for hours after the "
                     "open. Why it fails: many gaps fill in the first hour, so it waits for the first bar "
                     "to confirm the gap is holding.",
    },
}


def strategy_stats(positions):
    """Closed trades per strategy: {name: {trades, wins, pnl_inr}}."""
    out = {}
    for p in positions:
        if p.get("status") != "closed" or p.get("pnl_inr") is None:
            continue
        s = out.setdefault(p.get("strategy") or "other", {"trades": 0, "wins": 0, "pnl_inr": 0.0})
        s["trades"] += 1
        s["wins"] += 1 if p["pnl_inr"] > 0 else 0
        s["pnl_inr"] = round(s["pnl_inr"] + float(p["pnl_inr"]), 2)
    return out


def open_value(positions):
    return round(sum(float(p.get("entry_price") or p.get("entry") or 0) * int(p.get("qty") or 0)
                     for p in positions), 2)


def _money(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "-"
    return ("-" if v < 0 else "") + "Rs " + "{:,.0f}".format(abs(v))


def _cls(v):
    try:
        return "good" if float(v) >= 0 else "bad"
    except (TypeError, ValueError):
        return ""


def _switch(name, on, token):
    if not token:
        return ""
    return ('<form class="ctl" method="post" action="/algo/toggle">'
            '<input type="hidden" name="token" value="%s"><input type="hidden" name="strategy" value="%s">'
            '<input type="hidden" name="action" value="%s"><button type="submit" class="%s">%s</button></form>'
            % (token, html.escape(name), "off" if on else "on", "stop" if on else "",
               "Turn off" if on else "Turn on"))


def strategy_cards(enabled, off, stats, backtests, token):
    cards = []
    for name, info in STRATEGIES.items():
        listed = name in enabled
        on = listed and name not in off
        st = stats.get(name, {"trades": 0, "wins": 0, "pnl_inr": 0})
        rate = "%d%%" % round(100.0 * st["wins"] / st["trades"]) if st["trades"] else "-"
        bt = backtests.get(name) or {}
        bt_line = ("Backtest: %s trades, %s%% wins, net %s" % (bt.get("trades"), bt.get("win_rate_pct"),
                                                              _money(bt.get("net_pnl_inr")))
                   if bt.get("trades") is not None else "Backtest: waiting for data")
        state = ('<span class="tag ok">ON</span>' if on else
                 '<span class="tag bad">%s</span>' % ("OFF" if listed else "NOT IN CONFIG"))
        rules = "".join("<li>%s</li>" % html.escape(r) for r in info["rules"])
        cards.append(
            '<div class="card"><h2>%s %s</h2><p class="muted small">%s</p>'
            '<div class="grid">'
            '<div class="card"><div class="label">Paper trades</div><div class="value">%s</div></div>'
            '<div class="card"><div class="label">Win rate</div><div class="value">%s</div></div>'
            '<div class="card"><div class="label">Paper P&amp;L</div><div class="value %s">%s</div></div>'
            '</div><p class="small">%s</p><ul class="small">%s</ul>'
            '<p class="muted small">%s</p>%s</div>'
            % (html.escape(info["title"]), state, html.escape(info["when"]), st["trades"], rate,
               _cls(st["pnl_inr"]), _money(st["pnl_inr"]), html.escape(bt_line), rules,
               html.escape(info["knowledge"]), _switch(name, on, token) if listed else ""))
    return "".join(cards)


def engine_card(snap):
    a = snap.get("algo") or {}
    cap = a.get("capital_limit") or 0
    used = a.get("open_value") or 0
    pct = min(100, round(100.0 * used / cap)) if cap else 0
    trail = a.get("trail") or {}
    exits = ("Profits run: no fixed target. Stop to entry at +%sR, then trails %sR behind the best price."
             % (trail.get("breakeven_at_r", 1), trail.get("trail_by_r", 1))
             if a.get("let_profits_run") else "Fixed target at %sx the risk." % a.get("min_reward_risk"))
    limits = snap.get("limits") or {}
    return (
        '<div class="card glow"><h2>Algo engine</h2><div class="grid">'
        '<div class="card"><div class="label">Mode</div><div class="value">%s</div></div>'
        '<div class="card"><div class="label">Capital in use</div><div class="value">%s</div>'
        '<div class="muted small">of %s limit (%s%%)</div></div>'
        '<div class="card"><div class="label">Max loss a trade</div><div class="value">%s</div></div>'
        '<div class="card"><div class="label">Max loss a day</div><div class="value">%s</div></div>'
        '</div><p class="small">%s</p><p class="muted small">Every order passes the risk gate: entry window, '
        'trade count, day loss room, one trade per stock, the capital limit and the per-trade loss.</p></div>'
        % (html.escape(snap.get("mode", "").upper()), _money(used), _money(cap), pct,
           _money(limits.get("max_loss_per_trade_inr")), _money(limits.get("max_daily_loss_inr")),
           html.escape(exits)))


def signal_rows(events):
    rows = []
    for e in events:
        if e.get("event") not in ALGO_EVENTS:
            continue
        what = e.get("why") or e.get("reason") or e.get("reply") or e.get("error") or ""
        order = e.get("order") or e.get("signal") or {}
        if not what and order:
            what = "%s %s %s @ %s" % (order.get("side", ""), order.get("qty", ""), order.get("symbol", ""),
                                      order.get("entry", ""))
        if e.get("event") == "stop_tightened":
            what = "stop %s -> %s (price %s)" % (e.get("old"), e.get("new"), e.get("ltp"))
        rows.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            html.escape(str(e.get("at", ""))[11:19]),
            html.escape(str(e.get("strategy") or order.get("strategy") or "")),
            html.escape(str(e.get("event"))), html.escape(str(what))[:160]))
    return "".join(rows[:60]) or '<tr><td colspan="4" class="muted">No signals yet today</td></tr>'


def render_algo(snap, token, css, nav_html, msg=""):
    a = snap.get("algo") or {}
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="theme-color" content="#070b16"><title>NSE Trader Pro - Algo</title>'
        '<style>%s</style></head><body><main>'
        '<header class="top"><div class="brand">NSE Trader <span>Algo</span></div>%s</header>%s%s%s'
        '<div class="card"><h2>Live algo signals today</h2><div class="scroll"><table>'
        '<tr><th>Time</th><th>Strategy</th><th>Event</th><th>Details</th></tr>%s</table></div></div>'
        '<p class="muted small center">As of %s. Switches apply on the bot\'s next scan, within a minute.</p>'
        '</main><script>setTimeout(function(){location.reload()},60000)</script></body></html>'
        % (css, nav_html, '<div class="msg">%s</div>' % html.escape(msg) if msg else "", engine_card(snap),
           strategy_cards(a.get("enabled") or [], set(a.get("off") or []), a.get("stats") or {},
                          snap.get("backtests") or {}, token),
           signal_rows(a.get("events") or []), html.escape(snap.get("as_of", ""))))


def nav(active):
    tabs = [("/", "Dashboard"), ("/algo", "Algo")]
    return '<nav class="tabs">%s</nav>' % "".join(
        '<a href="%s" class="%s">%s</a>' % (href, "on" if href == active else "", label) for href, label in tabs)


NAV_CSS = (".tabs{display:flex;gap:8px;margin-left:auto}.tabs a{padding:6px 14px;border-radius:999px;"
           "border:1px solid var(--line);color:inherit;text-decoration:none;font-weight:600;font-size:13px}"
           ".tabs a.on{background:linear-gradient(135deg,#7c5cff,#00d4ff);color:#fff;border-color:transparent}")
