"""HTML pieces for the dashboard's research panel and trade buttons.

Kept apart from dashboard.py (server, auth, status page) so each file stays small.
Every value shown here comes from data/research.json or the bot's own state and
is HTML-escaped. Trade buttons only render when trading is allowed for the
request (HTTPS through the server's gateway): see dashboard.trades_allowed.
"""

import html

from .manual import REQUEST_TTL_SEC


def esc(value):
    return html.escape("" if value is None else str(value))


def pct(value):
    if value is None:
        return '<span class="muted">n/a</span>'
    cls = "good" if value >= 0 else "bad"
    return '<span class="%s">%+.2f%%</span>' % (cls, value)


def num(value, digits=2):
    try:
        return ("{:,.%df}" % digits).format(float(value))
    except (TypeError, ValueError):
        return '<span class="muted">n/a</span>'


def _hidden(token, action, **fields):
    out = ['<input type="hidden" name="token" value="%s">' % esc(token),
           '<input type="hidden" name="action" value="%s">' % esc(action)]
    out += ['<input type="hidden" name="%s" value="%s">' % (esc(k), esc(v)) for k, v in fields.items()]
    return "".join(out)


def position_buttons(pos, token, trades_on):
    if not trades_on or pos.get("status") != "open":
        return ""
    tag = esc(pos.get("tag"))
    stop_to_cost = ""
    if pos.get("side") == "BUY" and float(pos.get("stop") or 0) < float(pos.get("entry_price") or 0):
        stop_to_cost = ('<form method="post" action="/trade" class="inline">%s'
                        '<button class="small">Stop to cost</button></form>'
                        % _hidden(token, "stop_to_cost", tag=tag))
    exit_btn = ('<form method="post" action="/trade" class="inline" '
                'onsubmit="return confirm(\'Exit %s now at market?\')">%s'
                '<button class="small stop">Exit now</button></form>'
                % (esc(pos.get("symbol")), _hidden(token, "exit", tag=tag)))
    return stop_to_cost + exit_btn


def buy_form(token, trades_on, prefill=None):
    if not trades_on:
        return ('<div class="card"><h2>Place a trade</h2><p class="muted">Trade buttons switch on when this page '
                'is opened at its secure https address. On plain http they stay off, so nobody on the same '
                'network can place orders with your password.</p></div>')
    p = prefill or {}
    hold = p.get("hold", "intraday")
    return """<div class="card"><h2>Place a trade</h2>
<form method="post" action="/trade" class="buy" onsubmit="return confirm('Send this buy to the bot? It checks your limits first.')">
%(hidden)s
<label>Groww symbol<input name="symbol" required maxlength="40" placeholder="LAURUSLABS26DEC2900CE" value="%(symbol)s" autocapitalize="characters"></label>
<label>Qty (whole lots)<input name="qty" required inputmode="numeric" value="%(qty)s"></label>
<label>Stop<input name="stop" required inputmode="decimal" value="%(stop)s"></label>
<label>Target<input name="target" required inputmode="decimal" value="%(target)s"></label>
<label>Hold<select name="hold"><option value="intraday"%(intra)s>Intraday (out by 15:10)</option>
<option value="overnight"%(over)s>Overnight BTST (buy 15:15 to 15:25, out by 09:45)</option></select></label>
<button class="go">Buy at market</button>
</form>
<p class="muted small">The bot buys on its next check (within about 20 seconds), places the stop at the exchange
straight away, and refuses the order if it breaks your per-trade, daily or trades-per-day limit. A request
not picked up within %(ttl)d seconds is dropped. Results show under Today's events.</p></div>""" % {
        "hidden": _hidden(token, "buy"), "symbol": esc(p.get("symbol", "")), "qty": esc(p.get("qty", "")),
        "stop": esc(p.get("stop", "")), "target": esc(p.get("target", "")),
        "intra": " selected" if hold == "intraday" else "", "over": " selected" if hold == "overnight" else "",
        "ttl": REQUEST_TTL_SEC}


def _mover_rows(rows):
    if not rows:
        return '<tr><td colspan="3" class="muted">No data yet</td></tr>'
    return "".join("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (esc(r.get("symbol")), num(r.get("ltp")),
                                                                   pct(r.get("change_pct"))) for r in rows)


