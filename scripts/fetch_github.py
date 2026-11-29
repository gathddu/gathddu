#!/usr/bin/env python3

# writes JSON files:
  # contributions.json  [{"date": "YYYY-MM-DD", "count": int, "level": 0-4}, ...]  (last ~365 days)
  # repos.json          owned, non-fork repos sorted by pushed_at
  # events.json         recent public events (pushes, creates) — commit messages
  # profile.json        user profile

import json
import os
import re
import sys
import urllib.request

USER = sys.argv[1] if len(sys.argv) > 1 else "gathddu"
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "data")
os.makedirs(OUT, exist_ok=True)

def get(url, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"User-Agent": "readme-builder", "Accept": accept})
    tok = os.environ.get("GITHUB_TOKEN")
    if tok and "api.github.com" in url:
        req.add_header("Authorization", f"Bearer {tok}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")

def contributions():
    html = get(f"https://github.com/users/{USER}/contributions", accept="text/html")
    cells = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"\s+id="(contribution-day-component-[\d-]+)"\s+data-level="(\d)"', html)
    tips = dict(re.findall(r'for="(contribution-day-component-[\d-]+)"[^>]*>([^<]+)<', html))
    out = []
    for date, cid, level in cells:
        tip = tips.get(cid, "")
        m = re.match(r"(\d+) contribution", tip)
        count = int(m.group(1)) if m else 0
        out.append({"date": date, "count": count, "level": int(level)})
    out.sort(key=lambda d: d["date"])
    return out

def main():
    data = {}
    data["contributions"] = contributions()
    data["profile"] = json.loads(get(f"https://api.github.com/users/{USER}"))
    repos = json.loads(get(f"https://api.github.com/users/{USER}/repos?per_page=100&sort=pushed"))
    data["repos"] = [
        {k: r.get(k) for k in ("name", "description", "language", "stargazers_count", "forks_count",
                               "pushed_at", "created_at", "html_url", "topics", "size")}
        for r in repos if not r.get("fork")
    ]
    try:
        events = json.loads(get(f"https://api.github.com/users/{USER}/events/public?per_page=100"))
    except Exception:
        events = []
    slim = []
    for e in events:
        item = {"type": e["type"], "repo": e["repo"]["name"].split("/")[-1], "created_at": e["created_at"]}
        if e["type"] == "PushEvent":
            commits = e.get("payload", {}).get("commits", [])
            item["messages"] = [c.get("message", "").split("\n")[0] for c in commits][:5]
        slim.append(item)
    data["events"] = slim
    for k, v in data.items():
        with open(os.path.join(OUT, f"{k}.json"), "w") as f:
            json.dump(v, f, indent=1, ensure_ascii=False)
    total = sum(d["count"] for d in data["contributions"])
    print(f"contributions: {len(data['contributions'])} days, {total} total; repos: {len(data['repos'])}; events: {len(slim)}")

if __name__ == "__main__":
    main()