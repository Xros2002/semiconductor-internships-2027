"""More career-site systems: Eightfold (incl. the newer PCSX API), Phenom,
Avature, iCIMS, ADP Workforce Now and jobs.apple.com.

Each list function returns Job objects; the matching detail function (if any)
fills in the description for postings that pass the title filter."""
from __future__ import annotations

import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import quote, urljoin

from ..match import is_us
from ..models import Job
from ..net import FetchError, request
from ..textutil import html_to_text


def _ts_date(ts) -> str:
    try:
        ts = float(ts)
        if ts > 1e12:
            ts /= 1000
        return datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
    except (TypeError, ValueError):
        return ""


# ---------------------------------------------------------------- Eightfold
def _ef_positions(data):
    if isinstance(data.get("data"), dict):
        data = data["data"]
    return data.get("positions") or [], data.get("count") or data.get("totalCount") or 0


def eightfold_list(src, http, search_terms):
    host, domain = src["host"], src["domain"]
    loc = quote(src.get("location", "United States"))
    found = {}
    api = None
    for term in src.get("search", search_terms):
        start = 0
        for _ in range(src.get("max_pages", 20)):
            urls = {
                "pcsx": f"https://{host}/api/pcsx/search?domain={domain}&query={quote(term)}"
                        f"&location={loc}&start={start}&sort_by=timestamp",
                "v2": f"https://{host}/api/apply/v2/jobs?domain={domain}&start={start}&num=10"
                      f"&query={quote(term)}&location={loc}&sort_by=timestamp",
            }
            order = [api] if api else ["pcsx", "v2"]
            data, err = None, None
            for kind in order:
                try:
                    data = request(http, "GET", urls[kind], headers={"Accept": "application/json"}).json()
                    api = kind
                    break
                except (FetchError, ValueError) as e:
                    err = e
            if data is None:
                raise FetchError(str(err))
            pos, count = _ef_positions(data)
            for p in pos:
                pid = str(p.get("id") or p.get("positionId") or "")
                if not pid or pid in found:
                    continue
                locs = p.get("locations") or p.get("standardizedLocations") or []
                locs = [l if isinstance(l, str) else (l.get("name") or "") for l in locs]
                url = p.get("canonicalPositionUrl") or p.get("positionUrl") or f"https://{host}/careers/job/{pid}"
                if url.startswith("/"):
                    url = f"https://{host}{url}"
                job = Job(
                    source=src["id"], company=src["company"], job_id=pid,
                    title=(p.get("name") or p.get("title") or "").strip(), url=url,
                    location=p.get("location") or (locs[0] if locs else ""), locations=locs,
                    posted=_ts_date(p.get("t_create") or p.get("postedTs") or p.get("creationTs")),
                )
                job.extra["ef_api"] = api
                found[pid] = job
            start += len(pos) or 10
            if not pos or start >= count:
                break
    return list(found.values())


def eightfold_detail(src, http, job: Job):
    host, domain = src["host"], src["domain"]
    if job.extra.get("ef_api") == "pcsx":
        url = f"https://{host}/api/pcsx/position_details?position_id={job.job_id}&domain={domain}&hl=en"
    else:
        url = f"https://{host}/api/apply/v2/jobs/{job.job_id}?domain={domain}"
    data = request(http, "GET", url, headers={"Accept": "application/json"}).json()
    d = data.get("data") if isinstance(data.get("data"), dict) else data
    job.description = html_to_text(d.get("jobDescription") or d.get("job_description") or d.get("description"))
    job.detail_loaded = True


# ---------------------------------------------------------------- Phenom
def _ddo(page: str) -> dict:
    i = page.find("phApp.ddo")
    if i < 0:
        return {}
    j = page.find("{", i)
    try:
        obj, _ = json.JSONDecoder().raw_decode(page[j:])
        return obj
    except ValueError:
        return {}


