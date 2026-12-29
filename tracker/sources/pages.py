"""HTML-rendered career sites (SAP SuccessFactors "RMK" sites such as
corningjobs.corning.com) and the community Simplify listings feed."""
from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import quote

from ..match import STATES
from ..models import Job
from ..net import FetchError, request
from ..textutil import html_to_text


# ---------------------------------------------------------------- SuccessFactors RMK
class _RmkRows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[dict] = []
        self.row: dict | None = None
        self.field: str | None = None
        self.field_tag: str | None = None
        self.buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        if tag == "tr" and "data-row" in cls:
            self.row = {}
        if self.row is None or self.field:
            return
        if tag == "a" and "jobTitle-link" in cls and "href" not in self.row:
            self.row["href"] = a.get("href") or ""
            self._start("title", tag)
        elif tag == "span" and "jobLocation" in cls and "location" not in self.row:
            self._start("location", tag)
        elif tag == "span" and "jobDate" in cls and "date" not in self.row:
            self._start("date", tag)

    def _start(self, field, tag):
        self.field, self.field_tag, self.buf = field, tag, []

    def handle_endtag(self, tag):
        if self.field and tag == self.field_tag:
            self.row[self.field] = re.sub(r"\s+", " ", "".join(self.buf)).strip()
            self.field = None
        if tag == "tr" and self.row is not None:
            if self.row.get("href"):
                self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.field:
            self.buf.append(data)


