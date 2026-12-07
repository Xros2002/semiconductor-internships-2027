import json

import requests

H = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
for tenant, dc, site in [("globalhr", "wd5", "REC_RTX_Ext_Gateway"), ("rtx", "wd5", "REC_RTX_Ext_Gateway"), ("globalhr", "wd5", "REC_RTX_Ext")]:
    url = f"https://{dc}.myworkdaysite.com/wday/cxs/{tenant}/{site}/jobs"
    try:
        r = requests.post(url, json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "intern"}, headers=H, timeout=20)
        ok = "json" in r.headers.get("content-type", "")
        print(f"PROBE {tenant}/{site}: {r.status_code} json={ok}")
        if ok:
            d = r.json()
            print("PROBE   total", d.get("total"))
            for f in d.get("facets") or []:
                vals = f.get("values") or []
                print("PROBE   facet", f.get("facetParameter"), [(v.get("descriptor"), v.get("count")) for v in vals[:12]])
            for j in d.get("jobPostings", [])[:8]:
                print("PROBE   job", j.get("title"), "|", j.get("locationsText"), "|", j.get("postedOn"), "|", j.get("externalPath"))
            break
    except Exception as e:
        print("PROBE ERR", tenant, site, e)
