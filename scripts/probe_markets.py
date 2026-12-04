"""Phase 0 探测：strict/core 信号 → Polymarket goals 市场（2.5/3.5）→ 实时报价/欧赔。

用法：python scripts/probe_markets.py [--json out.json]
需要能访问 gamma-api.polymarket.com 与 clob.polymarket.com（国内网络会被墙）。
"""

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trade import config, events as events_cache  # noqa: E402
from trade.match import match_signals  # noqa: E402
from trade.signals import fetch_strict_core  # noqa: E402


def reachable(url: str, timeout: int = 6) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            resp.read(64)
        return True
    except Exception:  # noqa: BLE001
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="明细输出路径")
    args = ap.parse_args()

    signals = fetch_strict_core()
    print(f"[1/3] TTG4 strict/core 信号: {len(signals)} 场", flush=True)
    if not signals:
        print("没有 strict/core 信号，结束")
        return 0

    if not reachable(f"{config.GAMMA}/events?limit=1"):
        print("[x] 本机访问不了 gamma-api.polymarket.com（约 6 秒内无响应）")
        print("    这是预期中的网络限制；请把仓库放到欧洲服务器上运行：")
        print("    python3 scripts/probe_markets.py")
        return 2

    events = events_cache.load()
    source = "cache"
    if events is None:
        try:
            events_cache.refresh(signals)
            events = events_cache.load() or []
            source = "live"
        except Exception as exc:  # noqa: BLE001
            print(f"[x] 拉取 Polymarket 事件失败: {exc}")
            return 2
    print(f"[2/3] Polymarket soccer 事件: {len(events)} 个（{source}）")

    matched = match_signals(signals, events)
    print(f"[3/3] 匹配到含 goals 市场的场次: {len(matched)}\n")

    for item in matched:
        print(f'{item["home"]} vs {item["away"]}  [{item["league"]}]  {item["tier"]}  '
              f'match={item["score"]}  xG={item["xg_total"]}  P4+={item["market_p4p"]}')
        print(f'    Polymarket: {item["event_title"]}  ({item["pm_kickoff"]})')
        for line in sorted(item["markets"], key=float, reverse=True):
            m = item["markets"][line]
            mark = " ←4+" if line == "3.5" else ""
            print(f'    大 {line}: 卖一 {m["price"]} USDC  欧赔 {m["odds"]}  '
                  f'可成交 {m["depth"]} USDC  token={m["token_id"][:12]}…{mark}')
        print()

    unmatched = [s for s in signals if s["match_id"] not in {m["match_id"] for m in matched}]
    if unmatched:
        print("未找到 goals 市场的信号:")
        for s in unmatched:
            print(f'  {s["league"]} {s["home"]} vs {s["away"]} {s["kickoff"]} ({s["tier"]})')

    if args.json:
        Path(args.json).write_text(json.dumps(matched, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n明细已写入 {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
