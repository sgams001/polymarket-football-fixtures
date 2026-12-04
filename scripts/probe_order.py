import sys
import urllib.parse
import urllib.request
import json
from datetime import datetime, timezone, timedelta

sys.path.insert(0, "scripts")
import update as u


def get(params):
    url = u.GAMMA + "/events?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": u.BROWSER_UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def show(label, params, n=6):
    try:
        page = get(params)
    except Exception as exc:
        print(label, "ERR", exc)
        return
    print(label, "n=", len(page))
    for e in page[:n]:
        print("   ", u.event_kickoff(e), "|", (e.get("title") or "")[:70])


now = datetime.now(timezone.utc)
lo = (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
hi = (now + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
print("window", lo, hi)

base = {"tag_slug": "soccer", "closed": "false", "active": "true", "limit": 25}
show("soccer start_date_min/max", {**base, "start_date_min": lo, "start_date_max": hi})
show("soccer end_date_min/max", {**base, "end_date_min": lo, "end_date_max": hi})

for off in (0, 200, 400, 600, 1000, 2000):
    show(f"soccer offset={off}", {**base, "offset": off}, n=3)

show("football start_date_min/max", {"tag_slug": "football", "closed": "false", "active": "true", "limit": 25, "start_date_min": lo, "start_date_max": hi})
show("no-tag start_date_min/max", {"closed": "false", "active": "true", "limit": 25, "start_date_min": lo, "start_date_max": hi})
