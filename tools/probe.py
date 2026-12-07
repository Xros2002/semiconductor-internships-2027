import tomllib

from tracker.match import INTERN_RE, Matcher
from tracker.net import make_session
from tracker.sources.workday import list_jobs, load_detail

profile = tomllib.load(open("config/profile.toml", "rb"))
m = Matcher(profile)
src = next(s for s in tomllib.load(open("config/sources.toml", "rb"))["source"] if s["id"] == "rtx")
http = make_session()
jobs = list_jobs(src, http, ["intern", "co-op"])
interns = [j for j in jobs if INTERN_RE.search(j.title)]
print(f"PROBE rtx: {len(jobs)} postings, {len(interns)} intern titles")
shown = 0
for j in interns:
    if "Today" not in j.posted and "Yesterday" not in j.posted:
        continue
    load_detail(src, http, j)
    reason = m.evaluate(j)
    print(f"PROBE  {j.posted:16} | {j.company:28} | {j.title[:55]:55} | {'; '.join(j.all_locations())[:35]:35} | {reason or j.tier} {j.score} {j.keywords[:5]} {j.flags[:2]}")
    shown += 1
    if shown >= 14:
        break
