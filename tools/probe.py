import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
H = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
base = "https://micron.wd1.myworkdayjobs.com"
paths = ["/job/Manassas-VA----Fab-6/Equipment-Engineer-Intern---VMEC_JR116717",
         "/job/Manassas-VA----Fab-6/Process-Engineer-Intern---VMEC_JR116720",
         "/job/Manassas-VA----Fab-6/Process-Engineer-Intern---VMEC_JR116721",
         "/job/Manassas-VA----Fab-6/Process-Engineer-Intern---VMEC_JR116722"]
for p in paths:
    r = requests.get(f"{base}/wday/cxs/micron/External{p}", headers=H, timeout=25)
    info = (r.json().get("jobPostingInfo") or {}) if r.headers.get("content-type", "").startswith("application/json") else {}
    print(f"PROBE detail {p[-30:]}: {r.status_code} posted={info.get('postedOn')} start={info.get('startDate')} end={info.get('endDate')} canApply={info.get('canApply')} url={info.get('externalUrl')}")
    for u in [f"{base}/External{p}", f"{base}/en-US/External{p}"]:
        rr = requests.get(u, headers={"User-Agent": UA}, timeout=25, allow_redirects=True)
        print(f"PROBE   page {u[len(base):len(base)+20]}...: {rr.status_code} final={rr.url[len(base):][:70]} len={len(rr.text)}")
r = requests.post(f"{base}/wday/cxs/micron/External/jobs", json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "VMEC"}, headers=H, timeout=25).json()
print("PROBE search VMEC:", r.get("total"), [(j["title"], j.get("postedOn")) for j in r.get("jobPostings", [])])
