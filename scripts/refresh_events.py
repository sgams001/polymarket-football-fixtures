"""刷新 Gamma 事件缓存（只抓 strict/core 信号开球前后的窗口）。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trade import events  # noqa: E402
from trade.signals import fetch_strict_core  # noqa: E402

if __name__ == "__main__":
    sigs = fetch_strict_core()
    count = events.refresh(sigs)
    print(f"{count} events cached ({len(sigs)} signals) -> {events.CACHE}")
