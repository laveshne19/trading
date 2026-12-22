"""Web dashboard for the bot: status, limits, P&L, positions, research and trade buttons.

Run with `python3 -m nse_trader.bot.dashboard` (the Docker entry script starts it).
Every request needs the password in DASHBOARD_PASSWORD (HTTP basic auth, any user
name); with no password set the server refuses to start.

The page itself never talks to Groww. Stop/Start writes the bot's kill switch;
trade buttons (buy, exit, stop to cost) queue a request file that the running bot
picks up, checks against the risk limits and carries out (see manual.py). Trade
buttons work only over HTTPS through the server's own gateway (trades_allowed),
so a password sent over plain http can never be used to place an order.
"""

import base64
import hmac
import html
import ipaddress
import json
import os
from urllib.parse import parse_qs, urlencode, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .. import config as config_mod
from .. import store
from ..clock import now_ist, today_str
from . import dashboard_view as view
from . import manual
from .creds import redact
from .research import RESEARCH_FILE
from .state import BotState, kill_status, set_kill

DEFAULT_PORT = 8095
EVENTS_SHOWN = 40
LOG_LINES_SHOWN = 25
LAST_RUN_LOG = "last_run.log"
REFRESH_SECONDS = 30
MIN_PASSWORD_LENGTH = 12


def _mode(cfg):
    return "live" if (cfg.get("bot") or {}).get("live_enabled") else "paper"


def snapshot(now=None):
    """Everything the page shows, as plain data (also served at /api/status)."""
    now = now or now_ist()
    day = today_str(now)
    cfg = config_mod.load()
    bot_cfg = cfg.get("bot") or {}
    mode = _mode(cfg)
    state = BotState(mode)
    summary = state.day_summary(day)
    closed_today = [p for p in state.positions.values()
                    if p.get("status") == "closed" and str(p.get("closed_at", "")).startswith(day)]
    log_path = store.path_of(LAST_RUN_LOG)
    log_tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_LINES_SHOWN:] \
        if log_path.exists() else []
    return {
        "as_of": now.strftime("%Y-%m-%d %H:%M:%S IST"),
        "mode": mode,
        "day": day,
        "kill_switch": kill_status(),
        "halted": state.halted.get(day),
        "entries_today": summary.get("entries", 0),
        "realised_pnl_inr": summary.get("realised_pnl_inr", 0),
        "limits": {k: bot_cfg.get(k) for k in ("max_loss_per_trade_inr", "max_daily_loss_inr",
                                                "max_trades_per_day")},
        "open_positions": state.open_positions(),
        "closed_today": closed_today,
        "events": [e for e in state.events() if str(e.get("at", "")).startswith(day)][-EVENTS_SHOWN:][::-1],
        "log_tail": [redact(line) for line in log_tail],
        "research": store.read_json(RESEARCH_FILE, None),
    }


def _money(value):
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return html.escape(str(value))
    sign = "-" if number < 0 else ""
    return "%s&#8377;%s" % (sign, "{:,.0f}".format(abs(number)))


def _rows(items, cols):
    if not items:
        return '<tr><td colspan="%d" class="empty">None</td></tr>' % len(cols)
    out = []
    for item in items:
        cells = []
        for col in cols:
            value = item.get(col)
            text = _money(value) if col.endswith("_inr") else html.escape("" if value is None else str(value))
            cells.append("<td>%s</td>" % text)
        out.append("<tr>%s</tr>" % "".join(cells))
    return "".join(out)


