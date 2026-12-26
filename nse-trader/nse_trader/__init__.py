"""NSE day-trading helpers for a Groww account.

Plain standard-library Python. Nothing here talks to Groww or places an
order: Claude fetches data through the Groww connector, hands it to these
tools as JSON files or flags, and the tools do the arithmetic, the rule
checks and the paperwork. Every order is placed by the user in the Groww app.
"""

__version__ = "1.0.0"
