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
FULL_MATCH_TOTAL = re.compile(r":\s*O/U\s*([0-9]{1,2}\.[05])\s*$", re.I)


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


def fetch_page(start, stop, offset=0, limit=25):
    query = urllib.parse.urlencode(
        {
            "tag_slug": "soccer",
            "closed": "false",
            "active": "true",
            "limit": limit,
            "offset": offset,
            "end_date_min": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end_date_max": stop.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    )
    return http_json(f"{config.GAMMA}/events?{query}", timeout=20, retries=0)


def fetch_events(windows=None, days: float = 4.0, step_hours: int = 6, max_pages: int = 2, limit: int = 25):
    """拉 soccer 事件。windows 为 [(start, stop)]，给了就只扫这些开球窗口，否则按天分桶。"""
    now = datetime.now(timezone.utc)
    if windows:
        spans = sorted((max(start, now), stop) for start, stop in windows if stop > now)
        merged = []
        for start, stop in spans:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(stop, merged[-1][1]))
            else:
                merged.append((start, stop))
        spans = merged
    else:
        end = now + timedelta(days=days)
        spans, start = [], now
        while start < end:
            stop = min(start + timedelta(hours=step_hours), end)
            spans.append((start, stop))
            start = stop
    events, seen = [], set()
    for start, stop in spans:
        offset = 0
        for _ in range(max_pages):
            try:
                page = fetch_page(start, stop, offset, limit)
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
    """挑出全场 total goals 的 Over token（O/U 2.5/3.5 等，排除半场/单队/角球）。"""
    found = {}
    for market in event.get("markets") or []:
        if not isinstance(market, dict) or market.get("closed"):
            continue
        match = FULL_MATCH_TOTAL.search(str(market.get("question") or ""))
        if not match:
            continue
        outcomes = _json_list(market.get("outcomes"))
        token_ids = _json_list(market.get("clobTokenIds"))
        line = match.group(1)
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
    """返回 (最优卖一价, 欧赔, 该价可成交金额)。价格与深度取自同一份 order book。"""
    asks = None
    try:
        book = http_json(f"{config.CLOB}/book?{urllib.parse.urlencode({'token_id': token_id})}", timeout=15, retries=1)
        asks = sorted(
            ((float(a["price"]), float(a["size"])) for a in book.get("asks") or [] if float(a.get("size") or 0) > 0),
            key=lambda item: item[0],
        )
    except Exception:  # noqa: BLE001
        asks = None
    if asks:
        price = asks[0][0]
        if price <= 0:
            return None, None, None
        depth = round(sum(size for p, size in asks if p <= price + 1e-9) * price, 2)
        return round(price, 4), round(1.0 / price, 3), depth
    try:
        payload = http_json(
            f"{config.CLOB}/price?{urllib.parse.urlencode({'token_id': token_id, 'side': 'buy'})}",
            timeout=15,
            retries=1,
        )
        price = float(payload.get("price"))
    except Exception:  # noqa: BLE001
        return None, None, None
    if not price or price <= 0:
        return None, None, None
    return round(price, 4), round(1.0 / price, 3), None
