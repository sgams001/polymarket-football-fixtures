import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


GAMMA = env("PM_GAMMA", "https://gamma-api.polymarket.com")
CLOB = env("PM_CLOB", "https://clob.polymarket.com")

TTG4_BASE = env("TTG4_BASE", "http://43.139.17.37/ttg4")
TTG4_USER = env("TTG4_USER")
TTG4_PASS = env("TTG4_PASS")

PRIVATE_KEY = env("POLY_PRIVATE_KEY")
FUNDER = env("POLY_FUNDER")
SIGNATURE_TYPE = int(env("POLY_SIGNATURE_TYPE", "0") or 0)

DRY_RUN = env("TRADE_DRY_RUN", "1").lower() not in ("0", "false", "no")
DEFAULT_AMOUNT = float(env("TRADE_DEFAULT_AMOUNT", "10") or 10)
MAX_AMOUNT = float(env("TRADE_MAX_AMOUNT", "20") or 20)

SITE_USER = env("TRADE_USER")
SITE_PASS = env("TRADE_PASS")

DB_PATH = env("TRADE_DB", str(ROOT / "data" / "trade.db"))
PRICE_LINES = tuple(x.strip() for x in env("TRADE_LINES", "2.5,3.5").split(",") if x.strip())
ONLINE_TRANSLATE = env("TRADE_TRANSLATE", "1").lower() not in ("0", "false", "no")
