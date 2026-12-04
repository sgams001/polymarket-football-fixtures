#!/usr/bin/env python3
"""Fetch football fixtures from the official Polymarket Gamma API.

Collects league, teams and kickoff time, translates names to Chinese with a
committed dictionary cache, and writes data/matches.json for the static page.
"""
import argparse
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DICT_PATH = DATA_DIR / "zh-dict.json"
OUT_PATH = DATA_DIR / "matches.json"

GAMMA = "https://gamma-api.polymarket.com"
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# tag / series label (normalized) -> canonical English league name
LEAGUE_ALIASES = {
    "epl": "Premier League",
    "premier league": "Premier League",
    "english premier league": "Premier League",
    "la liga": "La Liga",
    "laliga": "La Liga",
    "spanish la liga": "La Liga",
    "serie a": "Serie A",
    "italian serie a": "Serie A",
    "sea": "Serie A",
    "bundesliga": "Bundesliga",
    "german bundesliga": "Bundesliga",
    "ligue 1": "Ligue 1",
    "french ligue 1": "Ligue 1",
    "champions league": "UEFA Champions League",
    "uefa champions league": "UEFA Champions League",
    "ucl": "UEFA Champions League",
    "europa league": "UEFA Europa League",
    "uefa europa league": "UEFA Europa League",
    "uel": "UEFA Europa League",
    "conference league": "UEFA Conference League",
    "uefa conference league": "UEFA Conference League",
    "efl championship": "EFL Championship",
    "championship": "EFL Championship",
    "scottish premiership": "Scottish Premiership",
    "eredivisie": "Eredivisie",
    "primeira liga": "Primeira Liga",
    "liga portugal": "Primeira Liga",
    "super lig": "Super Lig",
    "mls": "MLS",
    "major league soccer": "MLS",
    "liga mx": "Liga MX",
    "brasileirao": "Brasileirao",
    "libertadores": "Copa Libertadores",
    "argentine primera division": "Argentine Primera Division",
    "j1 league": "J1 League",
    "k league 1": "K League 1",
    "chinese super league": "Chinese Super League",
    "csl": "Chinese Super League",
    "saudi pro league": "Saudi Pro League",
    "belgian pro league": "Belgian Pro League",
    "swiss super league": "Swiss Super League",
    "austrian bundesliga": "Austrian Bundesliga",
    "danish superliga": "Danish Superliga",
    "eliteserien": "Eliteserien",
    "allsvenskan": "Allsvenskan",
    "ekstraklasa": "Ekstraklasa",
}

SKIP_TAGS = {"sports", "football", "soccer", "games", "sports games", "international"}

EXONYMS = {
    "munchen": "munich",
    "koln": "cologne",
    "nurnberg": "nuremberg",
}

TITLE_SPLIT = re.compile(r"\s+(?:vs\.?|v\.?|versus)\s+", re.I)
MAX_LOOKBACK = timedelta(hours=2)
MAX_LOOKAHEAD = timedelta(days=3)
MAX_MATCHES = 400
MAX_TRANSLATIONS = 300


def http_json(url, timeout=25, retries=2):
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": BROWSER_UA,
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
        except Exception as exc:  # noqa: BLE001 - network errors vary by platform
            last = exc
        time.sleep(1.5 * (attempt + 1))
    raise last


def norm(text):
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def has_cjk(text):
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def parse_iso(value):
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def fetch_window_events(limit=25, step_hours=6, max_pages=16):
    now = datetime.now(timezone.utc)
    end = now + MAX_LOOKAHEAD + timedelta(hours=6)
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
                page = http_json(f"{GAMMA}/events?{query}")
            except Exception as exc:  # noqa: BLE001
                print(f"[warn] fetch {start.isoformat()} offset {offset}: {exc}", file=sys.stderr)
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


MARKET_SUFFIX = re.compile(r"\s+[-–]\s+[^-–]+$")


