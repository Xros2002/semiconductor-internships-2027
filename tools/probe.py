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
    for host in ["careers.amkor.com", "jobs.amkor.com", "ro.careers.tsmc.com", "careers.te.com", "careers.skyworksinc.com"]:
        show("rss-" + host, "GET", f"https://{host}/services/rss/job/?locale=en_US&keywords=(intern)", n=700)
    show("amkor-sf", "GET", "https://career4.successfactors.com/career?company=amkortechn&career_ns=job_listing_summary", n=300)
    for site in ["careers"]:
        show("nxp-enUS", "POST", "https://nxp.wd3.myworkdayjobs.com/wday/cxs/nxp/careers/jobs", body={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "intern"}, headers={"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}, n=300)


main()
