import time

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
body = {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "intern"}
print("PROBE runner IP:", requests.get("https://api.ipify.org", timeout=10).text)
for t, dc, site in [("nvidia", "wd5", "NVIDIAExternalCareerSite"), ("amat", "wd1", "External"), ("micron", "wd1", "External")]:
    base = f"https://{t}.{dc}.myworkdayjobs.com"
    api = f"{base}/wday/cxs/{t}/{site}/jobs"
    r = requests.post(api, json=body, headers={"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}, timeout=20)
    print(f"PROBE {t} plain: {r.status_code} retry-after={r.headers.get('retry-after')} server={r.headers.get('server')} body={r.text[:160]!r}")
    s = requests.Session()
    g = s.get(f"{base}/en-US/{site}", headers={"User-Agent": UA, "Accept": "text/html", "Accept-Language": "en-US"}, timeout=20)
    print(f"PROBE {t} page: {g.status_code} cookies={list(s.cookies.keys())}")
    h = {"User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US",
         "Origin": base, "Referer": f"{base}/en-US/{site}"}
    tok = s.cookies.get("CALYPSO_CSRF_TOKEN")
    if tok:
        h["X-CALYPSO-CSRF-TOKEN"] = tok
    r = s.post(api, json=body, headers=h, timeout=20)
    print(f"PROBE {t} browser-like: {r.status_code} total={(r.json().get('total') if 'json' in r.headers.get('content-type','') else None)} body={r.text[:120]!r}")
    time.sleep(1)
