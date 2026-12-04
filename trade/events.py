"""Gamma 事件缓存：全量扫描单页 10–20 秒，扫描与线上请求路径分离。"""

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config
from .polymarket import fetch_events

CACHE = Path(config.ROOT) / "data" / "events.json"
MAX_AGE = 3 * 3600
KEEP = ("id", "question", "groupItemTitle", "outcomes", "clobTokenIds", "closed")
CST = timezone(timedelta(hours=8))


def refresh(signals=None, max_pages=6, limit=25):
    if not signals:
        return store(fetch_events(max_pages=2, limit=limit))

    from . import discover

    events = discover.events_for(signals)
    if events:
        return store(events)

    return _refresh_windows(signals, max_pages, limit)


def _refresh_windows(signals, max_pages=6, limit=25):
    from .match import find_event
    from .polymarket import event_kickoff, fetch_page

    groups = []
    for sig in signals:
        try:
            ko = datetime.strptime(sig["kickoff"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=CST)
        except (KeyError, TypeError, ValueError):
            continue
        start, stop = ko - timedelta(hours=1), ko + timedelta(hours=4)
        if groups and start <= groups[-1][1]:
            groups[-1] = (groups[-1][0], max(stop, groups[-1][1]), groups[-1][2] + [sig])
        else:
            groups.append((start, stop, [sig]))

    events, seen = [], set()
    for start, stop, sigs in groups:
        window_events = []
        offset = 0
        for _ in range(max_pages):
            try:
                page = fetch_page(start, stop, offset, limit)
            except Exception:  # noqa: BLE001
                break
            if not isinstance(page, list) or not page:
                break
            for event in page:
                if isinstance(event, dict) and event.get("id") not in seen:
                    seen.add(event.get("id"))
                    window_events.append(event)
                    events.append(event)
            index = [(event_kickoff(e), e) for e in window_events]
            index = [(ko, e) for ko, e in index if ko]
            if all(find_event(sig, index) for sig in sigs):
                break
            if len(page) < limit:
                break
            offset += limit
    return store(events)


def slim(event):
    return {
        "id": event.get("id"),
        "title": event.get("title"),
        "slug": event.get("slug"),
        "gameStartTime": event.get("gameStartTime"),
        "startTime": event.get("startTime"),
        "startDate": event.get("startDate"),
        "markets": [
            {k: market.get(k) for k in KEEP}
            for market in event.get("markets") or []
            if isinstance(market, dict)
        ],
    }


def store(events):
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "events": [slim(e) for e in events],
    }
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CACHE)
    return len(payload["events"])


def load(max_age=MAX_AGE):
    try:
        payload = json.loads(CACHE.read_text(encoding="utf-8"))
        age = time.time() - CACHE.stat().st_mtime
    except (OSError, ValueError):
        return None
    if max_age and age > max_age:
        return None
    return payload.get("events") or None
