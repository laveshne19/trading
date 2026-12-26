"""HTML for the premium dashboard: live ticker, market pulse, heatmap, signals, picks, trade panel.

Kept apart from dashboard.py (server, auth, status) so each file stays small.
Every value comes from data/live.json, data/research.json or the bot's own
state, and is HTML-escaped. Trade buttons render only when trading is allowed
for the request (HTTPS through the server's gateway): see dashboard.trades_allowed.
Prices update in place every LIVE_POLL_MS through /api/live without a reload.
"""

import html
import json
from datetime import datetime

from ..clock import now_ist
from .manual import REQUEST_TTL_SEC

LIVE_POLL_MS = 15000
PAGE_RELOAD_MS = 120000
NAMES = {"NIFTY": "NIFTY 50", "BANKNIFTY": "BANK NIFTY", "INDIAVIX": "INDIA VIX", "BRENT": "BRENT CRUDE"}


def esc(value):
    return html.escape("" if value is None else str(value))


def num(value, digits=2):
    try:
        return ("{:,.%df}" % digits).format(float(value))
    except (TypeError, ValueError):
        return "&ndash;"


def pct(value):
    if value is None:
        return '<span class="muted">&ndash;</span>'
    value = round(float(value), 2) + 0.0  # no "-0.00"
    return '<span class="%s">%s%.2f%%</span>' % ("up" if value >= 0 else "dn", "+" if value >= 0 else "", value)


def spark_svg(closes, prev=None, w=120, h=34):
    pts = [c for c in (closes or []) if c is not None]
    if len(pts) < 2:
        return '<svg class="spark" width="%d" height="%d"></svg>' % (w, h)
    lo, hi = min(pts + ([prev] if prev else [])), max(pts + ([prev] if prev else []))
    span = (hi - lo) or 1
    xy = ["%.1f,%.1f" % (i * w / (len(pts) - 1), h - 2 - (p - lo) / span * (h - 4)) for i, p in enumerate(pts)]
    up = pts[-1] >= (prev or pts[0])
    base = ""
    if prev:
        y = h - 2 - (prev - lo) / span * (h - 4)
        base = '<line x1="0" x2="%d" y1="%.1f" y2="%.1f" class="base"/>' % (w, y, y)
    return ('<svg class="spark %s" width="%d" height="%d" viewBox="0 0 %d %d" preserveAspectRatio="none">%s'
            '<polyline points="%s"/></svg>' % ("up" if up else "dn", w, h, w, h, base, " ".join(xy)))


def _hidden(token, action, **fields):
    out = ['<input type="hidden" name="token" value="%s">' % esc(token),
           '<input type="hidden" name="action" value="%s">' % esc(action)]
    out += ['<input type="hidden" name="%s" value="%s">' % (esc(k), esc(v)) for k, v in fields.items()]
    return "".join(out)


# -- live market -------------------------------------------------------------
def ticker(live):
    quotes = (live or {}).get("quotes") or {}
    items = "".join('<span class="tk" data-q="%s"><b>%s</b> <i class="px">%s</i> <i class="ch">%s</i></span>' % (
        esc(s), esc(NAMES.get(s, s)), num(q.get("last")), pct(q.get("change_pct"))) for s, q in quotes.items())
    if not items:
        return '<div class="tape"><div class="muted pad">Live prices start with the next research run.</div></div>'
    return '<div class="tape"><div class="track">%s%s</div></div>' % (items, items)


