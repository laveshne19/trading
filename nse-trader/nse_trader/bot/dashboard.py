"""Read-only web dashboard for the bot: mode, limits, today's P&L, positions, events.

Run with `python3 -m nse_trader.bot.dashboard` (the Docker entry script starts it).
It never places, changes or cancels an order and has no buttons. Every request
needs the password in DASHBOARD_PASSWORD (HTTP basic auth, any user name); with
no password set the server refuses to start. Values that look like secrets are
redacted by the journal before they are written, and again here.
"""

import base64
import hmac
import html
import json
import os
from urllib.parse import parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .. import config as config_mod
from .. import store
from ..clock import now_ist, today_str
from .creds import redact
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
<meta http-equiv="refresh" content="%(refresh)d">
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
</style></head><body><main>
<h1>nse-trader bot <span class="tag %(mode_class)s">%(mode)s</span></h1>
<div class="sub">%(as_of)s &middot; refreshes every %(refresh)ds &middot; read-only</div>
<div class="card">%(status)s%(controls)s</div>
<div class="grid">
  <div class="card"><div class="label">Today's booked P&amp;L</div><div class="value %(pnl_class)s">%(pnl)s</div></div>
  <div class="card"><div class="label">Entries today</div><div class="value">%(entries)s / %(max_trades)s</div></div>
  <div class="card"><div class="label">Max loss per trade</div><div class="value">%(per_trade)s</div></div>
  <div class="card"><div class="label">Daily loss limit</div><div class="value">%(per_day)s</div></div>
</div>
<div class="card"><h2>Open positions</h2><div class="scroll"><table>
<tr><th>Symbol</th><th>Side</th><th>Qty</th><th>Entry</th><th>Stop</th><th>Target</th><th>Strategy</th><th>Hold</th></tr>
%(open_rows)s</table></div></div>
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


def render(snap, token=""):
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
        "refresh": REFRESH_SECONDS, "mode": snap["mode"].upper(),
        "mode_class": "bad" if snap["mode"] == "live" else "ok", "as_of": html.escape(snap["as_of"]),
        "status": " ".join(bits), "controls": _controls(snap, token), "pnl": _money(pnl), "pnl_class": "good" if pnl >= 0 else "bad",
        "entries": snap["entries_today"], "max_trades": limits.get("max_trades_per_day"),
        "per_trade": _money(limits.get("max_loss_per_trade_inr")),
        "per_day": _money(limits.get("max_daily_loss_inr")),
        "open_rows": _rows(snap["open_positions"],
                           ["symbol", "side", "qty", "entry_price", "stop", "target", "strategy", "hold"]),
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

        def do_GET(self):
            if not authorized(self.headers.get("Authorization"), password):
                return self._send(401, "Password required", "text/plain; charset=utf-8")
            try:
                snap = snapshot()
            except Exception as exc:  # show the problem, never crash the server
                return self._send(500, "Dashboard error: %s" % redact(str(exc)), "text/plain; charset=utf-8")
            if self.path.startswith("/api/status"):
                return self._send(200, json.dumps(snap, default=str), "application/json")
            if self.path in ("/", "/index.html"):
                return self._send(200, render(snap, control_token(password)), "text/html; charset=utf-8")
            return self._send(404, "Not found", "text/plain; charset=utf-8")

        def do_POST(self):
            if not authorized(self.headers.get("Authorization"), password):
                return self._send(401, "Password required", "text/plain; charset=utf-8")
            if self.path != "/control":
                return self._send(404, "Not found", "text/plain; charset=utf-8")
            length = min(int(self.headers.get("Content-Length") or 0), 1024)
            form = parse_qs(self.rfile.read(length).decode("utf-8", "replace"))
            token = (form.get("token") or [""])[0]
            action = (form.get("action") or [""])[0]
            if not hmac.compare_digest(token.encode(), control_token(password).encode()) \
                    or action not in CONTROL_ACTIONS:
                return self._send(403, "Refused", "text/plain; charset=utf-8")
            set_kill(CONTROL_ACTIONS[action])
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()

    return Handler


def serve(port=None, password=None):
    password = password if password is not None else os.environ.get("DASHBOARD_PASSWORD", "").strip()
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SystemExit("dashboard not started: set DASHBOARD_PASSWORD (at least %d characters)"
                         % MIN_PASSWORD_LENGTH)
    port = int(port or os.environ.get("DASHBOARD_PORT") or DEFAULT_PORT)
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(password))
    print("dashboard on port %d (read-only)" % port, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    serve()
