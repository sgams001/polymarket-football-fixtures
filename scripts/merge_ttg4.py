"""把 TTG4 的 4+ 信号匹配到 Polymarket 赛程，生成 data/signals.json。

环境变量：TTG4_BASE（必填，含子路径，如 https://host/ttg4）、TTG4_USER、TTG4_PASS。
未配置或拉取失败时保留上一版 signals.json（不覆盖）。
"""

import base64
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from match_ttg4 import PAIR_MIN, TEAM_MIN, TIME_TOL, team_score, to_utc

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CST = timezone(timedelta(hours=8))
TIER_ORDER = {"strict": 0, "core": 1, "watch": 2}


def pm_key(m: dict) -> str:
    return f"{m['kickoff']}|{m['league']['en']}|{m['home']['en']}|{m['away']['en']}"


def fetch_signals(base: str, date_str: str, user: str, password: str) -> dict:
    url = f"{base.rstrip('/')}/api/signals?date={date_str}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    if user:
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        req.add_header("Authorization", f"Basic {token}")
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.load(resp)


def main() -> int:
    base = os.environ.get("TTG4_BASE", "").strip()
    if not base:
        print("[skip] TTG4_BASE 未配置，保留现有 signals.json")
        return 0

    pm_path = DATA / "matches.json"
    if not pm_path.exists():
        print("[warn] data/matches.json 不存在")
        return 0
    matches = json.loads(pm_path.read_text(encoding="utf-8")).get("matches", [])
    index = [(datetime.fromisoformat(m["kickoff"].replace("Z", "+00:00")), m) for m in matches]

    today = datetime.now(CST).date()
    signals = {}
    version = None
    for offset in range(-1, 4):
        d = (today + timedelta(days=offset)).isoformat()
        try:
            payload = fetch_signals(base, d, os.environ.get("TTG4_USER", ""), os.environ.get("TTG4_PASS", ""))
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError) as exc:
            print(f"[warn] 拉取 {d} 失败: {exc}")
            continue
        version = payload.get("version") or version
        for sig in payload.get("signals", []):
            kickoff = datetime.strptime(sig["kickoff"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=CST)
            best = None
            for pm_ko, m in index:
                if abs(pm_ko - kickoff) > TIME_TOL:
                    continue
                s_home = team_score(sig["home_team"], m["home"])
                s_away = team_score(sig["away_team"], m["away"])
                pair = (s_home + s_away) / 2
                if m.get("league", {}).get("zh") == sig.get("league"):
                    pair = min(1.0, pair + 0.03)
                if pair >= PAIR_MIN and min(s_home, s_away) >= TEAM_MIN and (best is None or pair > best[0]):
                    best = (pair, m)
            if not best:
                continue
            rules = sig.get("rules") or []
            tier = min((r.get("tier", "watch") for r in rules), key=lambda t: TIER_ORDER.get(t, 9), default="watch")
            signals[pm_key(best[1])] = {
                "tier": tier,
                "rules": [{"tier": r.get("tier"), "name": r.get("name"), "odds": r.get("odds")} for r in rules],
                "market_p4p": sig.get("market_p4p"),
                "model_p4p": sig.get("model_p4p"),
                "xg_total": sig.get("xg_total"),
                "ttg4_match_id": sig.get("match_id"),
                "link": f"{base.rstrip('/')}/match/{sig.get('match_id')}",
            }

    if not signals:
        print("[warn] 未匹配到任何信号，保留现有 signals.json")
        return 0

    out = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "version": version,
        "count": len(signals),
        "signals": signals,
    }
    (DATA / "signals.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"[info] signals.json: {len(signals)} 场")
    return 0


if __name__ == "__main__":
    sys.exit(main())
