"""Search-style enterprise systems: SmartRecruiters, Oracle Recruiting Cloud,
Eightfold, Jibe (e.g. careers.amd.com) and amazon.jobs."""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import quote

from ..models import Job
from ..net import request
from ..textutil import html_to_text


# ---------------------------------------------------------------- SmartRecruiters
def _sr_api(src) -> str:
    return f"https://api.smartrecruiters.com/v1/companies/{src['company_id']}/postings"


def smartrecruiters_list(src, http, search_terms):
    found = {}
    for term in src.get("search", search_terms):
        offset = 0
        for _ in range(src.get("max_pages", 5)):
            url = f"{_sr_api(src)}?q={quote(term)}&limit=100&offset={offset}"
            data = request(http, "GET", url).json()
            items = data.get("content") or []
            for p in items:
                pid = str(p.get("id"))
                loc = p.get("location") or {}
                loc_text = ", ".join(
                    x for x in [loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()] if x
                )
                job = Job(
                    source=src["id"],
                    company=src["company"],
                    job_id=pid,
                    title=(p.get("name") or "").strip(),
                    url=f"https://jobs.smartrecruiters.com/{src['company_id']}/{pid}",
                    location=loc_text,
                    posted=(p.get("releasedDate") or "")[:10],
                )
                if loc.get("country"):
                    job.extra["country"] = loc["country"]
                found.setdefault(pid, job)
            offset += 100
            if len(items) < 100 or offset >= (data.get("totalFound") or 0):
                break
    return list(found.values())


def smartrecruiters_detail(src, http, job: Job):
    data = request(http, "GET", f"{_sr_api(src)}/{job.job_id}").json()
    sections = ((data.get("jobAd") or {}).get("sections")) or {}
    parts = []
    for name in ("jobDescription", "qualifications", "additionalInformation"):
        txt = html_to_text((sections.get(name) or {}).get("text"))
        if txt:
            parts.append(txt)
    job.description = "\n\n".join(parts)
    if data.get("postingUrl"):
        job.url = data["postingUrl"]
    job.detail_loaded = True


# ---------------------------------------------------------------- Oracle Recruiting Cloud
def _oracle_base(src) -> str:
    return f"https://{src['host']}/hcmRestApi/resources/latest"


def oracle_list(src, http, search_terms):
    host, site = src["host"], src["site"]
    found = {}
    for term in src.get("search", search_terms):
        offset = 0
        for _ in range(src.get("max_pages", 6)):
            finder = (
                f"findReqs;siteNumber={site},limit=50,offset={offset},"
                f"keyword={quote(term)},sortBy=POSTING_DATES_DESC"
            )
            url = (
                f"{_oracle_base(src)}/recruitingCEJobRequisitions?onlyData=true"
                f"&expand=requisitionList.secondaryLocations&finder={finder}"
            )
            data = request(http, "GET", url).json()
            items = data.get("items") or []
            reqs = (items[0].get("requisitionList") if items else None) or []
            total = (items[0].get("TotalJobsCount") if items else 0) or 0
            for r in reqs:
                rid = str(r.get("Id"))
                secondary = [x.get("Name") for x in r.get("secondaryLocations") or [] if x.get("Name")]
                job = Job(
                    source=src["id"],
                    company=src["company"],
                    job_id=rid,
                    title=(r.get("Title") or "").strip(),
                    url=f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{rid}",
                    location=r.get("PrimaryLocation") or "",
                    locations=secondary,
                    posted=r.get("PostedDate") or "",
                )
                if r.get("PrimaryLocationCountry"):
                    job.extra["country"] = r["PrimaryLocationCountry"]
                found.setdefault(rid, job)
            offset += 50
            if len(reqs) < 50 or offset >= total:
                break
    return list(found.values())


def oracle_detail(src, http, job: Job):
    url = (
        f"{_oracle_base(src)}/recruitingCEJobRequisitionDetails?expand=all&onlyData=true"
        f'&finder=ById;Id=%22{job.job_id}%22,siteNumber={src["site"]}'
    )
    data = request(http, "GET", url).json()
    items = data.get("items") or [{}]
    d = items[0]
    parts = [
        html_to_text(d.get(k))
        for k in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr")
    ]
    job.description = "\n\n".join(p for p in parts if p)
    job.detail_loaded = True