def phenom_list(src, http, search_terms):
    host, prefix = src["host"], src.get("prefix", "/us/en")
    found = {}

    def page_at(term, off):
        url = f"https://{host}{prefix}/search-results?keywords={quote(term)}&from={off}&s=1"
        return _ddo(request(http, "GET", url, headers={"Accept": "text/html"}).text)

    for term in src.get("search", search_terms):
        first = page_at(term, 0)
        rs = first.get("eagerLoadRefineSearch") or first.get("refineSearch") or {}
        if not rs:
            raise FetchError(f"Phenom page had no search data ({host})")
        total = rs.get("totalHits") or 0
        size = rs.get("hits") or len((rs.get("data") or {}).get("jobs") or []) or 10
        pages = [rs]
        offsets = list(range(size, min(total, size * src.get("max_pages", 10)), size))
        if offsets:
            with ThreadPoolExecutor(4) as ex:
                for d in ex.map(lambda o: page_at(term, o), offsets):
                    pages.append(d.get("eagerLoadRefineSearch") or d.get("refineSearch") or {})
        for rs in pages:
            for j in (rs.get("data") or {}).get("jobs") or []:
                jid = str(j.get("jobId") or j.get("jobSeqNo") or "")
                if not jid or jid in found:
                    continue
                locs = j.get("multi_location") or []
                job = Job(
                    source=src["id"], company=src["company"], job_id=jid,
                    title=(j.get("title") or "").strip(),
                    url=f"https://{host}{prefix}/job/{jid}",
                    location=j.get("location") or ", ".join(x for x in [j.get("city"), j.get("state"), j.get("country")] if x),
                    locations=[l for l in locs if isinstance(l, str)],
                    posted=(j.get("postedDate") or j.get("dateCreated") or "")[:10],
                )
                if j.get("country"):
                    job.extra["country"] = j["country"]
                found[jid] = job
    return list(found.values())


def phenom_detail(src, http, job: Job):
    page = request(http, "GET", job.url, headers={"Accept": "text/html"}).text
    d = _ddo(page)
    jd = ((d.get("jobDetail") or {}).get("data") or {}).get("job") or {}
    job.description = html_to_text(jd.get("description")) or html_to_text(page)[:15000]
    job.detail_loaded = True


# ---------------------------------------------------------------- Avature
_AV_LINK = re.compile(r"""<a[^>]+href=["']([^"']*(?:JobDetail|FolderDetail)[^"']*)["'][^>]*>(.*?)</a>""", re.I | re.S)
_AV_ID = re.compile(r"jobId=(\d+)|/(?:JobDetail|FolderDetail)/(?:[^/\"'?]+/)?(\d+)")
_AV_LOC = re.compile(r"""class=["'][^"']*location[^"']*["'][^>]*>(.*?)</""", re.I | re.S)
_SKIP_TEXT = {"apply", "apply now", "learn more", "view job", "read more", "more", "details", ""}


def avature_list(src, http, search_terms):
    host, base = src["host"], src.get("base", "careers").strip("/")
    found = {}
    # a site with a students' list of its own (list_path, as Omterra's) is read whole, page by page
    listed = src.get("list_path")
    step = int(src.get("per_page", 20 if listed else 50))
    for term in ([""] if listed else src.get("search", search_terms)):
        off = 0
        for _ in range(src.get("max_pages", 10)):
            if listed:
                url = f"https://{host}/{base}/{listed}/?folderRecordsPerPage={step}&folderOffset={off}"
            elif src.get("search_in_path"):
                # newer Avature sites (Siemens since Sep 2026) take the search word in the address
                url = (f"https://{host}/{base}/SearchJobs/{quote(term)}?folderRecordsPerPage={step}&folderOffset={off}"
                       f"&jobRecordsPerPage={step}&jobOffset={off}")
            else:
                url = f"https://{host}/{base}/SearchJobs/?search={quote(term)}&jobRecordsPerPage=50&jobOffset={off}"
            page = request(http, "GET", url, headers={"Accept": "text/html"}).text
            new = 0
            matches = list(_AV_LINK.finditer(page))
            for k, m in enumerate(matches):
                href, text = m.group(1), html.unescape(re.sub(r"<[^>]+>|\s+", " ", m.group(2))).strip()
                idm = _AV_ID.search(href)
                if not idm or text.lower() in _SKIP_TEXT:
                    continue
                jid = idm.group(1) or idm.group(2)
                if jid in found:
                    continue
                chunk = page[m.end(): matches[k + 1].start() if k + 1 < len(matches) else m.end() + 3000][:3000]
                lm = _AV_LOC.search(chunk)
                loc = re.sub(r"<[^>]+>|\s+", " ", lm.group(1)).strip() if lm else ""
                if not loc:
                    for span in re.findall(r"<span[^>]*>(.*?)</span>", chunk, re.S):
                        t = re.sub(r"<[^>]+>|\s+", " ", span).strip()
                        if "," in t and is_us([t]) is not None:
                            loc = t
                            break
                found[jid] = Job(source=src["id"], company=src["company"], job_id=jid,
                                 title=text, url=urljoin(url, href), location=loc,
                                 posted=_av_posted(chunk))
                new += 1
            if new == 0:
                if off == 0 and not found:
                    from . import extra
                    extra._empty("no JobDetail links on the search page", page)
                break
            off += step
            time.sleep(0.3)
    return list(found.values())


