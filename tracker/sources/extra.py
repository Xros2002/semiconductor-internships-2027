"""Readers for the career-site systems added for the battery companies:
Workable, Rippling, UKG (UltiPro), Paylocity, Dayforce, Radancy TalentBrew,
The Talent Company portals (*.ttcportals.com), BrassRing, Cornerstone (csod),
DirectEmployers ".jobs" sites, Tesla, and a plain link-list reader for small
company-built job pages.

Every reader returns Job objects whose url is the posting's own page on the
company's site, so an alert always opens the exact posting."""
from __future__ import annotations

import html
import json
import re
import time
from urllib.parse import quote, urljoin

from ..models import Job
from ..net import FetchError, request
from ..textutil import html_to_text

JSON_H = {"Accept": "application/json, text/plain, */*"}
POST_H = {**JSON_H, "Content-Type": "application/json; charset=utf-8"}
HTML_H = {"Accept": "text/html,application/xhtml+xml"}
# check runs set this: a reader that finds no postings then says what it saw
STRICT = False
_GUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


def _clean(s) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).strip()


def _diag(page: str) -> str:
    t = re.search(r"<title[^>]*>(.*?)</title>", page or "", re.S | re.I)
    links = len(re.findall(r"<a\b", page or "", re.I))
    title = _clean(t.group(1))[:60] if t else ""
    return f"page '{title}', {len(page or '') // 1024} KB, {links} links"


def _empty(what: str, page: str = ""):
    if STRICT:
        raise FetchError(f"{what} ({_diag(page)})" if page else what)


def _jsonld(page: str) -> dict:
    """The schema.org JobPosting block many job pages carry."""
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page or "", re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except ValueError:
            continue
        for d in _walk(data):
            if str(d.get("@type")).lower() == "jobposting":
                return d
    return {}


def _ld_place(ld: dict) -> list:
    out = []
    locs = ld.get("jobLocation") or []
    for l in locs if isinstance(locs, list) else [locs]:
        a = (l or {}).get("address") or {} if isinstance(l, dict) else {}
        if isinstance(a, dict):
            c = a.get("addressCountry")
            c = c.get("name") if isinstance(c, dict) else c
            t = _join(a.get("addressLocality"), a.get("addressRegion"), c)
            if t and t not in out:
                out.append(t)
    return out


def _join(*parts) -> str:
    return ", ".join(str(p).strip() for p in parts if p and str(p).strip())


def _next_data(page: str) -> dict:
    m = re.search(r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    try:
        return json.loads(m.group(1)) if m else {}
    except ValueError:
        return {}


def _walk(obj):
    """Every dict inside a JSON value."""
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, dict):
            yield o
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)


def _page_text(page: str) -> str:
    m = re.search(r"<main\b.*?</main>", page, re.S | re.I)
    return html_to_text(m.group(0) if m else page)[:20000]


_POSTED_TXT = re.compile(
    r"(?i)\b(?:date\s+posted|posted\s+date|posting\s+date|posted\s+on|posted)\s*[:\-]?\s*"
    r"([A-Z][a-z]{2,8}\.?\s+\d{1,2},?\s+\d{4}|\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})")


def _posted_in(text: str) -> str:
    m = _POSTED_TXT.search(text or "")
    return m.group(1) if m else ""


def _single_country(codes) -> str:
    codes = {c for c in codes if c}
    return codes.pop() if len(codes) == 1 else ""


# ---------------------------------------------------------------- Workable
def _wk_job(src, acct, r):
    sc = str(r.get("shortcode") or "")
    locs, codes = [], []
    entries = [r.get("location")] if isinstance(r.get("location"), dict) else []
    entries += [l for l in r.get("locations") or [] if isinstance(l, dict)]
    for l in entries:
        t = _join(l.get("city"), l.get("region"), l.get("country"))
        if t and t not in locs:
            locs.append(t)
        codes.append(l.get("countryCode") or "")
    if not locs:
        t = _join(r.get("city"), r.get("state"), r.get("country"))
        if t:
            locs.append(t)
    remote = r.get("remote") or r.get("telecommuting")
    job = Job(source=src["id"], company=src["company"], job_id=sc, title=(r.get("title") or "").strip(),
              url=f"https://apply.workable.com/{acct}/j/{sc}/",
              location=locs[0] if locs else ("Remote" if remote else ""), locations=locs,
              posted=str(r.get("published") or r.get("published_on") or r.get("created_at") or "")[:10])
    c = _single_country(codes)
    if c:
        job.extra["country"] = c
    return job


