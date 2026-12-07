import re
import time
import tomllib

import requests

H = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
srcs = [s for s in tomllib.load(open("config/sources.toml", "rb"))["source"] if s["type"] == "workday"]
body = {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "intern"}
print("PROBE ip", requests.get("https://api.ipify.org", timeout=10).text)


def code(r):
    return r.status_code if "json" in r.headers.get("content-type", "") or r.status_code != 200 else "200-html"


res = {"jobs": [], "site": []}
for src in srcs:
    dc = re.search(r"\.(wd\d+)\.", src["host"]).group(1)
    a = f"https://{src['host']}/wday/cxs/{src['tenant']}/{src['site']}/jobs"
    b = f"https://{dc}.myworkdaysite.com/wday/cxs/{src['tenant']}/{src['site']}/jobs"
    out = []
    for kind, url in (("jobs", a), ("site", b)):
        try:
            r = requests.post(url, json=body, headers=H, timeout=15)
            c = code(r)
            tot = r.json().get("total") if c == 200 else None
        except Exception as e:
            c, tot = type(e).__name__, None
        res[kind].append(c)
        out.append(f"{kind}={c}/{tot}")
        time.sleep(0.3)
    print(f"PROBE {src['id']:15} {' '.join(out)}")
for k, v in res.items():
    print("PROBE summary", k, {str(c): v.count(c) for c in set(v)})
