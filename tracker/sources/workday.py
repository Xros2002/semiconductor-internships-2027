"""Workday career sites (myworkdayjobs.com / myworkdaysite.com).

Uses the JSON endpoints the career page itself calls:
  POST https://{host}/wday/cxs/{tenant}/{site}/jobs          (search)
  GET  https://{host}/wday/cxs/{tenant}/{site}{externalPath}  (job detail)

"""
from __future__ import annotations

import random
import re
import threading
import time

from ..models import Job
from ..net import FetchError, request
from ..textutil import html_to_text

PAGE = 20            # Workday's maximum page size
# Workday sits behind Cloudflare, which refuses (HTTP 429) roughly a third of
# requests from GitHub's servers, however slowly they are sent. A refused
# request is retried a few times after a short pause, and the tracker keeps the
# number of requests small: it narrows each site to US internship postings with
# the site's own filters (found on the first page of results).
MAX_CONCURRENT = 10  # Workday requests in flight at once, all sites together
PAUSE = 0.05         # seconds after each request
TRIES = 5            # attempts per request when Workday refuses it
MAX_PAGES = 15       # pages per search when a site has no internship filter
REFUSALS_TO_STOP = 80
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)
_refused = {"n": 0}
_lock = threading.Lock()
STATS: dict = {}     # site id -> how it was read (shown by "check")

# Some tenants reject a full browser Accept-Language list ("en-US,en;q=0.9") with HTTP 422.
HDR = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
_US = re.compile(r"^\s*(united states( of america)?|usa|us)\s*$", re.I)
_INTERN = re.compile(r"\b(intern|interns|internship|co-?op|student|trainee)\b", re.I)


def reset():
    """Called at the start of each run."""
    _refused["n"] = 0
    STATS.clear()


def _api(src) -> str:
    """Workday answers the same API on two hostnames. Cloudflare refuses most
    requests from GitHub's servers to company.wdN.myworkdayjobs.com but not to
    wdN.myworkdaysite.com, so the latter is used unless a site lacks it."""
    host = src["host"]
    if not src.get("_api_on_own_host"):
        m = re.search(r"(?:^|\.)(wd\d+)\.myworkday(?:jobs|site)\.com$", host)
        if m:
            host = f"{m.group(1)}.myworkdaysite.com"
    return f"https://{host}/wday/cxs/{src['tenant']}/{src['site']}"


def _public(src, path: str) -> str:
    if "myworkdaysite.com" in src["host"]:
        return f"https://{src['host']}/recruiting/{src['tenant']}/{src['site']}{path}"
    return f"https://{src['host']}/en-US/{src['site']}{path}"


def _refusal(r) -> bool:
    if r.status_code == 429:
        return True
    ct = (r.headers.get("content-type") or "").lower()
    return (r.status_code == 200 and "html" in ct and "cloudflare" in (r.headers.get("server") or "").lower()
            and "429" in r.text[:3000])


def _call(http, method, url, **kw):
    for attempt in range(TRIES):
        if _refused["n"] >= REFUSALS_TO_STOP:
            raise FetchError("HTTP 429: Workday is refusing requests from this run; trying again next run")
        with _slots:
            try:
                r = http.request(method, url, timeout=12, **kw)
            except Exception as e:  # noqa: BLE001 - network hiccup: retry like a refusal
                r, err = None, e
            time.sleep(PAUSE)
        if r is not None and not _refusal(r):
            if r.status_code >= 400:
                raise FetchError(f"HTTP {r.status_code} from {url[:90]}")
            return r
        with _lock:
            _refused["n"] += 1
        if attempt < TRIES - 1:
            time.sleep(1.5 + attempt * 1.5 + random.random())
    raise FetchError(f"HTTP 429 from {url[:90]} after {TRIES} tries" if r is not None else f"{type(err).__name__}: {err}")


