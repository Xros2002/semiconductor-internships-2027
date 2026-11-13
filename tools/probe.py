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
    import xml.etree.ElementTree as ET, json as _j
    hosts = ["corningjobs.corning.com", "seagatecareers.com", "careers.te.com", "careers.skyworksinc.com", "jobs.murata.com", "careers.celestica.com"]
    for host in hosts:
        try:
            body = {"locale": "en_US", "pageNumber": 0, "sortBy": "date", "keywords": "intern", "location": "",
                    "facetFilters": {}, "brand": "", "skills": [], "categoryId": 0, "alertId": "", "rcmCandidateId": ""}
            r = requests.post(f"https://{host}/services/recruiting/v1/jobs", json=body,
                              headers={"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json"}, timeout=25)
            print(f"PROBE v1 {host}: {r.status_code} {r.text[:300]!r}")
        except Exception as e:
            print(f"PROBE v1 {host}: ERR {e}")
        for q in ["intern&sortColumn=referencedate&sortDirection=desc", "intern&startrow=0&sortColumn=referencedate&sortDirection=desc&searchby=title"]:
            try:
                r = requests.get(f"https://{host}/services/rss/job/?locale=en_US&keywords=({q})", headers={"User-Agent": UA}, timeout=25)
                its = list(ET.fromstring(r.text).iter("item"))
                t = [i.findtext("title")[:40] for i in its]
                print(f"PROBE rss {host} [{q[:20]}]: {len(its)} intern-titled={sum('intern' in x.lower() for x in t)} first={t[:3]}")
            except Exception as e:
                print(f"PROBE rss {host}: ERR {e}")
        try:
            r = requests.get(f"https://{host}/search/?q=intern&sortColumn=referencedate&sortDirection=desc&startrow=0", headers={"User-Agent": UA}, timeout=25)
            print(f"PROBE html {host}: {r.status_code} len={len(r.text)} jobTitle-link={r.text.count('jobTitle-link')} data-row={r.text.count('data-row')} totalCount={re.findall(r'totalCount[^0-9]{0,12}(\\d+)', r.text)[:2]} pagination={re.findall(r'Results\\s*<b>[^<]*</b>\\s*of\\s*<b>(\\d+)', r.text)[:1]}")
            i = r.text.find("jobRecordsFound"); print("PROBE html snippet", host, repr(r.text[i-100:i+200]) if i > 0 else "none")
        except Exception as e:
            print(f"PROBE html {host}: ERR {e}")


main()