def gauge(b):
    mood = int((b or {}).get("mood", 50))
    angle = -90 + mood * 1.8
    return """<div class="card gauge"><div class="label">Market mood</div>
<svg viewBox="0 0 200 110" class="g"><defs><linearGradient id="gg" x1="0" x2="1"><stop offset="0" stop-color="#ff4d6d"/>
<stop offset=".5" stop-color="#ffd166"/><stop offset="1" stop-color="#2ee59d"/></linearGradient></defs>
<path d="M15 100 A85 85 0 0 1 185 100" stroke="url(#gg)" stroke-width="16" fill="none" stroke-linecap="round"/>
<line x1="100" y1="100" x2="100" y2="30" class="needle" transform="rotate(%d 100 100)"/><circle cx="100" cy="100" r="7" class="hub"/></svg>
<div class="gv"><b data-mood>%s</b> <span class="muted" data-adv>%s up &middot; %s down</span></div></div>""" % (
        angle, esc((b or {}).get("label", "No data")), esc((b or {}).get("advancers", 0)), esc((b or {}).get("decliners", 0)))


def pulse(live):
    quotes = (live or {}).get("quotes") or {}
    cards = []
    for s in ("NIFTY", "BANKNIFTY", "INDIAVIX", "BRENT"):
        q = quotes.get(s) or {}
        cards.append('<div class="card idx" data-q="%s"><div class="label">%s</div><div class="big px">%s</div>'
                     '<div class="ch">%s</div>%s</div>' % (esc(s), esc(NAMES[s]), num(q.get("last")),
                                                            pct(q.get("change_pct")), spark_svg(q.get("closes"), q.get("prev_close"))))
    return '<div class="pulse">%s%s</div>' % ("".join(cards), gauge((live or {}).get("breadth")))


def heatmap(live):
    quotes = (live or {}).get("quotes") or {}
    rows = [(s, q) for s, q in quotes.items() if s not in NAMES and q.get("change_pct") is not None]
    rows.sort(key=lambda x: x[1]["change_pct"], reverse=True)
    if not rows:
        return ""
    tiles = "".join('<div class="tile" data-q="%s" data-ch="%.2f"><b>%s</b><span class="px">%s</span><span class="ch">%s</span></div>'
                    % (esc(s), q["change_pct"], esc(s), num(q.get("last")), pct(q["change_pct"])) for s, q in rows)
    return '<div class="card"><h2>Heatmap <span class="muted small">live, by day change</span></h2><div class="heat">%s</div></div>' % tiles


# -- research ----------------------------------------------------------------
def sector_bars(sectors):
    if not sectors:
        return ""
    top = max(abs(s["change_pct"]) for s in sectors) or 1
    bars = "".join('<div class="sb"><span class="sn">%s</span><span class="track2"><span class="fill %s" style="width:%d%%">'
                   '</span></span><span class="sv">%s</span><span class="muted small">%s</span></div>' % (
                       esc(s["sector"]), "up" if s["change_pct"] >= 0 else "dn", max(4, abs(s["change_pct"]) / top * 100),
                       pct(s["change_pct"]), esc(s.get("leader"))) for s in sectors)
    return '<div class="card"><h2>Sector strength</h2>%s</div>' % bars


def _badge(verdict):
    cls = {"Strong bullish": "sb2", "Bullish": "b1", "Neutral": "n0", "Bearish": "r1", "Strong bearish": "sr2"}.get(verdict, "n0")
    return '<span class="badge %s">%s</span>' % (cls, esc(verdict))


def _score_bar(score):
    w = abs(int(score or 0)) / 2
    side = "right" if (score or 0) >= 0 else "left"
    return '<span class="score"><span class="sfill %s" style="width:%d%%"></span><i>%+d</i></span>' % (
        side, w, int(score or 0))


def signals(rows):
    if not rows:
        return ""
    body = "".join('<tr><td><b>%s</b><div class="muted small">%s</div></td><td class="px">%s</td><td>%s</td><td>%s</td>'
                   '<td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr><tr class="why"><td colspan="8">%s</td></tr>' % (
                       esc(r["symbol"]), esc(r.get("sector")), num(r.get("last")), pct(r.get("change_pct")),
                       esc(r.get("rsi") if r.get("rsi") is not None else "-"), _score_bar(r.get("score")),
                       _badge(r.get("verdict")),
                       ('<span class="pill %s">%s</span>' % ("up" if r["side"] == "CALL" else "dn", r["side"])) if r.get("side") else "-",
                       ("%.1f%%" % r["room_pct"]) if r.get("room_pct") else ("breakout" if r.get("side") else "-"),
                       esc(r.get("why"))) for r in rows)
    return """<div class="card"><h2>Deep analysis <span class="muted small">trend, momentum, RSI, supertrend and room to the
20-day high/low, scored -100 to +100</span></h2><div class="scroll"><table class="sig"><tr><th>Stock</th><th>Price</th><th>Day</th>
<th>RSI</th><th>Score</th><th>Verdict</th><th>Idea</th><th>Room</th></tr>%s</table></div></div>""" % body


