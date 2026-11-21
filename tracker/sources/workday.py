"""Workday career sites (myworkdayjobs.com / myworkdaysite.com).

Uses the JSON endpoints the career page itself calls:
  POST https://{host}/wday/cxs/{tenant}/{site}/jobs          (search)
  GET  https://{host}/wday/cxs/{tenant}/{site}{externalPath}  (job detail)

Result pages after the first are fetched in parallel, so even a site with
~900 matching postings is read in a few seconds.
"""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from ..models import Job
from ..net import FetchError, request
from ..textutil import html_to_text

PAGE = 20            # Workday's maximum page size
PAGE_WORKERS = 6     # parallel page requests per site
MAX_PAGES = 50
# Workday rate-limits bursts (HTTP 429), so requests to one Workday data
# centre (wd1, wd5, ...) are capped, whichever company they are for.
PER_DATACENTRE = 6
_gates: dict = {}
_gates_lock = threading.Lock()


def _gate(src):
    dc = re.search(r"\.(wd\d+)\.", src.get("host", "") or "")
    key = dc.group(1) if dc else src.get("host", "")
    with _gates_lock:
        return _gates.setdefault(key, threading.BoundedSemaphore(PER_DATACENTRE))


BUDGET = 12          # seconds per site; results are relevance-sorted, so real intern titles come first
# Some tenants reject a full browser Accept-Language list ("en-US,en;q=0.9") with HTTP 422.
HDR = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}


def _api(src) -> str:
    return f"https://{src['host']}/wday/cxs/{src['tenant']}/{src['site']}"


def _public(src, path: str) -> str:
    if "myworkdaysite.com" in src["host"]:
        return f"https://{src['host']}/recruiting/{src['tenant']}/{src['site']}{path}"
    return f"https://{src['host']}/en-US/{src['site']}{path}"


def _search(src, http, headers, term, offset):
    body = {"appliedFacets": src.get("facets", {}), "limit": PAGE, "offset": offset, "searchText": term}
    with _gate(src):
        r = request(http, "POST", f"{_api(src)}/jobs", json=body, headers=headers, timeout=12, retries=2)
    if "json" not in (r.headers.get("content-type") or ""):
        raise FetchError("Workday is showing a maintenance page instead of job data")
    return r.json()


def _first_page(src, http, headers, term, state):
    try:
        return _search(src, http, headers, term, 0)
    except FetchError as e:
        # Some tenants only answer once the browser has loaded the site and
        # holds its session cookie. Load it once and try again.
        if state.get("warmed") or not any(c in str(e) for c in ("HTTP 400", "HTTP 403", "HTTP 422")):
            raise
        state["warmed"] = True
        request(http, "GET", _public(src, ""), headers={"Accept": "text/html"})
        return _search(src, http, headers, term, 0)


def list_jobs(src, http, search_terms):
    found: dict[str, Job] = {}
    headers = {**HDR, "Referer": _public(src, "").rstrip("/")}
    state: dict = {"t0": time.time()}
    for term in src.get("search", search_terms):
        first = _first_page(src, http, headers, term, state)
        total = first.get("total") or 0
        limit = PAGE * src.get("max_pages", MAX_PAGES)
        offsets = list(range(PAGE, min(total, limit), PAGE))
        pages = [first]
        if offsets:
            with ThreadPoolExecutor(PAGE_WORKERS) as ex:
                for i in range(0, len(offsets), PAGE_WORKERS * 2):
                    if time.time() - state.setdefault("t0", time.time()) > src.get("budget", BUDGET):
                        break
                    batch = offsets[i: i + PAGE_WORKERS * 2]
                    pages += list(ex.map(lambda o: _search(src, http, headers, term, o), batch))
        for data in pages:
            for p in data.get("jobPostings") or []:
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
    return list(found.values())


def load_detail(src, http, job: Job):
    with _gate(src):
        data = request(http, "GET", _api(src) + job.job_id, headers={"Accept": "application/json", "Accept-Language": "en-US"}).json()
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
        job.extra["posted_detail"] = info["startDate"]
    job.detail_loaded = True
