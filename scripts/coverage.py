import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime

sys.path.insert(0, "scripts")
import update as u


def get(path, params=None):
    url = u.GAMMA + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"User-Agent": u.BROWSER_UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def pages(tag, limit=25, max_pages=8):
    events, offset = [], 0
    for _ in range(max_pages):
        try:
            page = get("/events", {"tag_slug": tag, "closed": "false", "active": "true", "limit": limit, "offset": offset})
        except Exception as exc:
            print(f"  ERR {tag}: {exc}")
            break
        if not isinstance(page, list) or not page:
            break
        events += page
        if len(page) < limit:
            break
        offset += limit
    return events


def main():
    sports = get("/sports")
    print("SPORTS type", type(sports).__name__, "len", len(sports) if hasattr(sports, "__len__") else "?")
    foot = []
    if isinstance(sports, list):
        foot = [s for s in sports if isinstance(s, dict) and ("football" in str(s).lower() or "soccer" in str(s).lower())]
    print("football sport entries:", len(foot))
    for s in foot[:5]:
        print("  sport keys:", sorted(s.keys())[:12])

    now = datetime.now(u.timezone.utc)
    lo, hi = now - u.MAX_LOOKBACK, now + u.MAX_LOOKAHEAD

    candidates = set(u.FOOTBALL_TAGS)
    for s in foot:
        for t in (s.get("tags") or []):
            if isinstance(t, dict) and t.get("slug"):
                candidates.add(t["slug"])
            elif isinstance(t, str):
                candidates.add(t)
    print("candidate tags:", len(candidates))

    matches, saturated, tag_counts = set(), [], {}
    for tag in sorted(candidates):
        events = pages(tag)
        tag_counts[tag] = len(events)
        if len(events) >= 200:
            saturated.append(tag)
        for event in events:
            if not isinstance(event, dict) or event.get("closed"):
                continue
            teams = u.parse_teams(event.get("title"))
            kickoff = u.event_kickoff(event)
            if teams and kickoff and lo <= kickoff <= hi:
                matches.add((u.norm(teams[0]), u.norm(teams[1]), kickoff.strftime("%Y%m%d%H")))

    for tag in sorted(tag_counts, key=lambda k: -tag_counts[k]):
        if tag_counts[tag]:
            print(f"  {tag:34s} {tag_counts[tag]}")
    print("unique matches in window (all tags):", len(matches))
    print("saturated tags:", saturated or "none")

    deep = pages("football", limit=25, max_pages=20)
    print("football tag deep events:", len(deep))
    for event in deep:
        teams = u.parse_teams(event.get("title"))
        kickoff = u.event_kickoff(event)
        if teams and kickoff and lo <= kickoff <= hi:
            matches.add((u.norm(teams[0]), u.norm(teams[1]), kickoff.strftime("%Y%m%d%H")))
    print("unique matches incl. deep football:", len(matches))


if __name__ == "__main__":
    main()
