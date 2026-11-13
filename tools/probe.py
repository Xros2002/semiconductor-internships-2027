import json
import re

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
H = {"User-Agent": UA, "Accept-Language": "en-US"}


def main():
    for host, base in [("synopsys.avature.net", "careers"), ("jobs.lenovo.com", "en_US/careers"), ("xerox.avature.net", "careers")]:
        url = f"https://{host}/{base}/SearchJobs/?search=intern&jobRecordsPerPage=50&jobOffset=0"
        t = requests.get(url, headers=H, timeout=25).text
        i = t.find("JobDetail")
        print("PROBE list", host, len(t), "date words:", sorted(set(re.findall(r"(?i)(posted[^<]{0,40}|date[^<]{0,30})", t)))[:8])
        print("PROBE list chunk", host, re.sub(r"\s+", " ", t[i - 200:i + 1500])[:1400])
        m = re.search(r'href="([^"]*JobDetail[^"]*)"', t)
        if m:
            d = requests.get(m.group(1) if m.group(1).startswith("http") else f"https://{host}{m.group(1)}", headers=H, timeout=25).text
            print("PROBE detail", host, "ld+json:", "ld+json" in d, "datePosted:", re.findall(r'"datePosted"\s*:\s*"[^"]+"', d)[:2])
            for mm in re.finditer(r"(?i)(posted|posting date|date posted|publication)", d):
                print("PROBE detail ctx", host, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", d[mm.start() - 80: mm.start() + 200]))[:240])
                break
    r = requests.get("https://boards-api.greenhouse.io/v1/boards/lightmatter/jobs?content=false", headers=H, timeout=25).json()
    print("PROBE greenhouse keys", sorted(r["jobs"][0].keys()), r["jobs"][0].get("first_published"), r["jobs"][0].get("updated_at"))


main()
