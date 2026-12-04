"""Polymarket 只读 API 封装：事件发现、goals 市场解析、CLOB 报价。"""

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from . import config

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
TITLE_SPLIT = re.compile(r"\s+(?:vs\.?|v\.?|versus)\s+", re.I)
MARKET_SUFFIX = re.compile(r"\s+[-–]\s+[^-–]+$")
TOTAL_RE = re.compile(r"(total\s*goals|over\s*/\s*under|o/u|goals\s+over|over\s+total)", re.I)
LINE_RE = re.compile(r"\b([0-9]{1,2}(?:\.[05])?)\b")


def http_json(url: str, timeout: int = 25, retries: int = 2):
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": UA,
                    "Accept": "application/json, text/plain, */*",
                    "Accept-Language": "en-US,en;q=0.9",
                    "Referer": "https://polymarket.com/",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code not in (403, 406, 408, 429) and exc.code < 500:
                raise
            last = exc
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(1.5 * (attempt + 1))
    raise last


def parse_iso(value):
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def event_kickoff(event):
    candidates = [event.get("gameStartTime"), event.get("startTime"), event.get("startDate")]
    for market in event.get("markets") or []:
        if isinstance(market, dict):
            candidates.extend([market.get("gameStartTime"), market.get("startDate")])
    for value in candidates:
        moment = parse_iso(value)
        if moment:
            return moment
    return None


def parse_teams(title):
    parts = TITLE_SPLIT.split(str(title or ""))
    if len(parts) != 2:
        return None
    home, away = (MARKET_SUFFIX.sub("", part).strip(" ?.()[]") for part in parts)
    if not home or not away:
        return None
    return home, away


def fetch_events(days: float = 4.0, step_hours: int = 12, max_pages: int = 6, limit: int = 25):
    now = datetime.now(timezone.utc)
    end = now + timedelta(days=days)
    events, seen = [], set()
    start = now
    while start < end:
        stop = min(start + timedelta(hours=step_hours), end)
        offset = 0
        for _ in range(max_pages):
            query = urllib.parse.urlencode(
                {
                    "tag_slug": "soccer",
                    "closed": "false",
                    "active": "true",
                    "limit": limit,
                    "offset": offset,
                    "end_date_min": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "end_date_max": stop.strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
            )
            try:
                page = http_json(f"{config.GAMMA}/events?{query}")
            except Exception as exc:  # noqa: BLE001
                print(f"[warn] events {start.isoformat()} offset {offset}: {exc}", file=sys.stderr)
                break
            if not isinstance(page, list) or not page:
                break
            for event in page:
                if isinstance(event, dict) and event.get("id") not in seen:
                    seen.add(event.get("id"))
                    events.append(event)
            if len(page) < limit:
                break
            offset += limit
        start = stop
    return events


def _json_list(value):
    if isinstance(value, list):
        return value
    try:
        parsed = json.loads(value or "[]")
        return parsed if isinstance(parsed, list) else []
    except (TypeError, ValueError):
        return []


def goals_markets(event):
    """挑出 event 里 total goals 的 Over token（2.5/3.5 线）。"""
    found = {}
    for market in event.get("markets") or []:
        if not isinstance(market, dict) or market.get("closed"):
            continue
        text = " ".join(str(market.get(k) or "") for k in ("question", "groupItemTitle", "groupSlug", "slug"))
        if not TOTAL_RE.search(text):
            continue
        outcomes = _json_list(market.get("outcomes"))
        token_ids = _json_list(market.get("clobTokenIds"))
        line = None
        for candidate in [text, *[str(o) for o in outcomes]]:
            match = re.search(r"\b([0-9]{1,2}\.[05])\b", candidate)
            if match:
                line = match.group(1)
                break
        if not line:
            continue
        over_idx = next(
            (i for i, o in enumerate(outcomes) if str(o).strip().lower().startswith(("over", "yes"))),
            None,
        )
        if over_idx is None or over_idx >= len(token_ids):
            continue
        found[line] = {
            "line": line,
            "market_id": market.get("id"),
            "question": market.get("question"),
            "token_id": token_ids[over_idx],
            "outcome": outcomes[over_idx],
        }
    return found


def over_price(token_id: str):
    """返回 (best_ask, 欧赔, 卖一档最大可成交金额)。"""
    price = None
    try:
        payload = http_json(
            f"{config.CLOB}/price?{urllib.parse.urlencode({'token_id': token_id, 'side': 'buy'})}",
            retries=1,
        )
        price = float(payload.get("price"))
    except Exception:  # noqa: BLE001
        return None, None, None
    if not price or price <= 0:
        return None, None, None
    depth = None
    try:
        book = http_json(f"{config.CLOB}/book?{urllib.parse.urlencode({'token_id': token_id})}", retries=1)
        asks = sorted(
            ((float(a["price"]), float(a["size"])) for a in book.get("asks") or []),
            key=lambda item: item[0],
        )
        if asks:
            depth = round(sum(size for p, size in asks if p <= price + 1e-9) * price, 2)
    except Exception:  # noqa: BLE001
        pass
    return round(price, 4), round(1.0 / price, 3), depth
