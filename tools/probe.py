import socket

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
H = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
for host in ["careers.amd.com", "jobs.keysight.com", "careers.garmin.com", "careers.na.panasonic.com", "www.amd.com", "careers.keysight.com"]:
    try:
        ip = socket.gethostbyname(host)
    except Exception as e:
        ip = f"DNS {e}"
    try:
        r = requests.get(f"https://{host}/", headers={"User-Agent": UA}, timeout=(6, 15), allow_redirects=True)
        print(f"PROBE {host} ip={ip}: {r.status_code} final={r.url[:90]} server={r.headers.get('server')}")
    except Exception as e:
        print(f"PROBE {host} ip={ip}: {type(e).__name__}")
guesses = {
    "amd": [("wd1", "External"), ("wd5", "External"), ("wd1", "AMD"), ("wd5", "AMD"), ("wd1", "AMD_Careers"), ("wd5", "AMDCareers")],
    "keysight": [("wd5", "Keysight"), ("wd1", "Keysight"), ("wd5", "External"), ("wd1", "External"), ("wd5", "KeysightCareers")],
    "garmin": [("wd1", "Garmin"), ("wd5", "Garmin"), ("wd1", "External"), ("wd5", "External"), ("wd1", "GarminCareers")],
    "panasonic": [("wd5", "PNA"), ("wd1", "PNA"), ("wd5", "External"), ("wd5", "Panasonic"), ("wd1", "Panasonic"), ("wd5", "panasonic")],
}
for tenant, opts in guesses.items():
    for dc, site in opts:
        url = f"https://{dc}.myworkdaysite.com/wday/cxs/{tenant}/{site}/jobs"
        try:
            r = requests.post(url, json={"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": "intern"}, headers=H, timeout=(6, 15))
            ok = "json" in r.headers.get("content-type", "")
            print(f"PROBE wd {tenant}/{dc}/{site}: {r.status_code} total={(r.json().get('total') if ok and r.status_code == 200 else '-')}")
            if ok and r.status_code == 200:
                break
        except Exception as e:
            print(f"PROBE wd {tenant}/{dc}/{site}: {type(e).__name__}")