def workable_list(src, http, search_terms):
    acct = src["account"]
    found = {}
    try:
        token = None
        for _ in range(src.get("max_pages", 10)):
            body = {"query": "", "location": [], "department": [], "worktype": [], "remote": []}
            if token:
                body["token"] = token
            data = request(http, "POST", f"https://apply.workable.com/api/v3/accounts/{acct}/jobs",
                           json=body, headers=POST_H).json()
            for r in data.get("results") or []:
                j = _wk_job(src, acct, r)
                if j.job_id:
                    found.setdefault(j.job_id, j)
            token = data.get("nextPage")
            if not token:
                break
    except (FetchError, ValueError):
        if found:
            return list(found.values())
        data = request(http, "GET", f"https://apply.workable.com/api/v1/widget/accounts/{acct}", headers=JSON_H).json()
        for r in data.get("jobs") or []:
            j = _wk_job(src, acct, r)
            if j.job_id:
                found.setdefault(j.job_id, j)
    return list(found.values())


def workable_detail(src, http, job: Job):
    d = request(http, "GET", f"https://apply.workable.com/api/v2/accounts/{src['account']}/jobs/{job.job_id}",
                headers=JSON_H).json()
    job.description = html_to_text(" ".join(str(d.get(k) or "") for k in ("description", "requirements", "benefits")))
    if not job.posted:
        job.posted = str(d.get("published") or "")[:10]
    job.detail_loaded = True


# ---------------------------------------------------------------- Rippling
_RP = "https://api.rippling.com/platform/api/ats/v1/board"


def _rp_locs(it) -> list:
    out = []
    one = it.get("workLocation")
    for l in ([one] if one else []) + list(it.get("workLocations") or it.get("locations") or []):
        t = (l.get("label") or l.get("name") or _join(l.get("city"), l.get("state"), l.get("country"))) \
            if isinstance(l, dict) else str(l)
        if t and t not in out:
            out.append(t)
    return out


def rippling_list(src, http, search_terms):
    board = src["board"]
    try:
        data = request(http, "GET", f"{_RP}/{board}/jobs", headers=JSON_H).json()
        items = data if isinstance(data, list) else (data.get("items") or data.get("jobs") or data.get("results") or [])
    except (FetchError, ValueError):
        # the board page carries the same list in its page data
        page = request(http, "GET", f"https://ats.rippling.com/{board}/jobs", headers=HTML_H).text
        items = [d for d in _walk(_next_data(page))
                 if (d.get("uuid") or d.get("id")) and d.get("name") and ("workLocation" in d or "locations" in d or "url" in d)]
    found = {}
    for it in items:
        uid = str(it.get("uuid") or it.get("id") or "")
        if not uid or uid in found:
            continue
        locs = _rp_locs(it)
        url = it.get("url") or f"https://ats.rippling.com/{board}/jobs/{uid}"
        found[uid] = Job(source=src["id"], company=src["company"], job_id=uid,
                         title=(it.get("name") or it.get("title") or "").strip(), url=url,
                         location=locs[0] if locs else "", locations=locs,
                         posted=str(it.get("createdOn") or it.get("created_at") or "")[:10])
    return list(found.values())


def rippling_detail(src, http, job: Job):
    try:
        d = request(http, "GET", f"{_RP}/{src['board']}/jobs/{job.job_id}", headers=JSON_H).json()
    except (FetchError, ValueError):
        job.description = _page_text(request(http, "GET", job.url, headers=HTML_H).text)
        job.detail_loaded = True
        return
    desc = d.get("description")
    if isinstance(desc, dict):
        desc = " ".join(str(v or "") for v in desc.values())
    job.description = html_to_text(desc)
    locs = _rp_locs(d)
    if locs:
        job.locations = locs
    if not job.posted:
        job.posted = str(d.get("createdOn") or d.get("created_at") or "")[:10]
    job.detail_loaded = True


# ---------------------------------------------------------------- UKG (UltiPro)
def _ukg_body(skip, top=50):
    return {
        "opportunitySearch": {
            "Top": top, "Skip": skip, "QueryString": "",
            "OrderBy": [{"Value": "postedDateDesc", "PropertyName": "PostedDate", "Ascending": False}],
            "Filters": [{"t": "TermsSearchFilterDto", "fieldName": n, "extra": None, "values": []} for n in (4, 5, 6)],
        },
        "matchCriteria": {"PreferredJobs": [], "Educations": [], "LicenseAndCertifications": [], "Skills": [],
                          "hasNoLicenses": False, "SkippedSkills": []},
    }


def _ukg_loc(l) -> tuple[str, str]:
    a = l.get("Address") or {}
    state = a.get("State") or {}
    country = a.get("Country") or {}
    t = _join(a.get("City"), state.get("Code") or state.get("Name"), country.get("Code") or country.get("Name"))
    return t or _clean(l.get("LocalizedDescription") or l.get("LocalizedName")), (country.get("Code") or "")


