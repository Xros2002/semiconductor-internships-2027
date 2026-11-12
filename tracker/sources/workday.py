"""Workday career sites (myworkdayjobs.com / myworkdaysite.com).

Uses the JSON endpoints the career page itself calls:
  POST https://{host}/wday/cxs/{tenant}/{site}/jobs          (search)
  GET  https://{host}/wday/cxs/{tenant}/{site}{externalPath}  (job detail)
"""
from __future__ import annotations

from ..models import Job
from ..net import request
from ..textutil import html_to_text

PAGE = 20
HDR = {"Content-Type": "application/json", "Accept": "application/json"}


def _api(src) -> str:
    return f"https://{src['host']}/wday/cxs/{src['tenant']}/{src['site']}"


def _public(src, path: str) -> str:
    if "myworkdaysite.com" in src["host"]:
        return f"https://{src['host']}/recruiting/{src['tenant']}/{src['site']}{path}"
    return f"https://{src['host']}/en-US/{src['site']}{path}"


def list_jobs(src, http, search_terms):
    found: dict[str, Job] = {}
    headers = {**HDR, "Referer": _public(src, "").rstrip("/")}
    for term in src.get("search", search_terms):
        offset, total, pages = 0, None, 0
        while pages < src.get("max_pages", 15):
            body = {"appliedFacets": {}, "limit": PAGE, "offset": offset, "searchText": term}
            data = request(http, "POST", f"{_api(src)}/jobs", json=body, headers=headers).json()
            posts = data.get("jobPostings") or []
            if total is None:
                total = data.get("total") or 0
            for p in posts:
                path = p.get("externalPath")
                if not path or path in found:
                    continue
                found[path] = Job(
                    source=src["id"],
                    company=src["company"],
                    job_id=path,
                    title=(p.get("title") or "").strip(),
                    url=_public(src, path),
                    location=p.get("locationsText") or "",
                    posted=p.get("postedOn") or "",
                )
            pages += 1
            offset += PAGE
            if len(posts) < PAGE or (total and offset >= total):
                break
    return list(found.values())


def load_detail(src, http, job: Job):
    data = request(http, "GET", _api(src) + job.job_id, headers={"Accept": "application/json"}).json()
    info = data.get("jobPostingInfo") or {}
    job.description = html_to_text(info.get("jobDescription"))
    locs = [info.get("location")] + list(info.get("additionalLocations") or [])
    job.locations = [l for l in locs if l]
    country = (info.get("country") or {}).get("descriptor")
    if country:
        job.extra["country"] = country
    if info.get("externalUrl"):
        job.url = info["externalUrl"]
    if info.get("startDate"):
        job.extra["start_date"] = info["startDate"]
    job.detail_loaded = True
