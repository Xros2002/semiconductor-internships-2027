import re

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def get(url, **kw):
    return requests.get(url, headers={"User-Agent": UA, "Accept": "text/html"}, timeout=(6, 20), allow_redirects=True, **kw)


t = get("https://www.amd.com/en/corporate/careers.html").text
print("PROBE amd icims urls:", sorted(set(re.findall(r"https?://[a-z0-9.-]*icims\.com[^\"' <>]*", t)))[:6])
print("PROBE amd careers links:", sorted(set(re.findall(r"https?://careers\.amd\.com[^\"' <>]*", t)))[:6])
for name, url in [("garmin", "https://www.garmin.com/en-US/careers/job-listings/"), ("panasonic", "https://careers.na.panasonic.com/")]:
    t = get(url).text
    urls = sorted(set(re.findall(r"https?://[a-z0-9.-]+\.[a-z]{2,}(?:/[^\"' <>()]*)?", t)))
    keep = [u for u in urls if re.search(r"api|job|career|search|workday|eightfold|phenom|smartrecruit|icims|successfactors|oracle|greenhouse|lever|jibe|avature|feed", u, re.I)]
    print(f"PROBE {name} urls:", keep[:25])
    for m in re.finditer(r"(api/[a-z0-9_/.-]+|/jobs\.json|graphql|__NEXT_DATA__|window\.__[A-Z_]+)", t, re.I):
        print(f"PROBE {name} token:", m.group(1), "|", re.sub(r"\s+", " ", t[max(0, m.start() - 60):m.end() + 60])[:200])
        break
    i = t.find("ntern")
    print(f"PROBE {name} 'intern' context:", re.sub(r"\s+", " ", t[max(0, i - 200):i + 200]) if i > 0 else "none")