def picks_html(picks, trades_on):
    if not picks:
        return ('<div class="card"><h2>Overnight picks</h2><p class="muted">No strong closing setups right now. '
                'This list fills from 1 PM and firms up after 3 PM: strong trend, closing at the day\'s edge, room left.</p></div>')
    cards = []
    for p in picks:
        call = p["side"] == "CALL"
        cards.append('<div class="pick %s"><div class="ph"><b>%s</b><span class="pill %s">%s</span></div>'
                     '<div class="big">%s <span class="small">%s</span></div><code>%s</code>'
                     '<div class="small muted">Score %+d &middot; closes at %d%% of today\'s range &middot; room %s</div>'
                     '<div class="small">%s</div></div>' % (
                         "up" if call else "dn", esc(p["symbol"]), "up" if call else "dn", p["side"], num(p["last"]),
                         pct(p.get("change_pct")), esc(p.get("contract_hint")), p["score"], p["range_pos"],
                         ("%.1f%%" % p["room_pct"]) if p.get("room_pct") else "breakout", esc(p.get("why"))))
    return ('<div class="card"><h2>Overnight picks <span class="muted small">buy 3:15 to 3:25, sell 9:15 to 9:45</span></h2>'
            '<div class="picks">%s</div><p class="muted small">Contract shows expiry and side; pick the at-the-money strike in '
            'Groww and check its premium and volume before buying.</p></div>' % "".join(cards))


def movers(report):
    def rows(items):
        return "".join("<tr><td><b>%s</b></td><td>%s</td><td>%s</td></tr>" % (esc(r["symbol"]), num(r.get("last")),
                                                                               pct(r.get("change_pct"))) for r in items or [])
    return ('<div class="two"><div class="card"><h2>Top gainers</h2><table>%s</table></div>'
            '<div class="card"><h2>Top losers</h2><table>%s</table></div></div>' % (rows(report.get("gainers")),
                                                                                       rows(report.get("losers"))))


def news_html(items):
    lis = "".join('<li><a href="%s" target="_blank" rel="noopener noreferrer">%s</a> <span class="muted small">%s</span></li>'
                  % (esc(n["link"]), esc(n.get("title")), esc(n.get("source"))) for n in items or []
                  if str(n.get("link", "")).startswith("https://"))
    return '<div class="card"><h2>Market news</h2><ul class="news">%s</ul></div>' % (lis or '<li class="muted">No headlines yet</li>')


def mood_html(mood):
    """Overnight mood card: US futures, Nikkei and the headline score."""
    if not mood:
        return ""
    cls = {"risk_off": "dn", "risk_on": "up"}.get(mood.get("label"), "muted")

    def pct(v):
        return "&ndash;" if v is None else '<span class="%s">%+.2f%%</span>' % ("up" if v >= 0 else "dn", v)
    hits = ", ".join(esc(h) for h in mood.get("news_hits") or []) or "none"
    return ('<div class="card"><div class="label">Overnight mood <span class="muted small">%s</span></div>'
            '<p class="%s"><b>%s</b></p><p class="small">US futures %s &middot; Nikkei %s &middot; news score %s</p>'
            '<p class="muted small">Words found: %s</p></div>') % (
        esc(mood.get("at")), cls, esc(mood.get("summary")), pct(mood.get("us_futures_pct")),
        pct(mood.get("nikkei_pct")), esc(mood.get("news_score")), hits)


