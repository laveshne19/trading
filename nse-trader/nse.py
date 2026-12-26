#!/usr/bin/env python3
"""Entry point: python3 nse-trader/nse.py <command>. See nse_trader/cli.py."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nse_trader.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
