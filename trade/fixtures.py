"""本地生成赛程索引：移植 GitHub Pages 的抓取 + 翻译 + TTG4 合并。"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import update as site_update  # noqa: E402

from . import config  # noqa: E402

MATCHES = Path(config.ROOT) / "data" / "matches.json"


def build(online=None):
    if online is None:
        online = config.ONLINE_TRANSLATE
    events = site_update.fetch_window_events()
    matches = site_update.build_matches(events, online=online)
    if not matches:
        return 0
    payload = {
        "updatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "count": len(matches),
        "matches": matches,
    }
    MATCHES.parent.mkdir(parents=True, exist_ok=True)
    tmp = MATCHES.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(MATCHES)
    return len(matches)


def merge_signals():
    import merge_ttg4

    return merge_ttg4.main()
