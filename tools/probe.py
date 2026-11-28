import re

import requests

from tracker.sources.pages import page_posted_date

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
for url in ["https://corningjobs.corning.com/job/Harrodsburg-MeltingForming-Process-Engineering-Intern-Summer-2027-KY-40330/1425737000/",
            "https://corningjobs.corning.com/job/Harrodsburg-Controls-Intern-Summer-2027-KY-40330/1425162800/"]:
    t = requests.get(url, headers={"User-Agent": UA}, timeout=25).text
    print("PROBE", url[-40:], "page date:", repr(page_posted_date(t)))
    for pat in [r"[Dd]ate", r"[Pp]osted", r"2026"]:
        for m in list(re.finditer(pat, t))[:3]:
            print("PROBE   ", pat, repr(re.sub(r"\s+", " ", t[max(0, m.start() - 120):m.end() + 80])))
t = requests.get("https://corningjobs.corning.com/search/?q=intern&sortColumn=referencedate&sortDirection=desc", headers={"User-Agent": UA}, timeout=25).text
rows = re.findall(r'href="(/job/[^"]+/(\d+)/)"[^>]*>([^<]+)<.*?jobDate[^>]*>\s*([^<]+)<', t, re.S)
seen = set()
for href, jid, title, d in rows:
    if jid in seen:
        continue
    seen.add(jid)
    print("PROBE row", d.strip(), jid, title.strip()[:60])