AI_VIEW = {"up": ("up", "Leaning up"), "down": ("dn", "Leaning down"), "sideways": ("muted", "Sideways"),
           "unclear": ("muted", "Unclear")}


AI_MAX_AGE_H = 6


def _ai_is_old(ai, now):
    try:
        at = datetime.strptime(ai.get("at") or "", "%Y-%m-%d %H:%M")
    except ValueError:
        return True
    return ((now or now_ist()).replace(tzinfo=None) - at).total_seconds() > AI_MAX_AGE_H * 3600


def ai_html(ai, now=None):
    """The AI's written view. Opinion only: the bot never trades on it."""
    if not ai:
        return ""
    head = '<div class="card"><h2>AI view <span class="muted small">%s</span></h2>' % esc(ai.get("at") or "")
    warn = '<p class="muted small">Last update failed at %s. It will try again.</p>' % esc(ai["error_at"]) \
        if ai.get("error") else ""
    if not ai.get("summary"):
        return head + (warn or '<p class="muted small">No view yet</p>') + "</div>"
    if _ai_is_old(ai, now):
        return head + '<p class="muted small">This view is too old to use, so it is hidden.</p>%s</div>' % warn
    cls, label = AI_VIEW.get(ai.get("view"), AI_VIEW["unclear"])
    watch = "".join('<li><b>%s</b> <span class="%s">%s</span> <span class="muted small">at %s</span><br>%s '
                    '<span class="muted small">Wrong if: %s</span></li>' % (
                        esc(w.get("symbol")), "up" if w.get("side") == "CALL" else "dn", esc(w.get("side")),
                        num(w.get("last")), esc(w.get("reason")), esc(w.get("risk"))) for w in ai.get("watch") or [])
    risks = "".join("<li>%s</li>" % esc(r) for r in ai.get("risks") or [])
    return "".join([head, '<p class="%s"><b>%s</b></p><p>%s</p>' % (cls, label, esc(ai["summary"])),
                    '<div class="label">Worth watching</div><ul class="news">%s</ul>' % watch if watch else "",
                    '<div class="label">Risks</div><ul class="news">%s</ul>' % risks if risks else "", warn,
                    '<p class="muted small">AI opinion from public news and prices. It can be wrong, and the bot '
                    'does not trade on it.</p></div>'])


def research_html(report, live, token, trades_on, ai=None):
    report = report or {}
    head = '<h2 class="section">Live market <span class="muted small" data-live-at>%s</span></h2>' % esc(
        (live or {}).get("at", "waiting for first prices"))
    parts = [head, pulse(live), heatmap(live)]
    if report.get("rows"):
        parts += ['<h2 class="section">Research <span class="muted small">updated %s</span></h2>' % esc(report.get("at")),
                  picks_html(report.get("picks"), trades_on), sector_bars(report.get("sectors")), movers(report),
                  signals(report.get("rows"))]
    else:
        parts.append('<div class="card muted">Deep analysis is running. It appears here within a few minutes.</div>')
    parts.append(ai_html(ai))
    parts.append(mood_html(report.get("mood")))
    parts.append(news_html(report.get("news")))
    if (live or {}).get("source"):
        parts.append('<p class="muted small center">%s. Analysis is a guide, not a guarantee: check the chart before you trade.</p>'
                     % esc(live["source"]))
    return "".join(parts)


