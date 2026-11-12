"""HTML-rendered career sites (SAP SuccessFactors "RMK" sites such as
corningjobs.corning.com) and the community Simplify listings feed."""
from __future__ import annotations

import re
import time
from html.parser import HTMLParser
from urllib.parse import quote

from ..models import Job
from ..net import request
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


def successfactors_list(src, http, search_terms):
    host = src["host"]
    found = {}
    for term in src.get("search", search_terms):
        start = 0
        for _ in range(src.get("max_pages", 4)):
            url = (
                f"https://{host}/search/?q={quote(term)}&sortColumn=referencedate"
                f"&sortDirection=desc&startrow={start}"
            )
            page = request(http, "GET", url, headers={"Accept": "text/html"}).text
            p = _RmkRows()
            p.feed(page)
            new = 0
            for row in p.rows:
                href = row["href"]
                m = re.search(r"/(\d{5,})/?(?:\?|$)", href)
                jid = m.group(1) if m else href
                if jid in found:
                    continue
                new += 1
                found[jid] = Job(
                    source=src["id"],
                    company=src["company"],
                    job_id=jid,
                    title=row.get("title", ""),
                    url=href if href.startswith("http") else f"https://{host}{href}",
                    location=row.get("location", ""),
                    posted=row.get("date", ""),
                )
            if new == 0 or len(p.rows) < 10:
                break
            start += len(p.rows)
            time.sleep(0.5)
    return list(found.values())


def successfactors_detail(src, http, job: Job):
    page = request(http, "GET", job.url, headers={"Accept": "text/html"}).text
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
