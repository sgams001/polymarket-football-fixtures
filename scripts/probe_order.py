import sys
import urllib.parse
import urllib.request
import json

sys.path.insert(0, "scripts")
import update as u


def get(params):
    url = u.GAMMA + "/events?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": u.BROWSER_UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def show(label, params):
    try:
        page = get(params)
    except Exception as exc:
        print(label, "ERR", exc)
        return
    print(label, "n=", len(page))
    for e in page[:5]:
        print("   ", u.event_kickoff(e), "|", e.get("title"))


for order in ("gameStartTime", "startDate", "endDate"):
    show(f"order={order} asc offset=0", {"tag_slug": "football", "closed": "false", "active": "true", "limit": 5, "order": order, "ascending": "true", "offset": 0})
    show(f"order={order} asc offset=100", {"tag_slug": "football", "closed": "false", "active": "true", "limit": 5, "order": order, "ascending": "true", "offset": 100})

show("default offset=0", {"tag_slug": "football", "closed": "false", "active": "true", "limit": 5})
show("default offset=100", {"tag_slug": "football", "closed": "false", "active": "true", "limit": 5, "offset": 100})
