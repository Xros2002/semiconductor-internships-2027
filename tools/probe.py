import json
import tomllib

from tracker.match import INTERN_RE, Matcher
from tracker.models import Job
from tracker.net import make_session
from tracker.sources.workday import list_jobs, load_detail

profile = tomllib.load(open("config/profile.toml", "rb"))
m = Matcher(profile)
src = next(s for s in tomllib.load(open("config/sources.toml", "rb"))["source"] if s["id"] == "amat")
http = make_session()
for term in ["Jorhat", "intern"]:
    jobs = list_jobs(dict(src, budget=40), http, [term])
    hits = [j for j in jobs if "jorhat" in (j.location + j.title).lower() or term == "Jorhat"]
    print(f"PROBE term={term}: {len(jobs)} postings, {len(hits)} mention Jorhat")
    for j in hits[:15]:
        load_detail(src, http, j)
        print("PROBE job:", j.title, "|", j.location, "|", j.all_locations()[:3], "|", j.extra.get("country"), "|", j.posted,
              "| intern-title:", bool(INTERN_RE.search(j.title)), "| title gate:", m.title_gate(j),
              "| location_ok:", m.location_ok(j), "|", j.url)
