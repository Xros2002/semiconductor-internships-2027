import time
import tomllib

import requests

H = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
srcs = [s for s in tomllib.load(open("config/sources.toml", "rb"))["source"] if s["type"] == "workday"]
body = {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "intern"}
print("PROBE ip", requests.get("https://api.ipify.org", timeout=10).text)
t0 = time.time()
codes = []
for i in range(60):
    src = srcs[i % len(srcs)]
    try:
        r = requests.post(f"https://{src['host']}/wday/cxs/{src['tenant']}/{src['site']}/jobs", json=body, headers=H, timeout=15)
        ok = "json" in r.headers.get("content-type", "")
        code = r.status_code if ok or r.status_code != 200 else "200-html"
    except Exception as e:
        code = type(e).__name__
    codes.append(code)
    print(f"PROBE t={time.time() - t0:5.1f}s #{i:2} {src['id']:15} {code}")
    time.sleep(2.5)
print("PROBE summary", {c: codes.count(c) for c in set(map(str, codes))})