_AV_POSTED = re.compile(r"(?i)\b(?:date\s+posted|posted\s+date|posting\s+date|posted\s+on|posted\s+since|posted)\s*:?\s*(?:\|\s*)*([^|]{4,30})")


def _av_posted(fragment: str) -> str:
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " | ", fragment))
    m = _AV_POSTED.search(text)
    return m.group(1).strip(" |") if m else ""


def avature_detail(src, http, job: Job):
    page = request(http, "GET", job.url, headers={"Accept": "text/html"}).text
    if not job.posted:
        m = re.search(r"<main.*?</main>", page, re.S | re.I)
        job.posted = _av_posted(m.group(0) if m else page)
    m = re.search(r"<main.*?</main>", page, re.S | re.I)
    job.description = html_to_text(m.group(0) if m else page)[:20000]
    # the job page's "Location(s)" list ("Raleigh - North Carolina - United States of America")
    # beats a search list that names only the city
    lm = re.search(r"(?i)>\s*location(?:\(s\)|s)?\s*:?\s*<", page)
    if lm:
        block = page[lm.end(): lm.end() + 2500]
        items = [re.sub(r"<[^>]+>|\s+", " ", html.unescape(x)).strip(" -•")
                 for x in re.findall(r"<li[^>]*>(.*?)</li>", block.split("</ul>")[0], re.S)] if "<li" in block[:600] else []
        items = [x for x in items if 3 <= len(x) <= 120]
        if not items:
            first = re.search(r"(?:<[^>]+>\s*)+([^<]{3,120})<", block)
            items = [first.group(1).strip(" -•")] if first else []
        if items and (not job.location or "," not in job.location or len(items) > 1):
            job.locations = items
            job.location = items[0]
    job.detail_loaded = True


# ---------------------------------------------------------------- iCIMS
def icims_list(src, http, search_terms):
    sub = src["subdomain"]
    link = re.compile(rf"""href=["'](https://{re.escape(sub)}\.icims\.com/jobs/(\d+)/[^"']*?/job[^"']*)["'][^>]*>(.*?)</a>""", re.S | re.I)
    found = {}
    for term in src.get("search", search_terms):
        for pr in range(src.get("max_pages", 10)):
            url = f"https://{sub}.icims.com/jobs/search?ss=1&searchKeyword={quote(term)}&in_iframe=1&pr={pr}"
            page = request(http, "GET", url, headers={"Accept": "text/html"}).text
            matches = list(link.finditer(page))
            new = 0
            for k, m in enumerate(matches):
                jid = m.group(2)
                text = re.sub(r"<[^>]+>|\s+", " ", m.group(3)).strip()
                if jid in found or not text:
                    continue
                chunk = page[m.end(): matches[k + 1].start() if k + 1 < len(matches) else m.end() + 2500][:2500]
                lm = re.search(r"\b((?:US|USA|CA|MX)-[A-Z]{2}-[^<\n|]{2,60})", chunk)
                found[jid] = Job(source=src["id"], company=src["company"], job_id=jid, title=text,
                                 url=f"https://{sub}.icims.com/jobs/{jid}/job",
                                 location=lm.group(1).strip() if lm else "")
                new += 1
            if new == 0:
                break
    return list(found.values())


def icims_detail(src, http, job: Job):
    page = request(http, "GET", job.url + "?in_iframe=1", headers={"Accept": "text/html"}).text
    m = re.search(r"""class=["'][^"']*iCIMS_JobContent.*""", page, re.S)
    job.description = html_to_text(m.group(0) if m else page)[:20000]
    if not job.location:
        lm = re.search(r"\b((?:US|USA)-[A-Z]{2}-[^<\n|]{2,60})", page)
        if lm:
            job.location = lm.group(1).strip()
    job.detail_loaded = True


