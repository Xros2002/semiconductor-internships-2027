import requests

from tracker.sources.pages import page_posted_date

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
for url in ["https://seagatecareers.com/job/Wafer-Process-Control%E2%80%AFIntern-Wet-Processes-Summer-2027/15373-en_US/",
            "https://seagatecareers.com/job/Bloomington-Wafer-Process-Control%E2%80%AFIntern-Wet-Processes-Summer-2027-MN/1442989100/",
            "https://seagatecareers.com/job/Mechanical-Design-Intern/15525-en_US/"]:
    r = requests.get(url, headers={"User-Agent": UA}, timeout=25)
    t = r.text
    i = t.find("atePosted")
    print("PROBE", r.status_code, url[-40:], "->", repr(page_posted_date(t)), "| ctx:", repr(t[i - 80:i + 120]) if i > 0 else "no datePosted")
