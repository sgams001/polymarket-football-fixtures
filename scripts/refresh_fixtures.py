"""本地刷新赛程索引与 TTG4 信号（替代 GitHub Pages 工作流）。"""

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trade import fixtures  # noqa: E402


def main() -> int:
    started = time.time()
    count = fixtures.build()
    print(f"matches.json: {count} fixtures ({time.time() - started:.0f}s)")
    fixtures.merge_signals()
    return 0


if __name__ == "__main__":
    sys.exit(main())
