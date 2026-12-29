import requests, json
r = requests.get("https://boards-api.greenhouse.io/v1/boards/lightmatter/jobs", timeout=30).json()
for j in r["jobs"]:
    t = j["title"]
    if "intern" in t.lower():
        print(j["id"], "| first_published", j.get("first_published"), "| updated", j.get("updated_at"), "|", t)
d = requests.get("https://boards-api.greenhouse.io/v1/boards/lightmatter/jobs/5473871008", timeout=30)
print("single:", d.status_code, {k: d.json().get(k) for k in ("title", "first_published", "updated_at", "requisition_id")})
