import json
import re

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def get(url, **kw):
    return requests.get(url, headers={"User-Agent": UA, "Accept": "text/html"}, timeout=(6, 20), allow_redirects=True, **kw)


g = get("https://www.garmin.com/en-US/careers/job-listings/").text
for pat in ["icims", "workday", "eightfold", "phenom", "successfactors", "smartrecruiters", "taleo", "oraclecloud", "greenhouse", "jobvite", "jibe", "apply"]:
    hits = sorted(set(re.findall(r"[\"']([^\"']*" + pat + r"[^\"']*)[\"']", g, re.I)))[:4]
    if hits:
        print("PROBE garmin", pat, [h[:140] for h in hits])
for m in re.finditer(r"(https?:)?//[a-z0-9.-]+/[^\"' ]*(job|career)[^\"' ]*api[^\"' ]*|/api/[^\"' ]+", g, re.I):
    print("PROBE garmin api-ish:", m.group(0)[:160])
p = get("https://careers.na.panasonic.com/").text
links = sorted(set(re.findall(r'href="([^"]+)"[^>]*>([^<]{0,60})<', p)))
for h, txt in links:
    if re.search(r"job|search|apply|career|opening|position|intern", h + txt, re.I) and "hubfs" not in h:
        print("PROBE panasonic link:", h[:140], "|", txt.strip()[:50])
