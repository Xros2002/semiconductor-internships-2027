import json
import re
import time
import tomllib

import requests

H = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
srcs = [s for s in tomllib.load(open("config/sources.toml", "rb"))["source"] if s["type"] == "workday"]
tot_before = tot_after = 0
for src in srcs:
    host = src["host"]
    api = f"https://{host}/wday/cxs/{src['tenant']}/{src['site']}/jobs"
    try:
        r = requests.post(api, json={"appliedFacets": src.get("facets", {}), "limit": 20, "offset": 0, "searchText": "intern"}, headers=H, timeout=20)
        d = r.json()
    except Exception as e:
        print(f"PROBE {src['id']}: ERR {e}"[:150]); continue
    total = d.get("total", 0)
    found = None
    def walk(facets, path=""):
        global found
        for f in facets or []:
            for v in f.get("values") or []:
                if re.fullmatch(r"(United States( of America)?|USA|US)", (v.get("descriptor") or "").strip(), re.I):
                    found = found or (f.get("facetParameter"), v.get("id"), v.get("count"))
                if v.get("values"):
                    walk([{"facetParameter": v.get("facetParameter") or f.get("facetParameter"), "values": v["values"]}])
    walk(d.get("facets"))
    params = [f.get("facetParameter") for f in d.get("facets") or []]
    print(f"PROBE {src['id']:16} total={total:5} US facet={found} params={params[:6]}")
    tot_before += total
    if found:
        tot_after += found[2] or 0
    else:
        tot_after += total
    time.sleep(0.3)
print("PROBE pages before:", tot_before // 20, "after:", tot_after // 20)
