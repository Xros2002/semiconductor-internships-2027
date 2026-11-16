import json
import re

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
H = {"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json"}


def sf_api(host, want):
    body = {"locale": "en_US", "pageNumber": 0, "sortBy": "date", "keywords": want, "location": "",
            "facetFilters": {}, "brand": "", "skills": [], "categoryId": 0, "alertId": "", "rcmCandidateId": ""}
    d = requests.post(f"https://{host}/services/recruiting/v1/jobs", json=body, headers=H, timeout=25).json()
    for x in (d.get("jobSearchResult") or [])[:2]:
        r = x["response"]
        print("PROBE", host, json.dumps({k: r.get(k) for k in r if "ocation" in k or k in ("region", "unifiedStandardTitle")})[:700])


def main():
    sf_api("careers.te.com", "CO-OP/INTERN")
    sf_api("careers.skyworksinc.com", "Filter Design Engineer Co-op")
    t = requests.get("https://careers.hscpoly.com/search/?q=intern&sortColumn=referencedate&sortDirection=desc", headers={"User-Agent": UA}, timeout=25).text
    i = t.find("data-row")
    print("PROBE hemlock row", re.sub(r"\s+", " ", t[i:i + 2500])[:1500])
    for host, base in [("synopsys.avature.net", "careers"), ("jobs.lenovo.com", "en_US/careers")]:
        t = requests.get(f"https://{host}/{base}/SearchJobs/?search=intern&jobRecordsPerPage=50&jobOffset=0", headers={"User-Agent": UA}, timeout=25).text
        i = t.find("JobDetail")
        print("PROBE", host, re.sub(r"\s+", " ", t[i - 100:i + 2200])[:2000])


main()
