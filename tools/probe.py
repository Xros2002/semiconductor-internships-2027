"""One-off helper: print what a few career-site endpoints actually return."""
import json, re, sys
import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")


def show(label, method, url, body=None, headers=None, n=1800, keys=False, grep=None, s=None):
    s = s or requests.Session()
    h = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
    h.update(headers or {})
    try:
        r = s.request(method, url, json=body, headers=h, timeout=25)
    except Exception as e:  # noqa: BLE001
        print(f"PROBE {label}: ERR {e}")
        return None
    print(f"PROBE {label}: {r.status_code} {r.url[:150]} ct={r.headers.get('content-type','')[:40]} len={len(r.text)}")
    t = r.text
    if keys:
        try:
            j = r.json()
            def walk(o, p="", d=0):
                if d > 3: return
                if isinstance(o, dict):
                    for k, v in list(o.items())[:25]:
                        tv = type(v).__name__
                        extra = f"={str(v)[:60]!r}" if not isinstance(v, (dict, list)) else (f"[{len(v)}]" if isinstance(v, list) else "")
                        print(f"   {p}.{k}: {tv}{extra}")
                        if isinstance(v, dict): walk(v, p + "." + k, d + 1)
                        if isinstance(v, list) and v and isinstance(v[0], dict): walk(v[0], p + "." + k + "[0]", d + 1)
            walk(j)
        except Exception as e:  # noqa: BLE001
            print("   not json:", t[:300].replace("\n", " "))
    if grep:
        for m in re.finditer(grep, t):
            print("   GREP", t[max(0, m.start() - 150): m.end() + 250].replace("\n", " ")[:420])
            break
    if n:
        print("   " + re.sub(r"\s+", " ", t[:n]))
    return r


def main():
    s = requests.Session()
    show("lam-pcsx", "GET", "https://lamresearch.eightfold.ai/api/pcsx/search?domain=lamresearch.com&query=intern&location=United%20States&start=0&sort_by=timestamp", keys=True, n=0)
    show("lam-pcsx-10", "GET", "https://lamresearch.eightfold.ai/api/pcsx/search?domain=lamresearch.com&query=intern&location=United%20States&start=10&sort_by=timestamp", keys=False, n=400)
    show("amd-jibe", "GET", "https://careers.amd.com/api/jobs?keywords=intern&page=1&limit=100&sortBy=posted_date&descending=true&internal=false", keys=True, n=0)
    show("amd-jibe-p2", "GET", "https://careers.amd.com/api/jobs?keywords=intern&page=2&limit=100&sortBy=posted_date&descending=true&internal=false", n=300)
    show("icims-plain", "GET", "https://external-canoncareers.icims.com/jobs/search?ss=1&searchKeyword=intern", n=600)
    show("icims-iframe-hdr", "GET", "https://external-canoncareers.icims.com/jobs/search?ss=1&searchKeyword=intern&in_iframe=1", headers={"Accept": "text/html,application/xhtml+xml", "Referer": "https://external-canoncareers.icims.com/jobs/intro"}, n=600)
    show("icims-intro", "GET", "https://external-canoncareers.icims.com/jobs/intro?hashed=0", n=600)
    for host in ["seagatecareers.com", "careers.te.com", "jobs.murata.com", "careers.skyworksinc.com", "jobs.wacker.com"]:
        show("rmk-" + host, "GET", f"https://{host}/search/?q=intern&sortColumn=referencedate&sortDirection=desc&startrow=0", headers={"Accept": "text/html"}, n=0, grep=r"jobTitle|data-row|searchResults|job-tile|/job/")
    show("tsmc-ro-home", "GET", "https://ro.careers.tsmc.com/", n=0, grep=r"search|/go/")
    show("tsmc-avature", "GET", "https://careers.tsmc.com/en_US/careers/SearchJobs/?search=intern&jobRecordsPerPage=50", n=400)
    show("ibm-avature", "GET", "https://ibmglobal.avature.net/en_US/careers/SearchJobs/?search=intern&jobRecordsPerPage=50&jobOffset=0", n=0, grep=r"JobDetail")
    s2 = requests.Session()
    show("nxp-page", "GET", "https://nxp.wd3.myworkdayjobs.com/en-US/careers", n=300, s=s2)
    for site in ["careers", "Careers", "NXP_Careers", "external"]:
        show("nxp-" + site, "POST", f"https://nxp.wd3.myworkdayjobs.com/wday/cxs/nxp/{site}/jobs", body={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "intern"}, headers={"Content-Type": "application/json", "Accept": "application/json"}, n=300, s=s2)
    show("cirrus-eu", "GET", "https://api.eu.lever.co/v0/postings/cirrus?mode=json", n=200)


main()
