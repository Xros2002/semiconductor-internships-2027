import re

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
SIG = r"(myworkdayjobs\.com|myworkdaysite\.com|eightfold\.ai|phenompeople|phenom|smartrecruiters|successfactors|oraclecloud\.com|icims\.com|avature|greenhouse\.io|lever\.co|jibe|ashbyhq|taleo|brassring|careers\.[a-z0-9.-]+|jobs\.[a-z0-9.-]+)"
for url in ["https://careers.amd.com/", "https://www.amd.com/en/corporate/careers.html", "https://jobs.keysight.com/", "https://careers.keysight.com/",
            "https://www.keysight.com/us/en/about/careers.html", "https://careers.garmin.com/", "https://www.garmin.com/en-US/company/careers/",
            "https://careers.na.panasonic.com/", "https://na.panasonic.com/us/careers"]:
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept": "text/html"}, timeout=(6, 20), allow_redirects=True)
        sigs = sorted(set(m.group(1).lower() for m in re.finditer(SIG, r.text, re.I)))[:12]
        print(f"PROBE {url}: {r.status_code} final={r.url[:80]} len={len(r.text)} sigs={sigs}")
    except Exception as e:
        print(f"PROBE {url}: {type(e).__name__}")