def ukg_list(src, http, search_terms):
    host, tenant = src.get("host", "recruiting2.ultipro.com"), src["tenant"]
    board = src.get("board")
    if not board:
        r = request(http, "GET", f"https://{host}/{tenant}/JobBoard/", headers=HTML_H)
        m = re.search(rf"/JobBoard/({_GUID})", f"{getattr(r, 'url', '')} {r.text}")
        if not m:
            raise FetchError("UKG: no job board id found on the tenant's page")
        board = m.group(1)
    base = f"https://{host}/{tenant}/JobBoard/{board}"
    headers = {**POST_H, "X-Requested-With": "XMLHttpRequest", "Referer": f"{base}/"}
    try:
        page = request(http, "GET", f"{base}/?q=&o=postedDateDesc", headers=HTML_H).text
        tok = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', page)
        if tok:
            headers["X-RequestVerificationToken"] = tok.group(1)
    except FetchError:
        pass
    found, skip = {}, 0
    for _ in range(src.get("max_pages", 10)):
        data = request(http, "POST", f"{base}/JobBoardView/LoadSearchResults", json=_ukg_body(skip), headers=headers).json()
        opps = data.get("opportunities") or data.get("Opportunities") or []
        for o in opps:
            oid = str(o.get("Id") or "")
            if not oid or oid in found:
                continue
            pairs = [_ukg_loc(l) for l in o.get("Locations") or []]
            locs = [p[0] for p in pairs if p[0]]
            job = Job(source=src["id"], company=src["company"], job_id=oid, title=(o.get("Title") or "").strip(),
                      url=f"{base}/OpportunityDetail?opportunityId={oid}",
                      location=locs[0] if locs else "", locations=locs,
                      posted=str(o.get("PostedDate") or "")[:10])
            c = _single_country(p[1] for p in pairs)
            if c:
                job.extra["country"] = "US" if c.upper() in ("USA", "US") else c
            if o.get("BriefDescription"):
                job.extra["brief"] = o["BriefDescription"]
            found[oid] = job
        skip += len(opps)
        if not opps or skip >= int(data.get("totalCount") or data.get("TotalCount") or 0):
            break
    return list(found.values())


def ukg_detail(src, http, job: Job):
    page = request(http, "GET", job.url, headers=HTML_H).text
    desc = ""
    m = re.search(r'"Description"\s*:\s*("(?:[^"\\]|\\.)*")', page)
    if m:
        try:
            desc = json.loads(m.group(1))
        except ValueError:
            desc = ""
    job.description = html_to_text(desc) or html_to_text(job.extra.get("brief")) or _page_text(page)
    job.detail_loaded = True


# ---------------------------------------------------------------- Paylocity
_PL = "https://recruiting.paylocity.com"


def _pl_guid(src, http) -> str:
    if src.get("guid"):
        return src["guid"]
    seen = ""
    for jid in src.get("seed_jobs") or []:
        try:
            page = request(http, "GET", f"{_PL}/Recruiting/Jobs/Details/{jid}", headers=HTML_H).text
        except FetchError:
            continue
        seen = seen or f"job {jid}: {_diag(page)}; {len(re.findall(_GUID, page))} ids on it"
        m = re.search(rf"/Recruiting/Jobs/(?:All|List)/({_GUID})", page, re.I) or \
            re.search(rf'"(?:CompanyGuid|companyGuid|ModuleId)"\s*:\s*"({_GUID})"', page)
        if m:
            return m.group(1)
    raise FetchError("Paylocity: the company's job-board id wasn't found (add guid or a current job to seed_jobs)"
                     + (f" [{seen}]" if seen else ""))


def paylocity_list(src, http, search_terms):
    guid = _pl_guid(src, http)
    items, loaded = None, False
    try:
        data = request(http, "GET", f"{_PL}/recruiting/v2/api/feed/jobs/{guid}", headers=JSON_H).json()
        items = data.get("jobs") if isinstance(data, dict) else data
        loaded = True
    except (FetchError, ValueError):
        items = None
    if not isinstance(items, list) or not items:
        page = request(http, "GET", f"{_PL}/recruiting/jobs/All/{guid}", headers=HTML_H).text
        m = re.search(r"window\.pageData\s*=\s*", page)
        data = {}
        if m:
            try:
                data = json.JSONDecoder().raw_decode(page[m.end():])[0]
            except ValueError:
                data = {}
        items, loaded = data.get("Jobs") or [], False
        if not items:
            _empty(f"Paylocity {guid[:8]}…: no jobs in its list page", page)
    found = {}
    for it in items:
        g = lambda *ks: next((it.get(k) for k in ks if it.get(k) not in (None, "")), "")  # noqa: E731
        jid = str(g("jobId", "JobId"))
        if not jid or jid in found:
            continue
        jl = g("jobLocation", "JobLocation") or {}
        gl = lambda *ks: next((jl.get(k) for k in ks if jl.get(k)), "")  # noqa: E731
        loc = _join(gl("city", "City"), gl("state", "State"), gl("country", "Country")) or \
            gl("locationDisplayName", "LocationDisplayName") or g("LocationName", "locationName")
        job = Job(source=src["id"], company=src["company"], job_id=jid, title=str(g("title", "JobTitle")).strip(),
                  url=f"{_PL}/Recruiting/Jobs/Details/{jid}", location=loc, locations=[loc] if loc else [],
                  posted=str(g("publishedDate", "PublishedDate"))[:10])
        if loaded and g("description", "Description"):
            job.description = html_to_text(g("description", "Description"))
            job.detail_loaded = True
        found[jid] = job
    return list(found.values())