# ---------------------------------------------------------------- ADP Workforce Now
_ADP = "https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions"


def adp_list(src, http, search_terms):
    cid = src["cid"]
    found, skip = {}, 0
    for _ in range(10):
        url = (f"{_ADP}?cid={cid}&timeStamp={int(time.time() * 1000)}&lang=en_US"
               f"&ccId=19000101_000001&locale=en_US&$top=100&$skip={skip}")
        data = request(http, "GET", url, headers={"Accept": "application/json"}).json()
        items = data.get("jobRequisitions") or []
        for r in items:
            jid = str(r.get("itemID") or "")
            if not jid or jid in found:
                continue
            locs, country = [], ""
            for l in r.get("requisitionLocations") or []:
                a = l.get("address") or {}
                parts = [a.get("cityName"), ((a.get("countrySubdivisionLevel1") or {}).get("codeValue")),
                         ((a.get("country") or {}).get("codeValue"))]
                country = country or ((a.get("country") or {}).get("codeValue") or "")
                locs.append(", ".join(p for p in parts if p) or ((l.get("nameCode") or {}).get("shortName") or ""))
            job = Job(source=src["id"], company=src["company"], job_id=jid,
                      title=(r.get("requisitionTitle") or "").strip(),
                      url=("https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html"
                           f"?cid={cid}&ccId=19000101_000001&jobId={jid}&lang=en_US"),
                      location=locs[0] if locs else "", locations=locs,
                      posted=(r.get("postDate") or "")[:10])
            if country:
                job.extra["country"] = country
            found[jid] = job
        skip += 100
        total = (data.get("meta") or {}).get("totalNumber") or 0
        if len(items) < 100 or skip >= total:
            break
    return list(found.values())


def adp_detail(src, http, job: Job):
    url = f"{_ADP}/{job.job_id}?cid={src['cid']}&lang=en_US&locale=en_US&ccId=19000101_000001"
    data = request(http, "GET", url, headers={"Accept": "application/json"}).json()
    job.description = html_to_text(data.get("requisitionDescription"))
    job.detail_loaded = True


# ---------------------------------------------------------------- Apple
def apple_list(src, http, search_terms):
    token = None
    for path in ("/api/v1/CSRFToken", "/api/csrfToken"):
        try:
            r = request(http, "GET", "https://jobs.apple.com" + path, headers={"Accept": "application/json"})
            token = r.headers.get("x-apple-csrf-token") or r.headers.get("X-Apple-CSRF-Token")
            if token:
                break
        except FetchError:
            continue
    headers = {"Content-Type": "application/json", "Accept": "application/json",
               "Origin": "https://jobs.apple.com", "Referer": "https://jobs.apple.com/en-us/search"}
    if token:
        headers["x-apple-csrf-token"] = token
    found = {}
    for q in src.get("queries", ["intern"]):
        for pg in range(1, src.get("max_pages", 10) + 1):
            body = {"query": q, "filters": {"locations": ["postLocation-USA"]}, "page": pg,
                    "locale": "en-us", "sort": "newest",
                    "format": {"longDate": "MMMM D, YYYY", "mediumDate": "MMM D, YYYY"}}
            data = None
            for path in ("/api/v1/search", "/api/role/search"):
                try:
                    data = request(http, "POST", "https://jobs.apple.com" + path, json=body, headers=headers).json()
                    break
                except (FetchError, ValueError):
                    continue
            if data is None:
                raise FetchError("jobs.apple.com search failed")
            res = data.get("res") or data
            items = res.get("searchResults") or []
            for it in items:
                pid = str(it.get("positionId") or it.get("id") or "")
                if not pid or pid in found:
                    continue
                locs = [l.get("name") or "" for l in it.get("locations") or []]
                job = Job(source=src["id"], company=src["company"], job_id=pid,
                          title=(it.get("postingTitle") or "").strip(),
                          url=f"https://jobs.apple.com/en-us/details/{pid}",
                          location=locs[0] if locs else "", locations=locs,
                          posted=it.get("postingDate") or it.get("postDateInGMT") or "",
                          description=it.get("jobSummary") or "", detail_loaded=True)
                job.extra["country"] = "United States"
                found[pid] = job
            if len(items) < 20:
                break
    return list(found.values())
