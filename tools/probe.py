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
    H = {"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json"}
    for host in ["seagatecareers.com", "careers.te.com", "careers.skyworksinc.com"]:
        ids = []
        for pn in [0, 1]:
            body = {"locale": "en_US", "pageNumber": pn, "sortBy": "date", "keywords": "intern", "location": "",
                    "facetFilters": {}, "brand": "", "skills": [], "categoryId": 0, "alertId": "", "rcmCandidateId": ""}
            r = requests.post(f"https://{host}/services/recruiting/v1/jobs", json=body, headers=H, timeout=25)
            d = r.json()
            res = d.get("jobSearchResult") or []
            print(f"PROBE v1 {host} page{pn}: total={d.get('totalJobs')} n={len(res)} keys={[k for k in d if k != 'jobSearchResult']}")
            if pn == 0 and res:
                print("PROBE keys", host, sorted(res[0]["response"].keys()))
                print("PROBE titles", host, [(x["response"].get("unifiedStandardTitle"), x["response"].get("unifiedStandardStart")) for x in res[:12]])
            ids.append([x["response"]["id"] for x in res])
        print("PROBE overlap", host, len(set(ids[0]) & set(ids[1])))
        j = res[0]["response"] if res else None
        if j:
            for url in [f"https://{host}/job/{j['unifiedUrlTitle']}/{j['id']}-en_US", f"https://{host}/job/{j['unifiedUrlTitle']}/{j['id']}-en_US/",
                        f"https://{host}/services/recruiting/v1/jobs/{j['id']}?locale=en_US", f"https://{host}/services/recruiting/v1/job/{j['id']}?locale=en_US"]:
                try:
                    rr = requests.get(url, headers={"User-Agent": UA}, timeout=25, allow_redirects=True)
                    t = rr.text
                    print(f"PROBE get {url[:110]}: {rr.status_code} final={rr.url[:110]} len={len(t)} hasTitle={j['unifiedStandardTitle'][:20] in t} jobdesc={'jobDescription' in t} sample={t[t.find('escription'):t.find('escription')+150]!r}")
                except Exception as e:
                    print("PROBE get ERR", url, e)


main()