def paylocity_detail(src, http, job: Job):
    page = request(http, "GET", job.url, headers=HTML_H).text
    m = re.search(r'class="[^"]*job-preview-details[^"]*".*', page, re.S)
    job.description = html_to_text(m.group(0))[:20000] if m else _page_text(page)
    job.detail_loaded = True


# ---------------------------------------------------------------- Dayforce
def dayforce_list(src, http, search_terms):
    ns, board = src["namespace"], src.get("board", "CANDIDATEPORTAL")
    found, start, err = {}, 0, None
    try:
        # the board fetches a CSRF token first and sends it with every search
        tok = request(http, "GET", "https://jobs.dayforcehcm.com/api/auth/csrf", headers=JSON_H).json().get("csrfToken")
        for _ in range(src.get("max_pages", 20)):
            body = {"clientNamespace": ns, "jobBoardCode": board, "cultureCode": "en-US",
                    "distanceUnit": 0, "paginationStart": start}
            data = request(http, "POST", f"https://jobs.dayforcehcm.com/api/geo/{ns}/jobposting/search",
                           json=body, headers={**POST_H, "Origin": "https://jobs.dayforcehcm.com",
                                               "X-CSRF-Token": tok or ""}).json()
            posts = data.get("jobPostings") or []
            for p in posts:
                pid = str(p.get("jobPostingId") or "")
                if not pid or pid in found:
                    continue
                locs, codes = [], []
                for l in p.get("postingLocations") or []:
                    t = _join(l.get("cityName"), l.get("stateCode"), l.get("isoCountryCode")) or l.get("formattedAddress") or ""
                    if t and t not in locs:
                        locs.append(t)
                    codes.append(l.get("isoCountryCode") or "")
                job = Job(source=src["id"], company=src["company"], job_id=pid,
                          title=(p.get("jobTitle") or "").strip(),
                          url=f"https://jobs.dayforcehcm.com/en-US/{ns}/{board}/jobs/{pid}",
                          location=locs[0] if locs else "", locations=locs,
                          posted=str(p.get("postingStartTimestampUTC") or p.get("postingStartDate") or "")[:10])
                c = _single_country(codes)
                if c:
                    job.extra["country"] = c
                found[pid] = job
            start += len(posts)
            if not posts or start >= int(data.get("maxCount") or data.get("count") or 0):
                break
    except (FetchError, ValueError) as e:
        err = e
    if found or not src.get("portal_host"):
        if not found and err:
            raise FetchError(str(err))
        return list(found.values())
    first = f"new site: {str(err)[:90]}" if err else "new site: no postings"
    # the older CandidatePortal pages
    host = src["portal_host"]
    link = re.compile(rf'href="(/CandidatePortal/[^"]*/{re.escape(ns)}/Posting/View/(\d+))"[^>]*>(.*?)</a>', re.S | re.I)
    for pg in range(1, src.get("max_pages", 10) + 1):
        try:
            page = request(http, "GET", f"https://{host}/CandidatePortal/en-US/{ns}/Search?page={pg}", headers=HTML_H).text
        except FetchError as e:
            if found:
                break
            raise FetchError(f"{first}; old portal: {str(e)[:90]}")
        new = 0
        ms = list(link.finditer(page))
        for k, m in enumerate(ms):
            pid, title = m.group(2), _clean(m.group(3))
            if pid in found or not title:
                continue
            chunk = _clean(page[m.end(): ms[k + 1].start() if k + 1 < len(ms) else m.end() + 1500][:1500])
            lm = re.search(r"([A-Z][A-Za-z .'-]+, [A-Z]{2}(?: \d{5})?, (?:USA|United States))", chunk)
            found[pid] = Job(source=src["id"], company=src["company"], job_id=pid, title=title,
                             url=urljoin(f"https://{host}", m.group(1)), location=lm.group(1) if lm else "",
                             posted=_posted_in(chunk))
            new += 1
        if not new:
            break
    return list(found.values())


def dayforce_detail(src, http, job: Job):
    page = request(http, "GET", job.url, headers=HTML_H).text
    nd = _next_data(page)
    desc = next((d.get("jobPostingContent") or d.get("jobDescription") for d in _walk(nd)
                 if d.get("jobPostingContent") or d.get("jobDescription")), "")
    if isinstance(desc, dict):
        desc = " ".join(str(v or "") for v in desc.values())
    job.description = html_to_text(desc) if desc else _page_text(page)
    job.posted = job.posted or _posted_in(job.description)
    job.detail_loaded = True


