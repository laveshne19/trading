"""Groww credentials: read from the environment (or an untracked .env), never printed.

Accepted variables, in order of preference:
  GROWW_ACCESS_TOKEN                    a token generated today on groww.in
  GROWW_API_KEY + GROWW_TOTP_SECRET     the bot makes the 6-digit TOTP itself
  GROWW_API_KEY + GROWW_API_SECRET      Groww's key + secret ("approval") flow

The .env file is ignored by git. Values are registered with `redact()` so a
broker error that echoes a token never reaches a log or journal in clear.
"""

import base64
import hashlib
import hmac
import logging
import os
import struct
import time
from pathlib import Path

from ..store import PACKAGE_DIR

ENV_NAMES = ("GROWW_ACCESS_TOKEN", "GROWW_API_KEY", "GROWW_TOTP_SECRET", "GROWW_API_SECRET")
_SECRETS = set()


def env_file_candidates():
    return [PACKAGE_DIR / ".env", PACKAGE_DIR.parent / ".env"]


def load_dotenv(paths=None):
    """Read KEY=VALUE lines into os.environ. Existing variables win. Returns files read."""
    read = []
    for path in paths or env_file_candidates():
        path = Path(path)
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key.startswith("export "):
                key = key[len("export "):].strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
        read.append(str(path))
    return read


class Credentials:
    """What is configured, without exposing a value in repr or str."""

    def __init__(self, env=None):
        env = os.environ if env is None else env
        self._values = {k: strip_paste_markers(env.get(k) or "").strip() for k in ENV_NAMES}
        for value in self._values.values():
            register_secret(value)

    def get(self, name):
        return self._values.get(name) or None

    @property
    def method(self):
        if self.get("GROWW_ACCESS_TOKEN"):
            return "access_token"
        if self.get("GROWW_API_KEY") and self.get("GROWW_TOTP_SECRET"):
            return "totp"
        if self.get("GROWW_API_KEY") and self.get("GROWW_API_SECRET"):
            return "api_secret"
        return None

    @property
    def present(self):
        return self.method is not None

    def __repr__(self):
        return "Credentials(method=%r)" % self.method

    __str__ = __repr__


def register_secret(value):
    if value and len(value) >= 4:
        _SECRETS.add(value)


def redact(text):
    """Replace every known secret in text with ***."""
    out = str(text)
    for secret in sorted(_SECRETS, key=len, reverse=True):
        out = out.replace(secret, "***")
    return out


class RedactingFilter(logging.Filter):
    def filter(self, record):
        record.msg = redact(record.getMessage())
        record.args = ()
        return True


PASTE_MARKERS = ("\x1b[200~", "\x1b[201~", "^[[200~", "^[[201~", "[200~", "[201~")


def strip_paste_markers(text):
    """Browser terminals can wrap a paste in bracketed-paste codes; drop them."""
    for marker in PASTE_MARKERS:
        text = text.replace(marker, "")
    return text.replace("\x1b", "")


B32_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567")


def normalize_totp_secret(raw):
    """Base32 secret from what a person pastes: the code under a QR image (any case,
    spaces or dashes) or the whole otpauth:// link the QR encodes. Raises ValueError
    with a hint that never contains the value itself."""
    text = strip_paste_markers(raw or "").strip()
    if text.lower().startswith("otpauth://"):
        from urllib.parse import parse_qs, urlparse
        text = (parse_qs(urlparse(text).query).get("secret") or [""])[0]
    text = "".join(ch for ch in text if ch not in " -\t\n").upper().rstrip("=")
    bad = set(text) - B32_CHARS
    if not text or bad:
        kinds = []
        if any(ch in "0189" for ch in bad):
            kinds.append("digits 0, 1, 8 or 9")
        symbols = sorted(ch for ch in bad if not ch.isalnum())
        if symbols:  # punctuation only, never letters or digits of the secret
            kinds.append("symbols %s" % " ".join(repr(ch) for ch in symbols))
        hint = "this looks like the long TOTP token, not the secret" if len(text) > 100 else \
            "use the short code shown under the QR image"
        raise ValueError("TOTP secret is not valid (%d chars%s): %s"
                         % (len(text), ", has " + " and ".join(kinds) if kinds else "", hint))
    return text + "=" * (-len(text) % 8)


def totp(secret_b32, at=None, digits=6, step=30):
    """RFC 6238 time-based one-time password (what an authenticator app shows)."""
    key = base64.b32decode(normalize_totp_secret(secret_b32))
    counter = int((time.time() if at is None else at) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def get_logger():
    log = logging.getLogger("nse_trader.bot")
    if not any(isinstance(f, RedactingFilter) for f in log.filters):
        log.addFilter(RedactingFilter())
    return log