def _search(src, http, headers, term, offset, facets):
    body = {"appliedFacets": {**src.get("facets", {}), **facets}, "limit": PAGE, "offset": offset, "searchText": term}
    r = _call(http, "POST", f"{_api(src)}/jobs", json=body, headers=headers)
    if "json" not in (r.headers.get("content-type") or ""):
        if r.status_code == 200 and "cloudflare" in (r.headers.get("server") or "").lower() and "429" in r.text[:2000]:
            raise FetchError("HTTP 429 from Workday (Cloudflare)")
        raise FetchError("Workday is showing a maintenance page instead of job data")
    return r.json()


def _first_page(src, http, headers, term, state):
    try:
        return _search(src, http, headers, term, 0, {})
    except FetchError as e:
        if not src.get("_api_on_own_host") and "HTTP 429" not in str(e):
            src["_api_on_own_host"] = True     # this site answers only on its own hostname
            return _first_page(src, http, headers, term, state)
        # Some tenants only answer once the browser has loaded the site and
        # holds its session cookie. Load it once and try again.
        if state.get("warmed") or not any(c in str(e) for c in ("HTTP 400", "HTTP 403", "HTTP 422")):
            raise
        state["warmed"] = True
        _call(http, "GET", _public(src, ""), headers={"Accept": "text/html"})
        return _search(src, http, headers, term, 0, {})


def _filters(facets):
    """The site's own filters for US locations and for internship postings."""
    us = intern = None
    stack = [(f.get("facetParameter"), f.get("values") or []) for f in facets or []]
    while stack:
        param, values = stack.pop(0)
        for v in values:
            if v.get("values"):
                stack.append((v.get("facetParameter") or param, v["values"]))
            d = v.get("descriptor") or ""
            if us is None and _US.match(d) and v.get("id"):
                us = (param, v["id"])
            if param in ("workerSubType", "Worker_Sub_Type", "workerType", "timeType", "Time_Type") and _INTERN.search(d) and v.get("id"):
                if intern is None or intern[0] == param:
                    intern = (param, (intern[1] if intern else []) + [v["id"]])
    return us, intern


def _pages(src, http, headers, term, facets, first=None, max_pages=MAX_PAGES):
    data = first or _search(src, http, headers, term, 0, facets)
    out = [data]
    total = data.get("total") or 0
    for off in range(PAGE, min(total, PAGE * max_pages), PAGE):
        out.append(_search(src, http, headers, term, off, facets))
    return out


def list_jobs(src, http, search_terms):
    found: dict[str, Job] = {}
    headers = {**HDR, "Referer": _public(src, "").rstrip("/")}
    state: dict = {}
    first = _first_page(src, http, headers, "intern", state)
    us, intern = _filters(first.get("facets"))
    us_f = {us[0]: [us[1]]} if us else {}
    pages = [first]
    if intern:
        # every posting the site files as an internship or co-op, in the US; the
        # first page (best "intern" matches) also covers ones filed under another type
        pages += _pages(src, http, headers, "", {**us_f, intern[0]: intern[1]})
        how = f"internship filter{' + US filter' if us else ''}"
    else:
        for term in src.get("search", search_terms):
            pages += _pages(src, http, headers, term, us_f, max_pages=MAX_PAGES if term == "intern" else 3)
        how = "search" + (" + US filter" if us else "")
    STATS[src["id"]] = f"{how}, {len(pages)} pages"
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
    data = _call(http, "GET", _api(src) + job.job_id, headers={"Accept": "application/json", "Accept-Language": "en-US"}).json()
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
    # RTX posts for all its businesses on one site: name the one the description
    # mentions first (its "About RTX" boilerplate, which names all, comes later)
    low = job.description.lower()
    hits = sorted((low.find(n.lower()), n) for n in src.get("business_names") or [] if n.lower() in low)
    if hits:
        job.company = f"{src['company']} – {hits[0][1]}"
    job.detail_loaded = True
