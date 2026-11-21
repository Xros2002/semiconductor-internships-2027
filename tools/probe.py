from tracker.models import Job
from tracker.net import make_session
from tracker.sources.pages import successfactors_detail

http = make_session()
for url in ["https://seagatecareers.com/job/Wafer-Process-Control%E2%80%AFIntern-Wet-Processes-Summer-2027/15373-en_US/",
            "https://seagatecareers.com/job/Mechanical-Design-Intern/15525-en_US/"]:
    j = Job(source="seagate", company="Seagate", job_id="x", title="t", url=url)
    successfactors_detail({}, http, j)
    print("PROBE", url[-40:], "posted on page:", repr(j.extra.get("posted_detail")))
