import json

import requests

H = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
base = "https://wd1.myworkdaysite.com/wday/cxs/analogdevices/External"
path = "/job/US-MA-Chelmsford-Elizabeth/Mechanical-Engineering-Intern_R267571"
d = requests.get(base + path, headers=H, timeout=25).json()
info = d.get("jobPostingInfo", {})
print("PROBE detail:", {k: info.get(k) for k in ("postedOn", "startDate", "endDate", "timeType", "jobReqId", "location")})
print("PROBE other keys:", sorted(info.keys()))
r = requests.post(base + "/jobs", json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "Mechanical Engineering Intern"}, headers=H, timeout=25).json()
for j in r.get("jobPostings", [])[:5]:
    print("PROBE search:", j.get("title"), "|", j.get("postedOn"), "|", j.get("externalPath")[-12:])
