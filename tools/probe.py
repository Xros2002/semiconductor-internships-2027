import re

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
for url in ["https://seagatecareers.com/job/Wafer-Process-Control%E2%80%AFIntern-Wet-Processes-Summer-2027/15373-en_US/",
            "https://seagatecareers.com/job/Bloomington-Wafer-Process-Control%E2%80%AFIntern-Wet-Processes-Summer-2027-MN/1442989100/"]:
    t = requests.get(url, headers={"User-Agent": UA}, timeout=25).text
    print("PROBE", url[-45:], len(t))
    for pat in [r"Oct(?:ober)?\.? 22", r"10/22/2026", r"10/22/26", r"2026-10-22", r"22 Oct", r"[Pp]osted", r"[Dd]ate"]:
        for m in list(re.finditer(pat, t))[:2]:
            print("PROBE   ", pat, "->", repr(re.sub(r"\s+", " ", t[m.start() - 150:m.end() + 80])))