def parse_teams(title):
    parts = TITLE_SPLIT.split(str(title or ""))
    if len(parts) != 2:
        return None
    home, away = (MARKET_SUFFIX.sub("", part).strip(" ?.()[]") for part in parts)
    if not home or not away:
        return None
    return home, away


def resolve_league(event):
    labels = []
    for tag in event.get("tags") or []:
        if isinstance(tag, dict):
            labels.append(str(tag.get("label") or tag.get("slug") or ""))
    for series in event.get("series") or []:
        if isinstance(series, dict):
            labels.append(str(series.get("title") or ""))
    for label in labels:
        canonical = LEAGUE_ALIASES.get(norm(label))
        if canonical:
            return canonical
    for label in labels:
        key = norm(label)
        if key and key not in SKIP_TAGS and not has_cjk(label):
            return label
    return "Football"


class ZhDict:
    def __init__(self, path):
        self.path = path
        raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.leagues = dict(raw.get("leagues") or {})
        self.teams = dict(raw.get("teams") or {})
        self.dirty = False

    def lookup(self, table, name):
        key = " ".join(EXONYMS.get(tok, tok) for tok in norm(name).split())
        target = self.leagues if table == "leagues" else self.teams
        trimmed = re.sub(r" (f c|fc|afc|cf|sc|ac|club|football club)$", "", key)
        bare = re.sub(r"^(fc|afc|cf|sc|ac|as|ss|ssc|rc|cd|ca|club|sl|sk|sv|vfl|vfb|tsg|fs|us|ud|cs|fk|if) ", "", trimmed)
        index = {}
        for known, zh in target.items():
            known_key = " ".join(EXONYMS.get(tok, tok) for tok in norm(known).split())
            index.setdefault(known_key, zh)
        for candidate in (key, trimmed, bare):
            if candidate in index:
                return index[candidate]
        return None

    def add(self, table, name, zh):
        target = self.leagues if table == "leagues" else self.teams
        target[name] = zh
        self.dirty = True

    def save(self):
        if not self.dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps({"leagues": self.leagues, "teams": self.teams}, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )


def gemini_translate(text):
    if not GEMINI_KEY:
        return None
    body = {
        "contents": [{"parts": [{"text": f"Translate this football name to Simplified Chinese. Reply with the translation only:\n{text}"}]}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 40},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            payload = json.load(resp)
        out = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
        return out if has_cjk(out) else None
    except Exception:  # noqa: BLE001
        return None


WIKI_UA = "polymarket-football-fixtures/1.0 (https://github.com/sgams001/polymarket-football-fixtures)"


def wiki_json(params):
    params = {**params, "format": "json", "formatversion": "2"}
    url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": WIKI_UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def wiki_langlink(title):
    data = wiki_json({"action": "query", "titles": title, "redirects": "1", "prop": "langlinks", "lllang": "zh", "lllimit": "1"})
    pages = (data.get("query") or {}).get("pages") or []
    if not pages or pages[0].get("missing"):
        return None
    links = pages[0].get("langlinks") or []
    if not links:
        return None
    link = links[0]
    return link.get("title") if isinstance(link, dict) else str(link)


def zh_simplify(title):
    try:
        url = "https://zh.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {
                "action": "parse",
                "page": title,
                "prop": "displaytitle",
                "variant": "zh-cn",
                "redirects": "1",
                "format": "json",
                "formatversion": "2",
            }
        )
        req = urllib.request.Request(url, headers={"User-Agent": WIKI_UA})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.load(resp)
        text = (data.get("parse") or {}).get("displaytitle") or ""
        text = html.unescape(re.sub(r"<[^>]+>", "", text)).strip()
        return text if text and has_cjk(text) else None
    except Exception:  # noqa: BLE001
        return None


