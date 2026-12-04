import sys
import urllib.parse
import urllib.request
import json
from datetime import datetime, timezone, timedelta

sys.path.insert(0, "scripts")
import update as u

WIKI_UA = "polymarket-football-fixtures/1.0 (https://github.com/sgams001/polymarket-football-fixtures)"


def gamma(params):
    url = u.GAMMA + "/events?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": u.BROWSER_UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def wiki(params):
    params = {**params, "format": "json", "formatversion": "2"}
    url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": WIKI_UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def wiki_zh(name):
    try:
        data = wiki({"action": "query", "titles": name, "redirects": "1", "prop": "langlinks", "lllang": "zh", "lllimit": "1"})
        pages = (data.get("query") or {}).get("pages") or []
        if pages and not pages[0].get("missing"):
            links = pages[0].get("langlinks") or []
            if links:
                return links[0].get("title")
        hit = wiki({"action": "query", "list": "search", "srsearch": f"{name} football club", "srlimit": "1"})
        hits = (hit.get("query") or {}).get("search") or []
        if not hits:
            return None
        data = wiki({"action": "query", "titles": hits[0]["title"], "redirects": "1", "prop": "langlinks", "lllang": "zh", "lllimit": "1"})
        pages = (data.get("query") or {}).get("pages") or []
        links = pages[0].get("langlinks") or [] if pages else []
        return links[0].get("title") if links else None
    except Exception as exc:
        return f"ERR {exc}"


now = datetime.now(timezone.utc)
params = {
    "tag_slug": "soccer",
    "closed": "false",
    "active": "true",
    "limit": 25,
    "end_date_min": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    "end_date_max": (now + timedelta(days=3, hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ"),
}
for off in (0, 600, 1195, 1200, 1500, 2400, 3000):
    try:
        page = gamma({**params, "offset": off})
        kicks = [u.event_kickoff(e) for e in page]
        kicks = [k for k in kicks if k]
        print(f"offset={off} n={len(page)} first={kicks[0] if kicks else '-'} last={kicks[-1] if kicks else '-'}")
    except Exception as exc:
        print(f"offset={off} ERR {exc}")

for name in ("Persik Kediri", "Bhayangkara Presisi Lampung FC", "Al Khaleej Saudi Club", "PFC Slavia Sofia", "Walsall FC", "Serie C", "Bologna FC 1909"):
    print("WIKI", name, "->", wiki_zh(name))