def _open_rows(positions, token, trades_on):
    if not positions:
        return '<tr><td colspan="9" class="empty">None</td></tr>'
    out = []
    for p in positions:
        cells = [html.escape(str(p.get(c, ""))) for c in ("symbol", "side", "qty", "entry_price", "stop",
                                                          "target", "strategy", "hold")]
        cells.append(view.position_buttons(p, token, trades_on))
        out.append("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in cells))
    return "".join(out)


def _event_rows(events):
    rows = []
    for e in events:
        details = ", ".join("%s: %s" % (k, v) for k, v in e.items()
                            if k not in ("at", "event", "source") and not isinstance(v, (dict, list)))
        rows.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            html.escape(str(e.get("at", ""))[11:19]), html.escape(str(e.get("event", ""))),
            html.escape(redact(details))))
    return "".join(rows) or '<tr><td colspan="3" class="empty">No events yet today</td></tr>'


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
%(refresh_tag)s
<title>nse-trader bot</title>
<style>
:root { color-scheme: light dark; --bg:#f6f7f9; --card:#fff; --ink:#1b1f24; --muted:#6b7280;
        --line:#e5e7eb; --good:#0f7b4f; --bad:#b42318; }
@media (prefers-color-scheme: dark) { :root { --bg:#0f1115; --card:#171a21; --ink:#e7e9ee;
        --muted:#9aa3b2; --line:#272c36; --good:#3ccf8e; --bad:#ff6b5e; } }
* { box-sizing: border-box; }
body { margin:0; font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
       background:var(--bg); color:var(--ink); }
main { max-width: 980px; margin: 0 auto; padding: 16px; }
h1 { font-size: 20px; margin: 4px 0 2px; } h2 { font-size: 15px; margin: 0 0 8px; }
.sub { color: var(--muted); font-size: 13px; margin-bottom: 14px; }
.grid { display:grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 14px; }
.card { background: var(--card); border:1px solid var(--line); border-radius: 10px; padding: 12px 14px; margin-bottom: 14px; }
.grid .card { margin: 0; }
.label { color: var(--muted); font-size: 12px; }
.value { font-size: 22px; font-weight: 600; font-variant-numeric: tabular-nums; }
.good { color: var(--good); } .bad { color: var(--bad); }
.tag { display:inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; border:1px solid currentColor; }
.tag.ok { color: var(--good); } .tag.bad { color: var(--bad); }
table { width:100%%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
th, td { text-align:left; padding: 6px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { color: var(--muted); font-weight: 500; } .empty { color: var(--muted); }
.scroll { overflow-x: auto; }
form.ctl { display:inline-block; margin: 8px 8px 0 0; }
button { font: inherit; padding: 8px 14px; border-radius: 8px; border: 1px solid var(--line);
         background: var(--card); color: var(--ink); cursor: pointer; }
button.stop { border-color: var(--bad); color: var(--bad); }
pre { margin:0; white-space: pre-wrap; font-size: 12px; color: var(--muted); }
.msg { padding: 10px 14px; border-radius: 10px; margin-bottom: 14px; border: 1px solid var(--line); background: var(--card); }
%(extra_css)s
</style></head><body><main>
<h1>nse-trader bot <span class="tag %(mode_class)s">%(mode)s</span></h1>
<div class="sub">%(as_of)s &middot; refreshes every %(refresh)ds &middot; %(access)s</div>
%(msg)s<div class="card">%(status)s%(controls)s</div>
<div class="grid">
  <div class="card"><div class="label">Today's booked P&amp;L</div><div class="value %(pnl_class)s">%(pnl)s</div></div>
  <div class="card"><div class="label">Entries today</div><div class="value">%(entries)s / %(max_trades)s</div></div>
  <div class="card"><div class="label">Max loss per trade</div><div class="value">%(per_trade)s</div></div>
  <div class="card"><div class="label">Daily loss limit</div><div class="value">%(per_day)s</div></div>
</div>
<div class="card"><h2>Open positions</h2><div class="scroll"><table>
<tr><th>Symbol</th><th>Side</th><th>Qty</th><th>Entry</th><th>Stop</th><th>Target</th><th>Strategy</th><th>Hold</th><th></th></tr>
%(open_rows)s</table></div></div>
%(research)s
<div id="trade">%(buy_form)s</div>
<div class="card"><h2>Closed today</h2><div class="scroll"><table>
<tr><th>Symbol</th><th>Qty</th><th>Entry</th><th>Exit</th><th>P&amp;L</th><th>Reason</th></tr>
%(closed_rows)s</table></div></div>
<div class="card"><h2>Today's events</h2><div class="scroll"><table>
<tr><th>Time</th><th>Event</th><th>Details</th></tr>%(event_rows)s</table></div></div>
<div class="card"><h2>Bot log (last lines)</h2><pre>%(log)s</pre></div>
</main></body></html>"""


CONTROL_ACTIONS = {"stop": "stop", "flatten": "flatten", "resume": None}


def control_token(password):
    """Per-password form token, so another site cannot post to /control (CSRF)."""
    return hmac.new(password.encode(), b"nse-trader-control", "sha256").hexdigest()[:32]


def _controls(snap, token):
    if not token:
        return ""
    def button(action, label, cls=""):
        return ('<form class="ctl" method="post" action="/control">'
                '<input type="hidden" name="token" value="%s"><input type="hidden" name="action" value="%s">'
                '<button type="submit" class="%s">%s</button></form>' % (token, action, cls, label))
    if snap["kill_switch"]:
        return "<div>" + button("resume", "Start bot again") + "</div>"
    return "<div>" + button("stop", "Stop new trades", "stop") + \
        button("flatten", "Stop and close bot trades", "stop") + "</div>"


def render(snap, token="", trades_on=False, prefill=None, msg=""):
    pnl = float(snap["realised_pnl_inr"] or 0)
    limits = snap["limits"]
    bits = []
    if snap["kill_switch"]:
        bits.append('<span class="tag bad">Kill switch: %s</span>' % html.escape(snap["kill_switch"]))
    if snap["halted"]:
        bits.append('<span class="tag bad">Halted: %s</span>' % html.escape(str(snap["halted"])))
    if not bits:
        bits.append('<span class="tag ok">Running normally</span>')
    return PAGE % {
        "refresh": REFRESH_SECONDS,
        # no auto-refresh while a buy form is being filled in, so typed values are not lost
        "refresh_tag": "" if prefill else '<meta http-equiv="refresh" content="%d">' % REFRESH_SECONDS,
        "extra_css": view.EXTRA_CSS,
        "access": "trading buttons on (secure)" if trades_on else "view and stop only",
        "msg": '<div class="msg">%s</div>' % html.escape(msg) if msg else "",
        "buy_form": view.buy_form(token, trades_on, prefill),
        "research": view.research_html(snap.get("research"), token, trades_on), "mode": snap["mode"].upper(),
        "mode_class": "bad" if snap["mode"] == "live" else "ok", "as_of": html.escape(snap["as_of"]),
        "status": " ".join(bits), "controls": _controls(snap, token), "pnl": _money(pnl), "pnl_class": "good" if pnl >= 0 else "bad",
        "entries": snap["entries_today"], "max_trades": limits.get("max_trades_per_day"),
        "per_trade": _money(limits.get("max_loss_per_trade_inr")),
        "per_day": _money(limits.get("max_daily_loss_inr")),
        "open_rows": _open_rows(snap["open_positions"], token, trades_on),
        "closed_rows": _rows(snap["closed_today"],
                             ["symbol", "qty", "entry_price", "exit_price", "pnl_inr", "exit_reason"]),
        "event_rows": _event_rows(snap["events"]),
        "log": html.escape("\n".join(snap["log_tail"])) or "No log yet",
    }


def authorized(header, password):
    """True when an HTTP basic-auth header carries the password (user name ignored)."""
    if not password or not header or not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:], validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return False
    _, _, given = decoded.partition(":")
    return hmac.compare_digest(given.encode(), password.encode())


def trades_allowed(client_ip, forwarded_proto):
    """Trade buttons only for HTTPS requests that arrive through the server's own gateway.

    The gateway (Caddy) terminates HTTPS and connects from a private Docker address,
    adding X-Forwarded-Proto: https. A request straight to the public port comes
    from a public address, so a forged header from the internet does not count."""
    try:
        private = ipaddress.ip_address(client_ip).is_private
    except ValueError:
        return False
    return private and (forwarded_proto or "").lower() == "https"


TRADE_MESSAGES = {"buy": "Buy sent to the bot. It checks your limits and places the order within about 20 seconds.",
                  "exit": "Exit sent to the bot. It closes the position within about 20 seconds.",
                  "stop_to_cost": "Stop-to-cost sent to the bot."}


def make_handler(password):
    class Handler(BaseHTTPRequestHandler):
        server_version = "nse-trader"

        def log_message(self, fmt, *args):  # keep request lines out of the log
            return

        def _send(self, code, body, ctype):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            if code == 401:
                self.send_header("WWW-Authenticate", 'Basic realm="nse-trader", charset="UTF-8"')
            self.end_headers()
            self.wfile.write(data)

        def _trades_on(self):
            return trades_allowed(self.client_address[0], self.headers.get("X-Forwarded-Proto"))

        def _redirect(self, msg=""):
            self.send_response(303)
            self.send_header("Location", "/" + ("?" + urlencode({"msg": msg[:300]}) if msg else ""))
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            if not authorized(self.headers.get("Authorization"), password):
                return self._send(401, "Password required", "text/plain; charset=utf-8")
            try:
                snap = snapshot()
            except Exception as exc:  # show the problem, never crash the server
                return self._send(500, "Dashboard error: %s" % redact(str(exc)), "text/plain; charset=utf-8")
            url = urlparse(self.path)
            if url.path.startswith("/api/status"):
                return self._send(200, json.dumps(snap, default=str), "application/json")
            if url.path in ("/", "/index.html"):
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                prefill = {k: q[k] for k in ("symbol", "qty", "stop", "target", "hold") if q.get(k)} or None
                trades_on = self._trades_on()
                page = render(snap, control_token(password), trades_on, prefill if trades_on else None,
                              q.get("msg", "")[:300])
                return self._send(200, page, "text/html; charset=utf-8")
            return self._send(404, "Not found", "text/plain; charset=utf-8")

        def do_POST(self):
            if not authorized(self.headers.get("Authorization"), password):
                return self._send(401, "Password required", "text/plain; charset=utf-8")
            if self.path not in ("/control", "/trade"):
                return self._send(404, "Not found", "text/plain; charset=utf-8")
            try:
                length = min(int(self.headers.get("Content-Length") or 0), 2048)
            except ValueError:
                length = 0
            form = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode("utf-8", "replace")).items()}
            token, action = form.get("token", ""), form.get("action", "")
            if not hmac.compare_digest(token.encode(), control_token(password).encode()):
                return self._send(403, "Refused", "text/plain; charset=utf-8")
            if self.path == "/control":
                if action not in CONTROL_ACTIONS:
                    return self._send(403, "Refused", "text/plain; charset=utf-8")
                set_kill(CONTROL_ACTIONS[action])
                return self._redirect()
            if not self._trades_on():
                return self._send(403, "Trading buttons work only on the secure https address",
                                  "text/plain; charset=utf-8")
            try:
                manual.submit(_mode(config_mod.load()), form)
            except ValueError as exc:
                return self._redirect("Not sent: %s" % exc)
            return self._redirect(TRADE_MESSAGES.get(action, "Sent to the bot."))

    return Handler


def serve(port=None, password=None):
    password = password if password is not None else os.environ.get("DASHBOARD_PASSWORD", "").strip()
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SystemExit("dashboard not started: set DASHBOARD_PASSWORD (at least %d characters)"
                         % MIN_PASSWORD_LENGTH)
    port = int(port or os.environ.get("DASHBOARD_PORT") or DEFAULT_PORT)
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(password))
    print("dashboard on port %d" % port, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    serve()
