import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"


def show(label, r):
    print(f"PROBE {label}: {r.status_code} ct={r.headers.get('content-type')} server={r.headers.get('server')} "
          f"cf={r.headers.get('cf-ray')} len={len(r.content)} body={r.text[:300]!r}")


def main():
    tenants = [("nvidia", "wd5", "NVIDIAExternalCareerSite"), ("amat", "wd1", "External"), ("intel", "wd1", "External"),
               ("cisco", "wd5", "Cisco_Careers"), ("asmlext1", "wd3", "asmlext1")]
    for t, dc, site in tenants:
        base = f"https://{t}.{dc}.myworkdayjobs.com"
        body = {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "intern"}
        for hdr in [{"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"},
                    {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US", "User-Agent": UA}]:
            try:
                r = requests.post(f"{base}/wday/cxs/{t}/{site}/jobs", json=body, headers=hdr, timeout=25)
                show(f"{t} POST ua={'User-Agent' in hdr}", r)
            except Exception as e:
                print("PROBE", t, "ERR", e)
        try:
            s = requests.Session()
            r = s.get(f"{base}/en-US/{site}", headers={"User-Agent": UA}, timeout=25)
            show(f"{t} GET page", r)
            r = s.post(f"{base}/wday/cxs/{t}/{site}/jobs", json=body,
                       headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": UA}, timeout=25)
            show(f"{t} POST after page", r)
        except Exception as e:
            print("PROBE", t, "ERR", e)


main()
