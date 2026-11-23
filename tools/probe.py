import json
from datetime import datetime, timezone

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
for host in ["micron.eightfold.ai", "careers.micron.com", "jobs.micron.com"]:
    for path in ["/api/pcsx/search?domain=micron.com&query=AMAIS&location=&start=0&sort_by=timestamp",
                 "/api/apply/v2/jobs?domain=micron.com&query=AMAIS&start=0&num=10&sort_by=relevance"]:
        try:
            r = requests.get(f"https://{host}{path}", headers={"User-Agent": UA, "Accept": "application/json"}, timeout=20)
            ct = r.headers.get("content-type", "")
            print(f"PROBE {host}{path[:20]}: {r.status_code} {ct[:30]} final={r.url[:80]}")
            if "json" in ct:
                d = r.json()
                pos = (d.get("data") or {}).get("positions") or d.get("positions") or []
                for p in pos[:6]:
                    ts = p.get("postedTs") or p.get("t_create") or p.get("t_update")
                    when = datetime.fromtimestamp(ts, timezone.utc).isoformat() if isinstance(ts, (int, float)) else ts
                    print("PROBE    ", p.get("name"), "|", p.get("locations") or p.get("location"), "| ts:", when, "| keys:", sorted(k for k in p if "t" in k.lower() and ("time" in k.lower() or k.startswith("t_") or "Ts" in k))[:8])
        except Exception as e:
            print(f"PROBE {host}: ERR {type(e).__name__} {e}"[:200])
H = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
base = "https://micron.wd1.myworkdayjobs.com/wday/cxs/micron/External"
r = requests.post(f"{base}/jobs", json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "AMAIS"}, headers=H, timeout=25).json()
print("PROBE workday AMAIS:", r.get("total"), [(j["title"], j.get("postedOn"), j["externalPath"][-12:]) for j in r.get("jobPostings", [])])
s = requests.Session()
s.get("https://micron.wd1.myworkdayjobs.com/en-US/External", headers={"User-Agent": UA}, timeout=25)
for j in r.get("jobPostings", [])[:3]:
    d = s.get(base + j["externalPath"], headers=dict(H, **{"User-Agent": UA}), timeout=25)
    info = d.json().get("jobPostingInfo", {}) if "json" in d.headers.get("content-type", "") else {}
    print("PROBE workday detail", j["externalPath"][-12:], d.status_code, "startDate:", info.get("startDate"), "postedOn:", info.get("postedOn"))
# where does the tracker's 'intern' search put this job?
seen_at = None
for off in range(0, 2000, 20):
    rr = requests.post(f"{base}/jobs", json={"appliedFacets": {}, "limit": 20, "offset": off, "searchText": "intern"}, headers=H, timeout=25).json()
    posts = rr.get("jobPostings", [])
    for i, j in enumerate(posts):
        if "AMAIS" in j["title"]:
            seen_at = off + i
            break
    if seen_at is not None or not posts:
        print("PROBE 'intern' search total", rr.get("total"), "AMAIS at position", seen_at)
        break
