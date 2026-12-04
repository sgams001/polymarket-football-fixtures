"""信号 → 本地赛程索引（data/matches.json）→ 定向抓取该场事件。

替代按开球窗口全量翻页：先用翻译后的赛程做匹配，再只按 slug 拉
<slug> 与 <slug>-more-markets 两个小请求。
"""

import json
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from match_ttg4 import PAIR_MIN, TEAM_MIN, TIME_TOL, team_score  # noqa: E402

from . import config  # noqa: E402
from .polymarket import http_json  # noqa: E402

CST = timezone(timedelta(hours=8))
FIXTURES = Path(config.ROOT) / "data" / "matches.json"
GROUP_SUFFIXES = (
    "-more-markets",
    "-total-corners",
    "-halftime-result",
    "-exact-score",
    "-first-to-score",
    "-second-half-result",
)


def load_fixtures():
    try:
        payload = json.loads(FIXTURES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    index = []
    for match in payload.get("matches") or []:
        try:
            kickoff = datetime.fromisoformat(str(match["kickoff"]).replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        index.append((kickoff, match))
    index.sort(key=lambda item: item[0])
    return index


def base_slug(slug):
    slug = str(slug or "")
    for suffix in GROUP_SUFFIXES:
        if slug.endswith(suffix):
            return slug[: -len(suffix)]
    return slug


def match_fixture(sig, index):
    try:
        kickoff = datetime.strptime(sig["kickoff"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=CST)
    except (KeyError, TypeError, ValueError):
        return None
    best = None
    for ko, fixture in index:
        if abs(ko - kickoff) > TIME_TOL:
            continue
        s_home = team_score(sig["home"], fixture["home"])
        s_away = team_score(sig["away"], fixture["away"])
        pair = (s_home + s_away) / 2
        if (fixture.get("league") or {}).get("zh") == sig.get("league"):
            pair = min(1.0, pair + 0.03)
        if pair >= PAIR_MIN and min(s_home, s_away) >= TEAM_MIN and (best is None or pair > best[0]):
            best = (pair, fixture)
    return best


def fetch_by_slug(slug):
    query = urllib.parse.urlencode({"slug": slug})
    try:
        payload = http_json(f"{config.GAMMA}/events?{query}", timeout=20, retries=1)
    except Exception:  # noqa: BLE001
        return []
    return [e for e in payload if isinstance(e, dict)] if isinstance(payload, list) else []


def events_for(signals):
    index = load_fixtures()
    if not index:
        return []
    events, seen = [], set()
    for sig in signals:
        best = match_fixture(sig, index)
        if not best:
            continue
        slug = base_slug(best[1].get("slug"))
        if not slug:
            continue
        for candidate in (slug, f"{slug}-more-markets"):
            for event in fetch_by_slug(candidate):
                if event.get("id") in seen:
                    continue
                seen.add(event.get("id"))
                events.append(event)
    return events
