"""Where the files live and how they are read and written.

Everything sits in one folder: nse-trader/data by default, or the folder
named in NSE_TRADER_DATA. Writes go through a temp file so a crash never
leaves half a JSON file behind.
"""

import json
import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent.parent


def data_dir():
    root = os.environ.get("NSE_TRADER_DATA")
    path = Path(root) if root else PACKAGE_DIR / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def path_of(name):
    return data_dir() / name


def read_json(name_or_path, default=None):
    """Read a file by absolute/relative path, or by name inside the data folder."""
    path = Path(name_or_path)
    if not path.exists():
        path = path_of(str(name_or_path))
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(name, payload):
    path = path_of(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    return path