# -- track record --------------------------------------------------------------
def _money(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "&ndash;"
    return '<span class="%s">%s&#8377;%s</span>' % ("up" if v >= 0 else "dn", "-" if v < 0 else "+", "{:,.0f}".format(abs(v)))


def _bt_card(title, r):
    if not r:
        return ('<div class="card"><div class="label">%s</div><p class="muted small">Runs automatically once Groww market '
                'data is active (Trading API subscription), then every weekday at 8 AM.</p></div>' % esc(title))
    if r.get("error"):
        return ('<div class="card"><div class="label">%s</div><p class="muted small">Waiting for Groww market data: %s</p></div>'
                % (esc(title), esc(r["error"])))
    return ('<div class="card"><div class="label">%s &middot; %s days</div><div class="big">%s</div>'
            '<div class="small">%s trades &middot; win rate %s%% &middot; avg win %s &middot; avg loss %s</div>'
            '<div class="small muted">Worst drawdown %s &middot; charges %s</div></div>' % (
                esc(title), esc(r.get("days")), _money(r.get("net_pnl_inr")), esc(r.get("trades")),
                esc(r.get("win_rate_pct")), _money(r.get("avg_win_inr")), _money(r.get("avg_loss_inr")),
                _money(-abs(float(r.get("max_drawdown_inr") or 0))), _money(-abs(float(r.get("charges_inr") or 0)))))


def track_record(backtests, paper_days):
    total = sum(d["pnl_inr"] for d in paper_days)
    trades = sum(d["trades"] for d in paper_days)
    wins = sum(d["wins"] for d in paper_days)
    rows = "".join("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
        esc(d["day"]), d["trades"], "%d%%" % round(100 * d["wins"] / d["trades"]) if d["trades"] else "-",
        _money(d["pnl_inr"])) for d in paper_days) or '<tr><td colspan="4" class="muted">No paper trades yet</td></tr>'
    paper = ('<div class="card"><div class="label">Paper trading so far</div><div class="big">%s</div>'
             '<div class="small">%d trades &middot; win rate %s</div><table class="mini"><tr><th>Day</th><th>Trades</th>'
             '<th>Wins</th><th>P&amp;L</th></tr>%s</table></div>' % (
                 _money(total), trades, ("%d%%" % round(100 * wins / trades)) if trades else "-", rows))
    return ('<h2 class="section">Track record <span class="muted small">go live only if these hold up</span></h2>'
            '<div class="pulse">%s%s%s</div><p class="muted small">Backtests replay the bot\'s own rules on past Groww '
            'candles after charges. BTST option results are modelled from the stock\'s move and are a rough guide only. '
            'Past results do not promise future profit.</p>' % (
                _bt_card("Backtest: intraday breakout (ORB)", backtests.get("orb")),
                _bt_card("Backtest: overnight BTST", backtests.get("btst")), paper))


# -- trading -----------------------------------------------------------------
def position_buttons(pos, token, trades_on):
    if not trades_on or pos.get("status") != "open":
        return ""
    tag = esc(pos.get("tag"))
    stop_to_cost = ""
    if pos.get("side") == "BUY" and float(pos.get("stop") or 0) < float(pos.get("entry_price") or 0):
        stop_to_cost = ('<form method="post" action="/trade" class="inline">%s<button class="small">Stop to cost</button></form>'
                        % _hidden(token, "stop_to_cost", tag=tag))
    exit_btn = ('<form method="post" action="/trade" class="inline" onsubmit="return confirm(\'Exit %s now at market?\')">%s'
                '<button class="small stop">Exit now</button></form>' % (esc(pos.get("symbol")), _hidden(token, "exit", tag=tag)))
    return stop_to_cost + exit_btn