# ---------------------------------------------------------------- Radancy TalentBrew
_TB_A = re.compile(r"""<a\b[^>]*href=["']((?:https?://[^"'/]+)?/[^"']*?job/[^"']+?/(\d+)/(\d+))["'][^>]*>(.*?)</a>""",
                   re.S | re.I)


def _tb_parse(frag, src, base, found) -> int:
    new = 0
    ms = list(_TB_A.finditer(frag))
    for k, m in enumerate(ms):
        jid = m.group(3)
        if jid in found:
            continue
        inner = m.group(4)
        hm = re.search(r"<h[1-4][^>]*>(.*?)</h[1-4]>", inner, re.S)
        title = _clean(hm.group(1) if hm else inner)
        if not title or title.lower() in ("apply", "apply now", "learn more", "view job", "read more"):
            continue
        nxt = next((x.start() for x in ms[k + 1:] if x.group(3) != jid), m.end() + 2000)
        chunk = frag[m.start(): nxt][:4000]
        lm = re.search(r"""class=["'][^"']*location[^"']*["'][^>]*>(.*?)</""", chunk, re.S | re.I)
        dm = re.search(r"""class=["'][^"']*date[^"']*["'][^>]*>(.*?)</""", chunk, re.S | re.I)
        found[jid] = Job(source=src["id"], company=src["company"], job_id=jid, title=title,
                         url=urljoin(base, m.group(1)), location=_clean(lm.group(1)) if lm else "",
                         posted=re.sub(r"(?i)^date\s+posted\s*:?\s*", "", _clean(dm.group(1))) if dm else "")
        new += 1
    return new


def talentbrew_list(src, http, search_terms):
    host, prefix = src["host"], src.get("prefix", "").rstrip("/")
    base = f"https://{host}"
    found = {}
    for term in src.get("search", search_terms):
        for pg in range(1, src.get("max_pages", 5) + 1):
            url = (f"{base}{prefix}/search-jobs/results?ActiveFacetID=0&CurrentPage={pg}&RecordsPerPage=100"
                   f"&Distance=50&RadiusUnitType=0&Keywords={quote(term)}&Location=&ShowRadius=False&IsPagination=False"
                   "&CustomFacetName=&FacetTerm=&FacetType=0&SearchResultsModuleName=Search+Results"
                   "&SearchFiltersModuleName=Search+Filters&SortCriteria=0&SortDirection=0&SearchType=5")
            try:
                d = request(http, "GET", url, headers={"Accept": "application/json, text/javascript, */*; q=0.01",
                                                       "X-Requested-With": "XMLHttpRequest"}).json()
                frag = (d.get("results") or "") if isinstance(d, dict) else ""
            except (FetchError, ValueError):
                if pg > 1:
                    break
                frag = request(http, "GET", f"{base}{prefix}/search-jobs/{quote(term)}", headers=HTML_H).text
            if _tb_parse(frag, src, base, found) == 0:
                if pg == 1 and not found:
                    _empty("no job links in the search results", frag)
                break
            time.sleep(0.3)
    return list(found.values())


def talentbrew_detail(src, http, job: Job):
    page = request(http, "GET", job.url, headers=HTML_H).text
    m = re.search(r"""class=["'][^"']*(?:ats-description|job-description)[^"']*["'].*""", page, re.S | re.I)
    job.description = html_to_text(m.group(0))[:20000] if m else _page_text(page)
    ld = _jsonld(page)
    if _ld_place(ld):
        job.locations = _ld_place(ld)
        job.location = job.location or job.locations[0]
    if not job.posted and ld.get("datePosted"):
        job.posted = str(ld["datePosted"])[:10]
    if not job.posted:
        dm = re.search(r"""class=["'][^"']*date[^"']*["'][^>]*>(.*?)</""", page, re.S | re.I)
        job.posted = re.sub(r"(?i)^date\s+posted\s*:?\s*", "", _clean(dm.group(1))) if dm else _posted_in(job.description)
    job.detail_loaded = True