class _RmkDescription(HTMLParser):
    """Collects the inner HTML-ish text of the job description element."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.tag = None
        self.parts: list[str] = []
        self.done = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.done:
            return
        if self.depth == 0:
            cls = a.get("class") or ""
            if "jobdescription" in cls.lower() or a.get("itemprop") == "description":
                self.tag, self.depth = tag, 1
            return
        if tag == self.tag:
            self.depth += 1
        if tag in ("p", "div", "li", "br", "tr", "h1", "h2", "h3", "h4", "ul"):
            self.parts.append("\n- " if tag == "li" else "\n")

    def handle_endtag(self, tag):
        if self.depth and tag == self.tag:
            self.depth -= 1
            if self.depth == 0:
                self.done = True

    def handle_data(self, data):
        if self.depth and not self.done:
            self.parts.append(data)


def _rss_items(xml_text: str):
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml_text)
    for it in root.iter("item"):
        yield {c.tag.split("}")[-1]: (c.text or "") for c in it}


def successfactors_list(src, http, search_terms):
    """SAP SuccessFactors career sites.

    Newer sites answer a JSON search API (newest first, 10 per page). Older
    "RMK" sites don't (HTTP 401); for those, read the HTML search pages and add
    the RSS feed, which carries descriptions but stops at 20 items per query.
    """
    terms = src.get("search", search_terms)
    try:
        return _successfactors_api(src, http, terms)
    except FetchError as e:
        # Only an older site lacks the API (401/403/404/405). Any other failure
        # (timeout, 5xx, 429) fails this run: switching to the feed would give
        # every posting a different ID and the feed's refresh date.
        if not re.match(r"HTTP (401|403|404|405)\b", str(e)):
            raise
    found, html_failed = {}, None
    for term in terms:
        try:
            for j in _successfactors_html(src, http, term):
                found.setdefault(j.job_id, j)
        except FetchError as e:
            html_failed = e
        for j in _successfactors_rss(src, http, term):
            have = found.get(j.job_id)
            if have is None:
                found[j.job_id] = j
            elif j.description and not have.description:
                # keep the search page's posting date; take the feed's description
                have.description, have.detail_loaded = j.description, True
    if not found and html_failed:
        raise html_failed
    return list(found.values())


def _successfactors_api(src, http, terms):
    host = src["host"]
    hdr = {"Accept": "application/json", "Content-Type": "application/json"}

    def page(term, n):
        body = {"locale": "en_US", "pageNumber": n, "sortBy": "date", "keywords": term, "location": "",
                "facetFilters": {}, "brand": "", "skills": [], "categoryId": 0, "alertId": "", "rcmCandidateId": ""}
        return request(http, "POST", f"https://{host}/services/recruiting/v1/jobs", json=body,
                       headers=hdr, timeout=15, retries=1).json()

    found = {}
    for term in terms:
        first = page(term, 0)
        pages = [first]
        n_pages = min(-(-int(first.get("totalJobs") or 0) // 10), src.get("max_pages", 80))
        if n_pages > 1:
            with ThreadPoolExecutor(6) as ex:
                pages += list(ex.map(lambda n: page(term, n), range(1, n_pages)))
        for d in pages:
            for x in d.get("jobSearchResult") or []:
                r = x.get("response") or {}
                jid = str(r.get("id") or "")
                if not jid or jid in found:
                    continue
                loc = (r.get("jobLocationShort") or r.get("primLocation")
                       or [c.get("value", "") for c in r.get("jobLocationShortWithCoordinates") or [] if isinstance(c, dict)]
                       or "")
                if isinstance(loc, list):
                    loc = "; ".join(loc)
                loc = re.sub(r"\s+", " ", re.sub(r"<br\s*/?>", "; ", loc)).strip(" ;")
                slug = r.get("unifiedUrlTitle") or r.get("urlTitle") or "job"
                found[jid] = Job(
                    source=src["id"], company=src["company"], job_id=jid,
                    title=(r.get("unifiedStandardTitle") or "").strip(),
                    url=f"https://{host}/job/{slug}/{jid}-en_US/", location=loc,
                    posted=r.get("unifiedStandardStart") or "",
                )
    return list(found.values())


def _successfactors_rss(src, http, term):
    host = src["host"]
    rss = f"https://{host}/services/rss/job/?locale=en_US&keywords=({quote(term)})"
    try:
        items = list(_rss_items(request(http, "GET", rss, headers={"Accept": "application/rss+xml, text/xml"}, retries=1).text))
    except Exception:  # noqa: BLE001 - RSS is only a supplement
        return []
    # Some sites stamp every item with the day the feed was built rather than
    # the day the job was posted; such dates are dropped.
    days = {(it.get("pubDate") or "")[:16] for it in items}
    build_stamped = len(items) >= 5 and len(days) == 1
    out = []
    for it in items:
        link = (it.get("link") or "").strip()
        m = re.search(r"/(\d{5,})/?(?:\?|$)", link)
        jid = m.group(1) if m else link
        if not jid:
            continue
        title = (it.get("title") or "").strip()
        loc = ""
        tm = re.match(r"^(.*?)\s*\(([^()]*,[^()]*)\)\s*$", title)
        if tm:
            title, loc = tm.group(1).strip(), tm.group(2).strip()
        out.append(Job(
            source=src["id"], company=src["company"], job_id=jid, title=title,
            url=link, location=loc, posted="" if build_stamped else (it.get("pubDate") or "")[:16],
            description=html_to_text(it.get("description")), detail_loaded=bool(it.get("description")),
        ))
    return out


def _place_from_url(href: str) -> str:
    """Older SuccessFactors sites put "...-MI-48626/" (state, ZIP) in the job URL."""
    m = re.search(r"-([A-Z]{2})-(\d{5})/", href)
    return f"{m.group(1)}, {m.group(2)}, US" if m and m.group(1) in STATES else ""


def _successfactors_html(src, http, term):
    """Every page of an older site's search, newest first. The whole list is read
    (not just the newest pages) because these sites re-date old postings when
    they refresh them; a posting the tracker already knows is then not new."""
    host = src["host"]

    def page(start):
        url = (f"https://{host}/search/?q={quote(term)}&sortColumn=referencedate"
               f"&sortDirection=desc&startrow={start}")
        return request(http, "GET", url, headers={"Accept": "text/html"}).text

    first = page(0)
    p = _RmkRows()
    p.feed(first)
    pages = [p.rows]
    size = len(p.rows)
    m = re.search(r"Results\s*(?:<[^>]+>\s*)*\d+\s*[–-]\s*\d+\s*(?:<[^>]+>\s*)*of\s*(?:<[^>]+>\s*)*([\d,]+)", first)
    total = int(m.group(1).replace(",", "")) if m else size
    if size and total > size:
        starts = list(range(size, min(total, size * src.get("max_pages", 40)), size))
        # Newest pages first, four at a time. A slow site (Celestica can take two
        # minutes for its full list) stops after a 12-second budget: what's left are
        # older postings the tracker has already read on earlier runs.
        t0 = time.time()
        with ThreadPoolExecutor(4) as ex:
            for i in range(0, len(starts), 4):
                if time.time() - t0 > src.get("budget", 12):
                    break
                for html in ex.map(page, starts[i:i + 4]):
                    q = _RmkRows()
                    q.feed(html)
                    pages.append(q.rows)
    found = {}
    for rows in pages:
        for row in rows:
            href = row["href"]
            m = re.search(r"/(\d{5,})/?(?:\?|$)", href)
            jid = m.group(1) if m else href
            if jid in found:
                continue
            found[jid] = Job(
                source=src["id"],
                company=src["company"],
                job_id=jid,
                title=row.get("title", ""),
                url=href if href.startswith("http") else f"https://{host}{href}",
                location=row.get("location", "") or _place_from_url(href),
                posted=row.get("date", ""),
            )
    return list(found.values())


_PAGE_DATE = [
    re.compile(r'itemprop=["\']datePosted["\'][^>]*content=["\']([^"\']+)', re.I),
    re.compile(r'itemprop=["\']datePosted["\'][^>]*>\s*([^<]{6,40}?)\s*<', re.I),
    re.compile(r'"datePosted"\s*:\s*"([^"]+)"'),
    re.compile(r'data-careersite-propertyid=["\']date["\'][^>]*>\s*([^<]{6,40}?)\s*<', re.I),
    # "Posting Start Date: </span> <span ...>10/22/26 </span>"
    re.compile(r'(?:posting start date|posting date|date posted|posted date|posted on)\s*:?\s*(?:<[^>]+>\s*)*'
               r'([0-9A-Za-z][^<]{4,30}?)\s*<', re.I),
]


def page_posted_date(page: str) -> str:
    """The posting date a job page states, if it states one."""
    for rx in _PAGE_DATE:
        m = rx.search(page)
        if m:
            return m.group(1).strip()
    return ""


def successfactors_detail(src, http, job: Job):
    page = request(http, "GET", job.url, headers={"Accept": "text/html"}).text
    job.extra["posted_detail"] = page_posted_date(page)
    for blob in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            d = json.loads(blob)
        except ValueError:
            continue
        for item in d if isinstance(d, list) else [d]:
            if isinstance(item, dict) and item.get("@type") == "JobPosting" and item.get("description"):
                job.description = html_to_text(item["description"])
                job.detail_loaded = True
                return
    p = _RmkDescription()
    p.feed(page)
    text = "".join(p.parts)
    job.description = html_to_text(text) if "<" in text else re.sub(r"[ \t]+", " ", text).strip()
    if not job.description:  # fall back to the whole page
        job.description = html_to_text(page)[:20000]
    job.detail_loaded = True


# ---------------------------------------------------------------- Simplify community list
def simplify_list(src, http, search_terms):
    data = request(http, "GET", src["url"], timeout=60).json()
    cutoff = time.time() - src.get("max_age_days", 14) * 86400
    out = []
    for l in data:
        if not l.get("active", True) or l.get("is_visible") is False:
            continue
        if (l.get("date_posted") or 0) < cutoff:
            continue
        locs = list(l.get("locations") or [])
        job = Job(
            source=src["id"],
            company=l.get("company_name") or "",
            job_id=str(l.get("id")),
            title=(l.get("title") or "").strip(),
            url=l.get("url") or "",
            location="; ".join(locs[:3]),
            locations=locs,
            posted=time.strftime("%Y-%m-%d", time.gmtime(l.get("date_posted") or 0)),
            terms=list(l.get("terms") or []),
            detail_loaded=True,
        )
        job.extra["title_only"] = True
        if l.get("sponsorship"):
            job.extra["sponsorship"] = l["sponsorship"]
        out.append(job)
    return out


# ---------------------------------------------------------------- Jobright engineering list
# github.com/jobright-ai/2026-Engineer-Internship: a README table of the newest
# ~100 non-software engineering internships (mechanical, manufacturing, ...),
# refreshed about hourly. Rows: | **[Company](site)** | **[Title](jobright link)** |
# Location | Work model | Date posted |, with "↳" for the company above.
_JR_ROW = re.compile(r"^\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*$")
_JR_LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _jr_date(text, today):
    m = re.match(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})$", text.strip())
    if not m or m.group(1).lower() not in _MONTHS:
        return ""
    import datetime as _dt
    month, day = _MONTHS[m.group(1).lower()], int(m.group(2))
    year = today.year
    try:
        d = _dt.date(year, month, day)
        if d > today + _dt.timedelta(days=2):  # "Dec 30" read in early January
            d = _dt.date(year - 1, month, day)
    except ValueError:
        return ""
    return d.isoformat()


def jobright_list(src, http, search_terms, today=None):
    import datetime as _dt
    today = today or _dt.date.today()
    text = request(http, "GET", src["url"], timeout=60).text
    out, seen, company = [], set(), ("", "")
    for line in text.splitlines():
        m = _JR_ROW.match(line)
        if not m:
            continue
        co, title, loc, _model, posted = m.groups()
        if co.startswith("-") or co.strip("* ") == "Company":
            continue
        co = co.replace("*", "").strip()
        if co in ("↳", ""):
            name, site = company
        else:
            lm = _JR_LINK.search(co)
            name, site = (lm.group(1), lm.group(2)) if lm else (co, "")
            company = (name, site)
        tm = _JR_LINK.search(title.replace("*", ""))
        if not tm or not name:
            continue
        url = re.sub(r"\?.*$", "", tm.group(2))
        jid = url.rstrip("/").rsplit("/", 1)[-1]
        if jid in seen:
            continue
        seen.add(jid)
        # Jobright's own job pages need an account and sit behind a bot check, so the
        # email links to a web search for the posting, which finds the company's own page
        t = tm.group(1).strip()
        search = "https://www.google.com/search?q=" + quote(f'"{t}" {name.strip()} careers')
        job = Job(source=src["id"], company=name.strip(), job_id=jid, title=t, url=search,
                  location=loc.strip(), locations=[loc.strip()], posted=_jr_date(posted, today), detail_loaded=True)
        job.extra["title_only"] = True
        job.extra["company_site"] = site
        job.extra["list_url"] = url
        job.extra["feed_note"] = "found on Jobright's list – the link searches for it; apply on the company's own site"
        out.append(job)
    return out