# ---------------------------------------------------------------- Eightfold
def eightfold_list(src, http, search_terms):
    host, domain = src["host"], src["domain"]
    found = {}
    for term in src.get("search", search_terms):
        start = 0
        for _ in range(src.get("max_pages", 15)):
            url = (
                f"https://{host}/api/apply/v2/jobs?domain={domain}&start={start}&num=10"
                f"&query={quote(term)}&location={quote(src.get('location', 'United States'))}"
                f"&sort_by=timestamp"
            )
            data = request(http, "GET", url).json()
            pos = data.get("positions") or []
            for p in pos:
                pid = str(p.get("id"))
                ts = p.get("t_create")
                found.setdefault(
                    pid,
                    Job(
                        source=src["id"],
                        company=src["company"],
                        job_id=pid,
                        title=(p.get("name") or "").strip(),
                        url=p.get("canonicalPositionUrl") or f"https://{host}/careers/job/{pid}",
                        location=p.get("location") or "",
                        locations=list(p.get("locations") or []),
                        posted=datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat() if ts else "",
                    ),
                )
            start += 10
            if len(pos) < 10 or start >= (data.get("count") or 0):
                break
    return list(found.values())


def eightfold_detail(src, http, job: Job):
    url = f"https://{src['host']}/api/apply/v2/jobs/{job.job_id}?domain={src['domain']}"
    data = request(http, "GET", url).json()
    job.description = html_to_text(data.get("job_description"))
    job.detail_loaded = True


# ---------------------------------------------------------------- Jibe (careers.amd.com etc.)
def jibe_list(src, http, search_terms):
    host = src["host"]
    found = {}
    for term in src.get("search", search_terms):
        for page in range(1, src.get("max_pages", 5) + 1):
            url = (
                f"https://{host}/api/jobs?keywords={quote(term)}&page={page}&limit=100"
                f"&sortBy=posted_date&descending=true&internal=false"
            )
            data = request(http, "GET", url).json()
            items = data.get("jobs") or []
            for it in items:
                d = it.get("data") or it
                rid = str(d.get("req_id") or d.get("slug"))
                job = Job(
                    source=src["id"],
                    company=src["company"],
                    job_id=rid,
                    title=(d.get("title") or "").strip(),
                    url=f"https://{host}{src.get('job_path', '/careers-home/jobs/')}{rid}",
                    location=d.get("full_location") or d.get("location_name") or "",
                    posted=(d.get("posted_date") or "")[:10],
                    description=html_to_text(d.get("description")),
                    detail_loaded=True,
                )
                if d.get("country"):
                    job.extra["country"] = d["country"]
                found.setdefault(rid, job)
            if len(items) < 100:
                break
    return list(found.values())


# ---------------------------------------------------------------- amazon.jobs
def amazon_list(src, http, search_terms):
    found = {}
    for q in src.get("queries", ["mechanical engineer intern"]):
        url = (
            "https://www.amazon.jobs/en/search.json?"
            f"base_query={quote(q)}&result_limit=100&offset=0&sort=recent&country=USA"
        )
        data = request(http, "GET", url, headers={"Accept": "application/json"}).json()
        for j in data.get("jobs") or []:
            jid = str(j.get("id_icims") or j.get("id"))
            desc = "\n\n".join(
                html_to_text(j.get(k))
                for k in ("description", "basic_qualifications", "preferred_qualifications")
                if j.get(k)
            )
            found.setdefault(
                jid,
                Job(
                    source=src["id"],
                    company=src["company"],
                    job_id=jid,
                    title=(j.get("title") or "").strip(),
                    url="https://www.amazon.jobs" + (j.get("job_path") or f"/en/jobs/{jid}"),
                    location=j.get("normalized_location") or j.get("location") or "",
                    posted=j.get("posted_date") or "",
                    description=desc,
                    detail_loaded=True,
                ),
            )
    return list(found.values())