# ---------------------------------------------------------------- The Talent Company portals (*.ttcportals.com)
def ttc_list(src, http, search_terms):
    host = src["host"]
    base = f"https://{host}"
    link = re.compile(rf"""<a\b[^>]*href=["']((?:https?://{re.escape(host)})?/jobs/(\d+)-[^"'?#]*)["'][^>]*>(.*?)</a>""",
                      re.S | re.I)
    paths = src.get("paths") or ["/search/jobs?q={q}&page={p}", "/jobs/search?q={q}&page={p}",
                                 "/jobs?q={q}&page={p}", "/jobs?page={p}"]
    found, notes, worked = {}, [], None
    for term in src.get("search", search_terms):
        for path in ([worked] if worked else paths):
            got = 0
            try:
                for pg in range(1, src.get("max_pages", 15) + 1):
                    page = request(http, "GET", base + path.format(q=quote(term), p=pg), headers=HTML_H).text
                    new = 0
                    ms = list(link.finditer(page))
                    for k, m in enumerate(ms):
                        jid, title = m.group(2), _clean(m.group(3))
                        if jid in found or not title or title.lower() in ("apply", "apply now", "view job", "learn more"):
                            continue
                        chunk = _clean(page[m.end(): ms[k + 1].start() if k + 1 < len(ms) else m.end() + 1500][:1500])
                        lm = re.search(r"\b((?:USA|United States)[^|]{0,60}|[A-Z][A-Za-z .'-]+, [A-Z]{2}\b(?:, (?:USA|US|United States))?)", chunk)
                        found[jid] = Job(source=src["id"], company=src["company"], job_id=jid, title=title,
                                         url=urljoin(base, m.group(1)), location=lm.group(1).strip() if lm else "",
                                         posted=_posted_in(chunk))
                        new += 1
                    got += new
                    if not new:
                        if pg == 1:
                            notes.append(f"{path.split('?')[0]}: no job links ({_diag(page)})")
                        break
            except FetchError as e:
                notes.append(f"{path.split('?')[0]}: {str(e)[:40]}")
                continue
            if got:
                worked = path
                break
    if not found and (STRICT or not any("no job links" in n for n in notes)):
        raise FetchError("; ".join(notes[:4]) or "no postings")
    return list(found.values())


def ttc_detail(src, http, job: Job):
    page = request(http, "GET", job.url, headers=HTML_H).text
    text = _page_text(page)
    job.description = text
    job.posted = job.posted or _posted_in(text)
    if not job.location:
        lm = re.search(r"(?i)\blocation\s*:?\s*\n?\s*([^\n]{3,90})", text)
        if lm:
            job.location = lm.group(1).strip()
    job.detail_loaded = True


# ---------------------------------------------------------------- BrassRing (Kenexa)
_BR = "https://sjobs.brassring.com/TGnewUI/Search"


def brassring_list(src, http, search_terms):
    """BrassRing's search, made the way its own page makes it: the page's form token goes in
    an RFT header and its session value in the body; page 1 is MatchedJobs, later pages
    ProcessSortAndShowMoreJobs. The session's cookies from loading the page are needed."""
    p, s = str(src["partnerid"]), str(src["siteid"])
    home_url = f"{_BR}/Home/Home?partnerid={p}&siteid={s}"
    home = request(http, "GET", home_url, headers=HTML_H).text
    rft = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', home) or \
        re.search(r'value="([^"]+)"[^>]*name="__RequestVerificationToken"', home)
    enc = re.search(r'id="CookieValue"[^>]*value="([^"]*)"', home) or re.search(r'value="([^"]*)"[^>]*id="CookieValue"', home)
    if not rft or not enc:
        raise FetchError(f"BrassRing: the search page's token or session value is missing ({_diag(home)})")
    headers = {"Content-Type": "application/json", "Accept": "*/*", "X-Requested-With": "XMLHttpRequest",
               "RFT": html.unescape(rft.group(1)), "Origin": "https://sjobs.brassring.com", "Referer": home_url}
    fields = src.get("solr_fields", "JobTitle,FORMTEXT8,FORMTEXT9,FORMTEXT19")
    loc_q = [q.lower() for q in src.get("location_fields", ["formtext8", "formtext9"])]
    session = html.unescape(enc.group(1))
    found = {}
    for term in src.get("search", search_terms):
        for pg in range(1, src.get("max_pages", 8) + 1):
            if pg == 1:
                path, body = "MatchedJobs", {
                    "PartnerId": p, "SiteId": s, "Keyword": term, "Location": "", "KeywordCustomSolrFields": fields,
                    "FacetFilterFields": None, "TurnOffHttps": False, "Latitude": 0, "Longitude": 0,
                    "PowerSearchOptions": {"PowerSearchOption": []}, "encryptedsessionvalue": session}
            else:
                path, body = "ProcessSortAndShowMoreJobs", {
                    "partnerId": p, "siteId": s, "keyword": term, "location": "", "keywordCustomSolrFields": fields,
                    "linkId": "", "Latitude": 0, "Longitude": 0, "facetfilterfields": {"Facet": []},
                    "powersearchoptions": {"PowerSearchOption": []}, "SortType": "LastUpdated", "pageNumber": pg,
                    "encryptedSessionValue": session}
            try:
                data = request(http, "POST", f"https://sjobs.brassring.com/TgNewUI/Search/Ajax/{path}",
                               json=body, headers=headers).json()
            except (FetchError, ValueError) as e:
                if found:
                    break
                raise FetchError(f"BrassRing {path}: {str(e)[:90]}")
            jobs = (data.get("Jobs") or {}).get("Job") or []
            for j in jobs:
                q = {str(x.get("QuestionName") or "").lower(): x.get("Value") for x in j.get("Questions") or []}
                jm = re.search(r"jobid=(\d+)", j.get("Link") or "", re.I)
                jid = jm.group(1) if jm else str(q.get("reqid") or "")
                if not jid or jid in found:
                    continue
                loc = _join(*[_clean(q.get(k)) for k in loc_q])
                job = Job(source=src["id"], company=src["company"], job_id=jid, title=_clean(q.get("jobtitle")),
                          url=f"{_BR}/home/HomeWithPreLoad?partnerid={p}&siteid={s}&PageType=JobDetails&jobid={jid}",
                          location=loc, locations=[loc] if loc else [], posted=str(q.get("lastupdated") or ""))
                if q.get("jobdescription"):
                    job.description = html_to_text(q["jobdescription"])
                    job.detail_loaded = True
                found[jid] = job
            total = int(data.get("JobsCount") or 0)
            if len(jobs) < 50 or pg * 50 >= total:
                break
            time.sleep(0.3)
    return list(found.values())


