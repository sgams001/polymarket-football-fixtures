"""TTG4 strict/core 信号拉取。"""

import base64
import json
import urllib.request
from datetime import datetime, timedelta, timezone

from . import config

CST = timezone(timedelta(hours=8))
WANTED_TIERS = {"strict", "core"}
TIER_ORDER = {"strict": 0, "core": 1}


def _fetch(date_str: str):
    url = f"{config.TTG4_BASE.rstrip('/')}/api/signals?date={date_str}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    if config.TTG4_USER:
        token = base64.b64encode(f"{config.TTG4_USER}:{config.TTG4_PASS}".encode()).decode()
        req.add_header("Authorization", f"Basic {token}")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def fetch_strict_core(days_back: int = 1, days_ahead: int = 3):
    """strict_core 过滤：只保留 h4p_strict / h4p_core 信号，按开球时间排序去重。"""
    today = datetime.now(CST).date()
    seen, result = set(), []
    for offset in range(-days_back, days_ahead + 1):
        date_str = (today + timedelta(days=offset)).isoformat()
        try:
            payload = _fetch(date_str)
        except Exception:  # noqa: BLE001
            continue
        for sig in payload.get("signals") or []:
            rules = [r for r in sig.get("rules") or [] if r.get("tier") in WANTED_TIERS]
            if not rules:
                continue
            match_id = sig.get("match_id")
            if match_id in seen:
                continue
            seen.add(match_id)
            tier = min(rules, key=lambda r: TIER_ORDER.get(r["tier"], 9))["tier"]
            result.append(
                {
                    "match_id": match_id,
                    "kickoff": sig.get("kickoff"),
                    "league": sig.get("league"),
                    "home": sig.get("home_team"),
                    "away": sig.get("away_team"),
                    "tier": tier,
                    "rules": rules,
                    "market_p4p": sig.get("market_p4p"),
                    "model_p4p": sig.get("model_p4p"),
                    "xg_total": sig.get("xg_total"),
                }
            )
    result.sort(key=lambda s: s["kickoff"] or "")
    return result
