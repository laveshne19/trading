"""Automated trading for the user's own Groww account.

Paper trading is the default. Live orders need three things at once: the
--live flag, bot.live_enabled true in data/config.json, and Groww
credentials in an untracked .env file. Every entry is followed at once by an
exchange-side stop order that may only ever be tightened; if that stop cannot
be placed, the position is closed at market.

No strategy here guarantees a profit. The rules limit how much is lost.
"""