def buy_form(token, trades_on, prefill=None, why_off=""):
    if not trades_on:
        return ('<div class="card"><h2>Place a trade</h2><p class="muted">Trade buttons are off on this connection%s. '
                'Open <b>https://bot.147-93-96-18.sslip.io</b> to place trades. On plain http they stay off, so nobody '
                'on the same network can place orders with your password.</p></div>' % (": " + esc(why_off) if why_off else ""))
    p = prefill or {}
    hold = p.get("hold", "intraday")
    return """<div class="card glow"><h2>Place a trade</h2>
<form method="post" action="/trade" class="buy" onsubmit="return confirm('Send this buy to the bot? It checks your limits first.')">
%(hidden)s
<label>Groww symbol<input name="symbol" required maxlength="40" placeholder="LAURUSLABS26DEC2900CE" value="%(symbol)s" autocapitalize="characters"></label>
<label>Qty (whole lots)<input name="qty" required inputmode="numeric" value="%(qty)s"></label>
<label>Stop<input name="stop" required inputmode="decimal" value="%(stop)s"></label>
<label>Target<input name="target" required inputmode="decimal" value="%(target)s"></label>
<label>Hold<select name="hold"><option value="intraday"%(intra)s>Intraday (out by 15:10)</option>
<option value="overnight"%(over)s>Overnight BTST (buy 15:15 to 15:25, out by 09:45)</option></select></label>
<button class="go">Buy at market</button></form>
<p class="muted small">The bot buys on its next check (about 20 seconds), places the stop at the exchange straight away,
and refuses the order if it breaks your per-trade, daily or trades-per-day limit. A request not picked up within %(ttl)d
seconds is dropped. Results show under Today's events.</p></div>""" % {
        "hidden": _hidden(token, "buy"), "symbol": esc(p.get("symbol", "")), "qty": esc(p.get("qty", "")),
        "stop": esc(p.get("stop", "")), "target": esc(p.get("target", "")),
        "intra": " selected" if hold == "intraday" else "", "over": " selected" if hold == "overnight" else "",
        "ttl": REQUEST_TTL_SEC}


LIVE_JS = """<script>
(function(){
  function fmt(n){return n==null?'\\u2013':Number(n).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2});}
  function ch(c){if(c==null)return '<span class="muted">\\u2013</span>';return '<span class="'+(c>=0?'up':'dn')+'">'+(c>=0?'+':'')+c.toFixed(2)+'%%</span>';}
  function tint(el,c){if(!el.classList.contains('tile'))return;var a=Math.min(Math.abs(c)/3,1)*0.55+0.12;
    el.style.background=c>=0?'rgba(46,229,157,'+a+')':'rgba(255,77,109,'+a+')';}
  document.querySelectorAll('.tile').forEach(function(t){tint(t,parseFloat(t.dataset.ch||0));});
  function tick(){fetch('/api/live',{cache:'no-store'}).then(function(r){return r.ok?r.json():null;}).then(function(d){
    if(!d||!d.quotes)return;
    Object.keys(d.quotes).forEach(function(s){var q=d.quotes[s];
      document.querySelectorAll('[data-q="'+s+'"]').forEach(function(el){
        var p=el.querySelector('.px'),c=el.querySelector('.ch');
        if(p){var old=p.textContent,nw=fmt(q.last);if(old!==nw){p.textContent=nw;el.classList.remove('flash');void el.offsetWidth;el.classList.add('flash');}}
        if(c)c.innerHTML=ch(q.change_pct);if(q.change_pct!=null)tint(el,q.change_pct);});});
    var at=document.querySelector('[data-live-at]');if(at)at.textContent=d.at;
    if(d.breadth){var m=document.querySelector('[data-mood]');if(m)m.textContent=d.breadth.label;
      var a=document.querySelector('[data-adv]');if(a)a.textContent=d.breadth.advancers+' up \\u00b7 '+d.breadth.decliners+' down';
      var n=document.querySelector('.needle');if(n)n.setAttribute('transform','rotate('+(-90+d.breadth.mood*1.8)+' 100 100)');}
  }).catch(function(){});}
  setInterval(tick,%(poll)d);
  setInterval(function(){var f=document.activeElement;if(document.hidden||(f&&(f.tagName==='INPUT'||f.tagName==='SELECT')))return;
    if(location.search.indexOf('symbol=')>=0)return;location.reload();},%(reload)d);
  function clock(){var e=document.getElementById('clock');if(e)e.textContent=new Date().toLocaleTimeString('en-IN',{timeZone:'Asia/Kolkata'})+' IST';}
  clock();setInterval(clock,1000);
})();
</script>""" % {"poll": LIVE_POLL_MS, "reload": PAGE_RELOAD_MS}


