import tomllib

from tracker.match import Matcher
from tracker.net import make_session
from tracker.sources import ADAPTERS

want = {"celestica": "1439155533", "dell": "302688", "bosch": ["744000161841434", "744000161844052"],
        "vishay": ["/job/Yankton-SD/Lean-Intern_JR-21886", "/job/Yankton-SD/Quality-Engineering-Intern_JR-21905"]}
profile = tomllib.load(open("config/profile.toml", "rb"))
m = Matcher(profile)
srcs = {s["id"]: s for s in tomllib.load(open("config/sources.toml", "rb"))["source"]}
http = make_session()
for sid, ids in want.items():
    ids = ids if isinstance(ids, list) else [ids]
    src = srcs[sid]
    lister, detail = ADAPTERS[src["type"]]
    jobs = lister(src, http, profile.get("search_terms", ["intern", "co-op"]))
    for j in jobs:
        if j.job_id in ids:
            if not j.detail_loaded and detail:
                detail(src, http, j)
            m.evaluate(j)
            print(f"PROBE {sid}: {j.title} | {'; '.join(j.all_locations())[:60]} | {j.posted} | tier={j.tier} score={j.score} kw={j.keywords[:8]}")
