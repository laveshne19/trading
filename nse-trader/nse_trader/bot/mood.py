"""Overnight mood: are world markets and the news risk-off or risk-on this morning?

Two inputs, both public: US S&P 500 futures and Japan's Nikkei (they trade while
India sleeps), and the latest market headlines scored by crisis and relief
words. The gap strategy uses the label only as a veto, never as an entry.
Word scores are crude; a futures move is what the market actually did.
"""

import re

GLOBAL = {"SPFUT": "ES=F", "NIKKEI": "^N225"}
FUT_LIMIT_PCT = 0.8
SCORE_LIMIT = 3

RISK_OFF_WORDS = ("war", "attack", "missile", "terror", "crash", "plunge", "plunges", "slump", "tumble",
                  "tumbles", "sell-off", "selloff", "recession", "crisis", "sanction", "tariff", "default",
                  "collapse", "panic", "bloodbath", "escalat", "invasion", "downgrade", "rout")
RISK_ON_WORDS = ("rally", "rallies", "surge", "surges", "soar", "soars", "record high", "rate cut", "ceasefire",
                 "peace", "deal", "stimulus", "upgrade", "jumps", "boom", "beats estimates")


def headline_score(headlines):
    """(score, hits): +1 per relief word, -1 per crisis word, across titles."""
    score, hits = 0, []
    for h in headlines or []:
        t = (h.get("title") or "").lower()
        for w in RISK_OFF_WORDS:
            if re.search(r"\b" + re.escape(w), t):
                score -= 1
                hits.append("-" + w)
        for w in RISK_ON_WORDS:
            if re.search(r"\b" + re.escape(w), t):
                score += 1
                hits.append("+" + w)
    return score, hits[:12]


def label(fut_pct, score):
    """risk_off / risk_on / None. A clear futures move decides; headlines decide only alone."""
    if fut_pct is not None and fut_pct <= -FUT_LIMIT_PCT:
        return "risk_off"
    if fut_pct is not None and fut_pct >= FUT_LIMIT_PCT:
        return "risk_on"
    if score <= -SCORE_LIMIT and (fut_pct is None or fut_pct < 0.3):
        return "risk_off"
    if score >= SCORE_LIMIT and (fut_pct is None or fut_pct > -0.3):
        return "risk_on"
    return None


def build(now, quotes, headlines):
    """The mood block for research.json. `quotes` is {name: {change_pct}} from the feed."""
    fut = (quotes.get("SPFUT") or {}).get("change_pct")
    nik = (quotes.get("NIKKEI") or {}).get("change_pct")
    score, hits = headline_score(headlines)
    lab = label(fut, score)
    words = {"risk_off": "Risk-off: expect a weak open, puts favoured",
             "risk_on": "Risk-on: expect a firm open, calls favoured",
             None: "No strong overnight signal"}
    return {"at": now.strftime("%Y-%m-%d %H:%M:%S"), "label": lab, "summary": words[lab],
            "us_futures_pct": fut, "nikkei_pct": nik, "news_score": score, "news_hits": hits}