def wikipedia_translate(text):
    try:
        zh = wiki_langlink(text)
        if not zh:
            hits = wiki_json({"action": "query", "list": "search", "srsearch": f"{text} football club", "srlimit": "1"})
            results = (hits.get("query") or {}).get("search") or []
            if not results:
                return None
            zh = wiki_langlink(results[0]["title"])
    except Exception:  # noqa: BLE001
        return None
    if not zh or not has_cjk(zh):
        return None
    return zh_simplify(zh) or zh


def mymemory_translate(text):
    query = urllib.parse.urlencode({"q": text, "langpair": "en|zh-CN"})
    try:
        payload = http_json(f"https://api.mymemory.translated.net/get?{query}", timeout=15, retries=1)
        out = str((payload.get("responseData") or {}).get("translatedText") or "").strip()
    except Exception:  # noqa: BLE001
        return None
    if not out or "MYMEMORY WARNING" in out.upper() or norm(out) == norm(text):
        return None
    return out


class Translator:
    def __init__(self, table, dictionary, online=True):
        self.table = table
        self.dictionary = dictionary
        self.online = online
        self.budget = MAX_TRANSLATIONS
        self.failed = set()

    def zh(self, name):
        hit = self.dictionary.lookup(self.table, name)
        if hit:
            return hit
        if has_cjk(name) or not self.online or self.budget <= 0 or norm(name) in self.failed:
            return name
        zh = gemini_translate(name) or wikipedia_translate(name) or mymemory_translate(name)
        self.budget -= 1
        time.sleep(0.2)
        if not zh:
            self.failed.add(norm(name))
            print(f"[warn] translate failed ({self.table}): {name}", file=sys.stderr)
            return name
        zh = re.sub(r"(足球俱乐部|足球会|足球隊)$", "", zh).strip()
        self.dictionary.add(self.table, name, zh)
        return zh


def build_matches(events, online=True):
    dictionary = ZhDict(DICT_PATH)
    league_zh = Translator("leagues", dictionary, online)
    team_zh = Translator("teams", dictionary, online)

    now = datetime.now(timezone.utc)
    seen, matches = set(), []
    for event in events:
        if not isinstance(event, dict) or event.get("closed"):
            continue
        teams = parse_teams(event.get("title"))
        kickoff = event_kickoff(event)
        if not teams or not kickoff:
            continue
        if not (now - MAX_LOOKBACK <= kickoff <= now + MAX_LOOKAHEAD):
            continue
        home, away = teams
        dedupe = (norm(home), norm(away), kickoff.strftime("%Y%m%d%H"))
        if dedupe in seen:
            continue
        seen.add(dedupe)
        league_en = resolve_league(event)
        matches.append(
            {
                "id": str(event.get("id") or event.get("slug") or dedupe),
                "slug": event.get("slug"),
                "league": {"en": league_en, "zh": league_zh.zh(league_en)},
                "home": {"en": home, "zh": team_zh.zh(home)},
                "away": {"en": away, "zh": team_zh.zh(away)},
                "kickoff": kickoff.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            }
        )

    matches.sort(key=lambda item: item["kickoff"])
    dictionary.save()
    return matches[:MAX_MATCHES]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", help="read events from a local JSON file instead of the API")
    parser.add_argument("--no-net", action="store_true", help="do not call translation services")
    args = parser.parse_args()

    if args.fixture:
        events = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
        if isinstance(events, dict):
            events = events.get("events") or []
    else:
        events = fetch_window_events()
        print(f"[info] fetched {len(events)} soccer events in window", file=sys.stderr)

    matches = build_matches(events, online=not args.no_net)
    if not matches:
        previous = []
        if OUT_PATH.exists():
            try:
                previous = json.loads(OUT_PATH.read_text(encoding="utf-8")).get("matches") or []
            except (ValueError, OSError):
                previous = []
        if previous:
            print("[warn] fetched 0 matches; keeping previous data", file=sys.stderr)
            return
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(
            {"updatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"), "count": len(matches), "matches": matches},
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"[info] wrote {len(matches)} matches to {OUT_PATH}", file=sys.stderr)


if __name__ == "__main__":
    main()