# ---------------------------------------------------------------- Cornerstone (csod.com)
def _csod_reqs(http, api, headers, site, page_no):
    body = {"careerSiteId": site, "careerSitePageId": site, "pageNumber": page_no, "pageSize": 100,
            "cultureId": 1, "searchText": "", "cultureName": "en-US", "states": [], "countryCodes": [],
            "cities": [], "placeID": "", "radius": None, "postingsWithinDays": None,
            "customFieldCheckboxKeys": [], "customFieldDropdowns": [], "customFieldRadios": []}
    d = request(http, "POST", api, json=body, headers=headers).json().get("data") or {}
    return d.get("requisitions") or [], int(d.get("totalCount") or 0)


def csod_list(src, http, search_terms):
    tenant = src["tenant"]
    host = src.get("host", f"{tenant}.csod.com")
    tried = []
    for site in ([int(src["site_id"])] if src.get("site_id") else [1, 2, 3, 4, 5, 6]):
        try:
            home = request(http, "GET", f"https://{host}/ux/ats/careersite/{site}/home?c={tenant}", headers=HTML_H).text
        except FetchError:
            tried.append(f"{site}: no page")
            continue
        tok = re.search(r'"token"\s*:\s*"([^"]+)"', home)
        cloud = re.search(r'"cloud"\s*:\s*"(https://[^"]+)"', home)
        if not tok:
            tried.append(f"{site}: no token")
            continue
        api = (cloud.group(1).rstrip("/") if cloud else "https://us.api.csod.com") + "/rec-job-search/external/jobs"
        headers = {**POST_H, "Authorization": f"Bearer {tok.group(1)}", "Origin": f"https://{host}"}
        reqs, total = _csod_reqs(http, api, headers, site, 1)
        if not reqs:
            tried.append(f"{site}: 0")
            continue
        found = {}
        page_no = 1
        while True:
            for r in reqs:
                rid = str(r.get("requisitionId") or "")
                if not rid or rid in found:
                    continue
                locs, codes = [], []
                for l in r.get("locations") or []:
                    t = _join(l.get("city"), l.get("state"), l.get("country"))
                    if t and t not in locs:
                        locs.append(t)
                    codes.append(l.get("country") or "")
                job = Job(source=src["id"], company=src["company"], job_id=rid,
                          title=_clean(r.get("displayJobTitle") or r.get("jobTitle")),
                          url=f"https://{host}/ux/ats/careersite/{site}/home/requisition/{rid}?c={tenant}",
                          location=locs[0] if locs else "", locations=locs,
                          posted=str(r.get("postingEffectiveDate") or "")[:10])
                c = _single_country(codes)
                if c and len(c) <= 3:
                    job.extra["country"] = c
                found[rid] = job
            page_no += 1
            if len(found) >= total or page_no > src.get("max_pages", 10):
                break
            reqs, _ = _csod_reqs(http, api, headers, site, page_no)
            if not reqs:
                break
        return list(found.values())
    _empty("Cornerstone: no postings on career sites " + ", ".join(tried))
    return []


# ---------------------------------------------------------------- DirectEmployers ".jobs" sites
_DE_A = re.compile(r"""<a\b[^>]*href=["']((?:https?://[^"'/]+)?/([a-z0-9-]+)/[a-z0-9-]+/([0-9A-F]{32})/job/?)["'][^>]*>(.*?)</a>""",
                   re.S | re.I)


def _de_place(slug: str) -> str:
    parts = slug.split("-")
    if len(parts) >= 2 and len(parts[-1]) == 2:
        return f"{' '.join(parts[:-1]).title()}, {parts[-1].upper()}"
    return slug.replace("-", " ").title()


def _de_slug(t: str) -> str:
    return re.sub(r"\s+", "-", re.sub(r"[^a-z0-9\s-]", "", (t or "").lower()).strip())


