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
    saved = {}
    for tag in sorted(candidates):
        events = pages(tag)
        tag_counts[tag] = len(events)
        if tag in ("serie-a", "la-liga", "bundesliga", "epl", "italian-serie-a"):
            saved[tag] = [e.get("title") for e in events[:15]]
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
    print("all candidate tags:", sorted(candidates))
    for tag, titles in saved.items():
        print(f"TITLES {tag}:")
        for t in titles:
            print("   ", t)

    for tag in ("football", "soccer"):
        deep = pages(tag, limit=25, max_pages=40)
        kicks = [u.event_kickoff(e) for e in deep if isinstance(e, dict)]
        kicks = [k for k in kicks if k]
        deep_matches = set()
        for event in deep:
            teams = u.parse_teams(event.get("title"))
            kickoff = u.event_kickoff(event)
            if teams and kickoff and lo <= kickoff <= hi:
                deep_matches.add((u.norm(teams[0]), u.norm(teams[1]), kickoff.strftime("%Y%m%d%H")))
        beyond = sum(1 for k in kicks if k > hi)
        no_teams = sum(1 for e in deep if not u.parse_teams(e.get("title")))
        print(
            f"DEEP {tag}: events={len(deep)} with_kickoff={len(kicks)} beyond_+12d={beyond} "
            f"non_fixture_titles={no_teams} window_matches={len(deep_matches)} "
            f"kickoff_min={min(kicks).isoformat() if kicks else '-'} kickoff_max={max(kicks).isoformat() if kicks else '-'}"
        )
        matches |= deep_matches
    print("unique matches incl. deep scans:", len(matches))


if __name__ == "__main__":
    main()
