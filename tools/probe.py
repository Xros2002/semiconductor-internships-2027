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
for term in ["Assam", "India intern"]:
    jobs = list_jobs(dict(src, budget=40), http, [term])
    print(f"PROBE term={term}: {len(jobs)} postings")
    fresh = [j for j in jobs if any(w in j.posted for w in ("Today", "Yesterday", "2 Days", "3 Days"))]
    print(f"PROBE   posted in last 3 days: {len(fresh)}")
    for j in fresh[:25]:
        print("PROBE  ", j.posted, "|", j.title[:70], "|", j.location[:50], "| intern:", bool(INTERN_RE.search(j.title)))