def dejobs_list(src, http, search_terms):
    """DirectEmployers ".jobs" sites load their list from /api/v1/solr/search (15 a page);
    sorted by date, each job has its title, place, date and full description."""
    host = src["host"]
    base = f"https://{host}"
    found = {}
    for term in src.get("search", search_terms):
        for pg in range(1, src.get("max_pages", 8) + 1):
            data = request(http, "GET", f"{base}/api/v1/solr/search?q={quote(term)}&page={pg}&num_items=15&sort=date",
                           headers=JSON_H).json()
            jobs = data.get("jobs") or []
            for x in jobs:
                guid = str(x.get("guid") or "").upper()
                if not re.fullmatch(r"[0-9A-F]{32}", guid) or guid in found:
                    continue
                loc = x.get("location_exact") or _join(x.get("city_exact"), x.get("state_short_exact"))
                job = Job(source=src["id"], company=src["company"], job_id=guid, title=(x.get("title_exact") or "").strip(),
                          url=f"{base}/{_de_slug(loc)}/{x.get('title_slug') or _de_slug(x.get('title_exact'))}/{guid}/job/",
                          location=loc, locations=[loc] if loc else [], posted=str(x.get("date_new") or "")[:10])
                if x.get("country_short_exact"):
                    job.extra["country"] = "US" if x["country_short_exact"] in ("USA", "US") else x["country_short_exact"]
                if x.get("description"):
                    job.description = html_to_text(x["description"])
                    job.detail_loaded = True
                found[guid] = job
            if not (data.get("pagination") or {}).get("has_more_pages") or not jobs:
                break
            time.sleep(0.3)
    return list(found.values())


def dejobs_detail(src, http, job: Job):
    page = request(http, "GET", job.url, headers=HTML_H).text
    job.description = _page_text(page)
    job.detail_loaded = True


# ---------------------------------------------------------------- Tesla
def tesla_list(src, http, search_terms):
    data = request(http, "GET", "https://www.tesla.com/cua-api/apps/careers/state",
                   headers={**JSON_H, "Referer": "https://www.tesla.com/careers/search/"}).json()
    lookup = data.get("lookup") or {}
    places = lookup.get("locations") or {}
    found = {}
    for it in data.get("listings") or []:
        jid, title = str(it.get("id") or ""), (it.get("t") or "").strip()
        if not jid or not title or jid in found:
            continue
        loc = places.get(str(it.get("l"))) or ""
        loc = loc if isinstance(loc, str) else (loc.get("name") or "")
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        found[jid] = Job(source=src["id"], company=src["company"], job_id=jid, title=title,
                         url=f"https://www.tesla.com/careers/search/job/{slug}-{jid}", location=loc)
    return list(found.values())


def tesla_detail(src, http, job: Job):
    d = request(http, "GET", f"https://www.tesla.com/cua-api/careers/job/{job.job_id}", headers=JSON_H).json()
    job.description = html_to_text(" ".join(str(d.get(k) or "") for k in ("jobDescription", "jobResponsibilities",
                                                                          "jobRequirements")))
    job.locations = [x for x in [d.get("location")] if x] or job.locations
    job.detail_loaded = True


# ---------------------------------------------------------------- plain link lists
def links_list(src, http, search_terms):
    """A company-built job page that lists postings as links: `pattern` is a
    regular expression matching each posting's address (group 1 = its id)."""
    pat = re.compile(src["pattern"])
    found, notes = {}, []
    for url in src.get("urls") or [src["url"]]:
        try:
            page = request(http, "GET", url, headers=HTML_H).text
        except FetchError as e:
            notes.append(str(e)[:80])
            continue
        before = len(found)
        for m in re.finditer(r"""<a\b[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""", page, re.S | re.I):
            href = urljoin(url, html.unescape(m.group(1)))
            pm = pat.search(href)
            title = _clean(m.group(2))
            if not pm or not title or len(title) < 4 or title.lower() in ("apply", "apply now", "learn more", "view job",
                                                                          "read more", "view details", "details"):
                continue
            jid = next((g for g in pm.groups() if g), href)
            if jid not in found:
                found[jid] = Job(source=src["id"], company=src["company"], job_id=jid, title=title, url=href,
                                 location=src.get("location", ""))
        if len(found) == before:
            notes.append(f"{url}: no matching links ({_diag(page)})")
    if not found and notes and (STRICT or len(notes) == len(src.get("urls") or [1])):
        if STRICT or all("no matching" not in n for n in notes):
            raise FetchError("; ".join(notes)[:280])
    return list(found.values())


def links_detail(src, http, job: Job):
    page = request(http, "GET", job.url, headers=HTML_H).text
    job.description = _page_text(page)
    job.posted = job.posted or _posted_in(job.description)
    m = re.search(r'"datePosted"\s*:\s*"([^"]+)"', page)
    if m and not job.posted:
        job.posted = m.group(1)[:10]
    m = re.search(r'"addressLocality"\s*:\s*"([^"]+)"[^}]*?"addressRegion"\s*:\s*"([^"]+)"', page)
    if m:
        job.location = _join(m.group(1), m.group(2))
    job.detail_loaded = True
