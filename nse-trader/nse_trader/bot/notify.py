"""Phone alerts for the bot through ntfy (free app for Android and iOS).

Set NTFY_TOPIC in nse-trader/.env to a long, hard-to-guess name and subscribe
to the same topic in the ntfy app. Anyone who knows the topic can read the
alerts, so treat it like a password. No topic set means no alerts.
Alerts never stop the bot: a failed send is logged and ignored.
"""

import logging
import os
import urllib.request

NTFY_SERVER = "https://ntfy.sh"
TIMEOUT_SECONDS = 5

# event -> (title, priority). Only events a person should see on their phone.
ALERT_EVENTS = {
    "filled": ("Entry filled", "default"),
    "exited": ("Position closed", "default"),
    "stop_placed": ("Stop placed", "low"),
    "stop_tightened": ("Stop moved up", "low"),
    "declined": ("Entry skipped", "low"),
    "stop_failed": ("STOP ORDER FAILED", "urgent"),
    "exit_failed": ("EXIT FAILED", "urgent"),
    "UNPROTECTED_POSITION": ("UNPROTECTED POSITION: check Groww now", "urgent"),
    "halted": ("Trading halted for today", "high"),
    "tick_error": ("Bot error", "high"),
}

_SKIP_FIELDS = {"at", "event", "source"}
log = logging.getLogger(__name__)


def format_alert(record):
    """Return (title, priority, body) for an alert-worthy record, else None."""
    event = record.get("event")
    if event not in ALERT_EVENTS:
        return None
    title, priority = ALERT_EVENTS[event]
    parts = ["%s: %s" % (k, v) for k, v in record.items() if k not in _SKIP_FIELDS and not isinstance(v, (dict, list))]
    body = "%s | %s" % (record.get("at", ""), ", ".join(parts))
    return title, priority, body[:900]


def send(record, topic=None, opener=urllib.request.urlopen):
    """Push one journal record to the phone if it is alert-worthy. Never raises."""
    topic = topic if topic is not None else os.environ.get("NTFY_TOPIC", "").strip()
    alert = format_alert(record)
    if not topic or not alert:
        return False
    title, priority, body = alert
    mode = os.environ.get("NSE_BOT_MODE_LABEL", "")
    req = urllib.request.Request(
        "%s/%s" % (NTFY_SERVER, topic),
        data=body.encode("utf-8"),
        headers={"Title": ("[%s] %s" % (mode, title)) if mode else title, "Priority": priority},
        method="POST",
    )
    try:
        with opener(req, timeout=TIMEOUT_SECONDS):
            return True
    except Exception as exc:  # alerts must never stop trading
        log.warning("phone alert not sent: %s", exc)
        return False