def _pick_rows(picks, token, trades_on):
    if not picks:
        return ('<tr><td colspan="6" class="muted">No overnight setups yet. The scan starts after 1 PM and '
                'firms up from 3 PM.</td></tr>')
    out = []
    for p in picks:
        view = '<span class="good">CALL</span>' if p.get("option_type") == "CE" else '<span class="bad">PUT</span>'
        fill = ""
        if trades_on and p.get("contract") and p.get("stop") and p.get("target"):
            fill = ('<a class="small" href="/?symbol=%s&qty=%s&stop=%s&target=%s&hold=overnight#trade">Fill order</a>'
                    % (esc(p["contract"]), esc(p.get("lot_size", "")), esc(p["stop"]), esc(p["target"])))
        out.append("<tr><td>%s %s</td><td><code>%s</code></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            esc(p.get("underlying")), view, esc(p.get("contract") or p.get("contract_error") or "n/a"),
            num(p.get("premium")), num(p.get("stop")), num(p.get("target")), fill))
        out.append('<tr class="why"><td colspan="6">%s</td></tr>' % esc(p.get("why")))
    return "".join(out)


def _news_rows(items):
    if not items:
        return '<li class="muted">No headlines yet</li>'
    return "".join('<li><a href="%s" target="_blank" rel="noopener noreferrer">%s</a> <span class="muted">%s</span></li>'
                   % (esc(n.get("link")), esc(n.get("title")), esc(n.get("source"))) for n in items
                   if str(n.get("link", "")).startswith("https://"))


def research_html(report, token, trades_on):
    if not report:
        return '<div class="card"><h2>Market research</h2><p class="muted">First scan is running. Check back in a few minutes.</p></div>'
    if report.get("error"):
        return '<div class="card"><h2>Market research</h2><p class="bad">%s</p></div>' % esc(report["error"])
    idx = "".join('<div class="card"><div class="label">%s</div><div class="value">%s</div><div>%s</div></div>'
                  % (esc(i.get("symbol")), num(i.get("ltp")), pct(i.get("change_pct"))) for i in report.get("indices", []))
    c = report.get("crude") or {}
    if c.get("configured") and c.get("hint"):
        crude = '<div class="card"><div class="label">Crude oil</div><div class="value">%s</div><div class="small">%s</div></div>' % (
            pct(c.get("change_pct")), esc(c.get("hint")))
    else:
        crude = ""
    return """<h2 class="section">Market research <span class="muted small">updated %(at)s</span></h2>
<div class="grid">%(idx)s%(crude)s</div>
<div class="two">
<div class="card"><h2>Top gainers</h2><table><tr><th>Stock</th><th>Price</th><th>Day</th></tr>%(gain)s</table></div>
<div class="card"><h2>Top losers</h2><table><tr><th>Stock</th><th>Price</th><th>Day</th></tr>%(lose)s</table></div>
</div>
<div class="card"><h2>Overnight picks (buy 3:15 to 3:25, sell 9:15 to 9:45)</h2><div class="scroll"><table>
<tr><th>Stock</th><th>Contract</th><th>Premium</th><th>Stop</th><th>Target</th><th></th></tr>%(picks)s</table></div>
<p class="muted small">Picked by the same rules the bot trades: closing near the day's high (call) or low (put),
on the right side of VWAP and the 20-day trend, with a liquid option. Check the chart before you act.</p></div>
<div class="card"><h2>Market news</h2><ul class="news">%(news)s</ul></div>""" % {
        "at": esc(report.get("at")), "idx": idx, "crude": crude,
        "gain": _mover_rows(report.get("gainers")), "lose": _mover_rows(report.get("losers")),
        "picks": _pick_rows(report.get("picks"), token, trades_on), "news": _news_rows(report.get("news"))}


EXTRA_CSS = """
h2.section { margin: 22px 0 10px; font-size: 17px; }
.two { display:grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; }
.two .card { margin: 0 0 14px; }
.muted { color: var(--muted); } .small { font-size: 12px; }
form.inline { display:inline-block; margin: 0 4px 0 0; }
button.small, a.small { padding: 4px 10px; font-size: 12px; border-radius: 6px; }
a.small { border: 1px solid var(--line); text-decoration: none; color: var(--ink); white-space: nowrap; }
button.go { background: var(--good); color: #fff; border-color: var(--good); font-weight: 600; }
form.buy { display:grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 10px; align-items: end; }
form.buy label { display:flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
form.buy input, form.buy select { font: inherit; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--line);
  background: var(--bg); color: var(--ink); min-width: 0; }
tr.why td { color: var(--muted); font-size: 12px; border-bottom: 1px solid var(--line); padding-top: 0; }
ul.news { margin: 0; padding-left: 18px; } ul.news li { margin: 6px 0; }
ul.news a { color: var(--ink); } code { font-size: 12px; }
.hero { display:flex; flex-wrap: wrap; gap: 8px 16px; align-items: baseline; }
"""
