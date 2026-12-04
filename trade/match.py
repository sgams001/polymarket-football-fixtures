"""TTG4 信号 ↔ Polymarket 事件/市场匹配。"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import update as fixture_update  # noqa: E402
from match_ttg4 import PAIR_MIN, TEAM_MIN, TIME_TOL, team_score  # noqa: E402

from .polymarket import event_kickoff, goals_markets, over_price, parse_teams  # noqa: E402

CST = timezone(timedelta(hours=8))
_DICT = fixture_update.ZhDict(ROOT / "data" / "zh-dict.json")
_CACHE = {}


def to_zh(name: str) -> str:
    if name not in _CACHE:
        _CACHE[name] = _DICT.lookup("teams", name) or name
    return _CACHE[name]


def _kickoff(sig):
    return datetime.strptime(sig["kickoff"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=CST)


def match_signals(signals, events):
    index = [(event_kickoff(event), event) for event in events]
    index = [(ko, event) for ko, event in index if ko]
    matched = []
    for sig in signals:
        try:
            ko = _kickoff(sig)
        except (KeyError, ValueError, TypeError):
            continue
        best = None
        for eko, event in index:
            if abs(eko - ko) > TIME_TOL:
                continue
            teams = parse_teams(event.get("title"))
            if not teams:
                continue
            home_en, away_en = teams
            s_home = team_score(sig["home"], {"zh": to_zh(home_en), "en": home_en})
            s_away = team_score(sig["away"], {"zh": to_zh(away_en), "en": away_en})
            pair = (s_home + s_away) / 2
            if pair >= PAIR_MIN and min(s_home, s_away) >= TEAM_MIN and (best is None or pair > best[0]):
                best = (pair, event, teams)
        if not best:
            continue
        pair, event, teams = best
        markets = {}
        for line, info in goals_markets(event).items():
            price, odds, depth = over_price(info["token_id"])
            markets[line] = {**info, "price": price, "odds": odds, "depth": depth}
        if not markets:
            continue
        matched.append(
            {
                **sig,
                "score": round(pair, 3),
                "event_id": event.get("id"),
                "event_slug": event.get("slug"),
                "event_title": event.get("title"),
                "pm_home": teams[0],
                "pm_away": teams[1],
                "pm_kickoff": event_kickoff(event).isoformat().replace("+00:00", "Z"),
                "markets": markets,
            }
        )
    return matched