CSS = """
:root{color-scheme:dark;--bg:#070b16;--bg2:#0d1426;--card:rgba(20,28,52,.72);--ink:#e9eefb;--muted:#8a96b8;
--line:rgba(130,150,210,.16);--up:#2ee59d;--dn:#ff4d6d;--acc:#7c5cff;--acc2:#00d4ff;--gold:#ffd166}
*{box-sizing:border-box}
body{margin:0;font:14.5px/1.45 Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);
background:radial-gradient(1200px 600px at 10% -10%,rgba(124,92,255,.25),transparent 60%),
radial-gradient(900px 500px at 100% 0%,rgba(0,212,255,.16),transparent 60%),var(--bg);min-height:100vh}
main{max-width:1180px;margin:0 auto;padding:14px 16px 40px}
header.top{display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;padding:14px 18px;border-radius:16px;
background:linear-gradient(120deg,rgba(124,92,255,.35),rgba(0,212,255,.18));border:1px solid var(--line);margin-bottom:12px}
.brand{font-size:21px;font-weight:800;letter-spacing:.2px}
.brand span{background:linear-gradient(90deg,#b9a7ff,#00d4ff);-webkit-background-clip:text;background-clip:text;color:transparent}
.sub{color:var(--muted);font-size:12.5px}#clock{font-variant-numeric:tabular-nums;font-weight:600;margin-left:auto}
h2{font-size:15px;margin:0 0 10px}h2.section{font-size:17px;margin:22px 2px 10px}
.card{background:var(--card);backdrop-filter:blur(10px);border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin-bottom:14px;
box-shadow:0 10px 30px rgba(0,0,0,.25)}
.card.glow{border-color:rgba(124,92,255,.5);box-shadow:0 0 0 1px rgba(124,92,255,.25),0 10px 40px rgba(124,92,255,.18)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-bottom:14px}.grid .card{margin:0}
.label{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.6px}
.value,.big{font-size:23px;font-weight:700;font-variant-numeric:tabular-nums}
.up{color:var(--up)}.dn{color:var(--dn)}.good{color:var(--up)}.bad{color:var(--dn)}.muted{color:var(--muted)}.small{font-size:12px}
.center{text-align:center}.pad{padding:10px}
.tag{display:inline-block;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid currentColor}
.tag.ok{color:var(--up)}.tag.bad{color:var(--dn)}
.tape{overflow:hidden;border:1px solid var(--line);border-radius:12px;background:rgba(10,16,32,.8);margin-bottom:14px;white-space:nowrap}
.track{display:inline-block;padding:9px 0;animation:tape 90s linear infinite}.tape:hover .track{animation-play-state:paused}
.tk{display:inline-block;margin:0 22px;font-size:13px}.tk i{font-style:normal;margin-left:6px;font-variant-numeric:tabular-nums}
@keyframes tape{from{transform:translateX(0)}to{transform:translateX(-50%)}}
.pulse{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:14px}.pulse .card{margin:0}
.spark{display:block;margin-top:8px;width:100%}.spark polyline{fill:none;stroke-width:2}.spark.up polyline{stroke:var(--up)}
.spark.dn polyline{stroke:var(--dn)}.spark .base{stroke:var(--muted);stroke-dasharray:3 3;stroke-width:1;opacity:.6}
.gauge .g{width:100%;max-width:230px;display:block;margin:4px auto 0}.needle{stroke:#fff;stroke-width:3;stroke-linecap:round;transition:transform .8s}
.hub{fill:#fff}.gv{text-align:center;font-size:14px}
.heat{display:grid;grid-template-columns:repeat(auto-fill,minmax(104px,1fr));gap:6px}
.tile{border-radius:10px;padding:8px 9px;display:flex;flex-direction:column;gap:1px;font-size:12px;background:rgba(255,255,255,.05);
transition:background .6s}.tile b{font-size:12.5px}.tile .ch span{color:#fff;font-weight:700}
.flash{animation:fl .9s}@keyframes fl{0%{box-shadow:0 0 0 2px var(--gold)}100%{box-shadow:0 0 0 0 transparent}}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px}.two .card{margin:0 0 14px}
table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:middle}
th{color:var(--muted);font-weight:600;font-size:12px}.empty{color:var(--muted)}.scroll{overflow-x:auto}
tr.why td{color:var(--muted);font-size:11.5px;padding-top:0}
.sb{display:grid;grid-template-columns:130px 1fr 70px 90px;gap:10px;align-items:center;margin:7px 0;font-size:13px}
.track2{height:10px;background:rgba(255,255,255,.06);border-radius:99px;overflow:hidden}
.fill{display:block;height:100%;border-radius:99px}.fill.up{background:linear-gradient(90deg,#14b87a,#2ee59d)}
.fill.dn{background:linear-gradient(90deg,#c9184a,#ff4d6d)}
.badge{padding:3px 9px;border-radius:999px;font-size:11.5px;font-weight:700;white-space:nowrap}
.sb2{background:rgba(46,229,157,.2);color:var(--up)}.b1{background:rgba(46,229,157,.1);color:#8ff0c6}
.n0{background:rgba(255,255,255,.07);color:var(--muted)}.r1{background:rgba(255,77,109,.1);color:#ff9fb1}.sr2{background:rgba(255,77,109,.22);color:var(--dn)}
.pill{padding:2px 9px;border-radius:999px;font-size:11.5px;font-weight:800}.pill.up{background:rgba(46,229,157,.18);color:var(--up)}
.pill.dn{background:rgba(255,77,109,.18);color:var(--dn)}
.score{position:relative;display:inline-block;width:110px;height:16px;background:rgba(255,255,255,.06);border-radius:99px;overflow:hidden}
.score i{position:absolute;inset:0;text-align:center;font-style:normal;font-size:11px;line-height:16px;font-weight:700}
.sfill{position:absolute;top:0;bottom:0}.sfill.right{left:50%;background:linear-gradient(90deg,#14b87a,#2ee59d)}
.sfill.left{right:50%;background:linear-gradient(270deg,#c9184a,#ff4d6d)}
.picks{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}
.pick{border-radius:12px;padding:12px;border:1px solid var(--line);background:rgba(255,255,255,.03);display:flex;flex-direction:column;gap:5px}
.pick.up{border-color:rgba(46,229,157,.45)}.pick.dn{border-color:rgba(255,77,109,.45)}.ph{display:flex;justify-content:space-between}
code{font-size:12px;color:var(--gold)}
form.ctl{display:inline-block;margin:8px 8px 0 0}form.inline{display:inline-block;margin:0 4px 0 0}
button{font:inherit;padding:8px 14px;border-radius:10px;border:1px solid var(--line);background:rgba(255,255,255,.06);color:var(--ink);cursor:pointer}
button.stop{border-color:rgba(255,77,109,.6);color:var(--dn)}button.small{padding:4px 10px;font-size:12px}
button.go{background:linear-gradient(90deg,#14b87a,#2ee59d);color:#04120b;border:0;font-weight:800}
form.buy{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;align-items:end}
form.buy label{display:flex;flex-direction:column;gap:4px;font-size:12px;color:var(--muted)}
form.buy input,form.buy select{font:inherit;padding:9px 10px;border-radius:10px;border:1px solid var(--line);background:rgba(5,9,20,.8);color:var(--ink);min-width:0}
ul.news{margin:0;padding-left:18px}ul.news li{margin:7px 0}ul.news a{color:var(--ink);text-decoration:none}ul.news a:hover{color:var(--acc2)}
table.mini{margin-top:8px;font-size:12px}table.mini td,table.mini th{padding:4px 6px}
pre{margin:0;white-space:pre-wrap;font-size:12px;color:var(--muted)}
.msg{padding:10px 14px;border-radius:12px;margin-bottom:12px;border:1px solid rgba(255,209,102,.5);background:rgba(255,209,102,.08)}
@media(max-width:560px){.sb{grid-template-columns:96px 1fr 62px}.sb .small{display:none}.value,.big{font-size:20px}}
"""
