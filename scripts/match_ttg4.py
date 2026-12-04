"""离线匹配：TTG4 竞彩场次 ↔ Polymarket 赛程，验证重合率。

时间主键（TTG4 北京时间 → UTC，容差 ±20 分钟）+ 双队名相似度。
TTG4 侧复用其 team_aliases 归一化（竞彩简称 → 全称）。
"""

import argparse
import json
import os
import re
import sqlite3
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

TTG4_ROOT = Path(os.environ.get("TTG4_ROOT", r"E:\网页\ttg4-signal"))
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(TTG4_ROOT))

try:
    from ttg4_team_aliases import normalize_team, loose_normalize
except Exception:
    from app.engine.team_aliases import normalize_team, loose_normalize

CST = timezone(timedelta(hours=8))
TIME_TOL = timedelta(minutes=20)
TEAM_MIN = 0.62
PAIR_MIN = 0.70


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", s.lower())
    s = re.sub(r"^top(?=[\u4e00-\u9fff])", "", s)
    s = re.sub(r"\d{2,}$", "", s)
    s = s.replace("洛", "罗")
    return s


def zh_score(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 2 and short in long_:
        return 0.60 + 0.30 * len(short) / len(long_)
    r = SequenceMatcher(None, a, b).ratio()
    return r if r >= 0.72 else 0.0


def team_score(tt_name: str, pm: dict) -> float:
    tt_variants = {normalize_team(tt_name), loose_normalize(tt_name)}
    best = max(zh_score(v, pm.get("zh", "")) for v in tt_variants)
    if best == 0.0 and re.search(r"[a-z]", tt_name, re.I):
        best = max(zh_score(v, pm.get("en", "")) for v in tt_variants)
    return best


def to_utc(kickoff: str) -> datetime:
    return datetime.strptime(kickoff, "%Y-%m-%d %H:%M:%S").replace(tzinfo=CST).astimezone(timezone.utc)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pm", required=True, help="Polymarket matches.json")
    ap.add_argument("--ttg4-db", default=str(TTG4_ROOT / "data" / "app.db"))
    ap.add_argument("--since", default="2026-12-04", help="TTG4 起算日期（开球日，北京时间）")
    ap.add_argument("--json", help="输出明细 JSON 路径")
    args = ap.parse_args()

    pm_data = json.loads(Path(args.pm).read_text(encoding="utf-8"))
    pm_matches = pm_data.get("matches", [])
    print(f"Polymarket: {len(pm_matches)} 场  updatedAt={pm_data.get('updatedAt')}")

    con = sqlite3.connect(args.ttg4_db)
    rows = con.execute(
        "select league, home_team, away_team, kickoff from fixtures "
        "where date(kickoff) >= ? order by kickoff",
        (args.since,),
    ).fetchall()
    con.close()
    print(f"TTG4: {len(rows)} 场（{args.since} 起）")

    pm_index = []
    for m in pm_matches:
        ko = datetime.fromisoformat(m["kickoff"].replace("Z", "+00:00"))
        pm_index.append((ko, m))
    pm_index.sort(key=lambda x: x[0])

    results = []
    for league, home, away, kickoff in rows:
        ko = to_utc(kickoff)
        cands = []
        for pm_ko, m in pm_index:
            if abs(pm_ko - ko) > TIME_TOL:
                continue
            s_home = team_score(home, m["home"])
            s_away = team_score(away, m["away"])
            pair = (s_home + s_away) / 2
            if m.get("league", {}).get("zh") == league:
                pair = min(1.0, pair + 0.03)
            cands.append((pair, s_home, s_away, m))
        cands.sort(key=lambda c: -c[0])
        accepted = bool(cands) and cands[0][0] >= PAIR_MIN and min(cands[0][1], cands[0][2]) >= TEAM_MIN
        results.append({
            "ttg4": {"league": league, "home": home, "away": away,
                     "kickoff_utc": ko.isoformat().replace("+00:00", "Z")},
            "accepted": accepted,
            "best": None if not cands else {
                "pair": round(cands[0][0], 3),
                "home": round(cands[0][1], 3),
                "away": round(cands[0][2], 3),
                "pm_home": cands[0][3]["home"]["zh"],
                "pm_away": cands[0][3]["away"]["zh"],
                "pm_league": cands[0][3]["league"]["zh"],
            },
            "has_time_candidate": bool(cands),
        })

    matched = [r for r in results if r["accepted"]]
    no_time = [r for r in results if not r["has_time_candidate"]]
    low_name = [r for r in results if r["has_time_candidate"] and not r["accepted"]]

    print(f"\n=== 结果 ===")
    print(f"接受匹配: {len(matched)}/{len(results)} = {len(matched) / max(len(results), 1):.0%}")
    print(f"无同时刻候选（Polymarket 未挂该场）: {len(no_time)}")
    print(f"有时间候选但队名不过阈值: {len(low_name)}")

    if matched:
        print("\n样例（TTG4 → Polymarket）:")
        for r in matched[:10]:
            b = r["best"]
            t = r["ttg4"]
            print(f"  {t['home']} vs {t['away']}  →  {b['pm_home']} vs {b['pm_away']}"
                  f"  [{t['league']}→{b['pm_league']} score={b['pair']}]")
    if low_name:
        print("\n队名分歧样例:")
        for r in low_name[:10]:
            b = r["best"]
            t = r["ttg4"]
            print(f"  {t['home']} vs {t['away']}  ~  {b['pm_home']} vs {b['pm_away']}"
                  f"  (h={b['home']} a={b['away']})")
    if no_time:
        print("\nPolymarket 无同时刻候场的样例:")
        for r in no_time[:10]:
            t = r["ttg4"]
            print(f"  {t['league']} {t['home']} vs {t['away']}  {t['kickoff_utc']}")

    if args.json:
        Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n明细已写入 {args.json}")


if __name__ == "__main__":
    main()
