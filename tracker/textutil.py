"""HTML-to-text and normalisation helpers (standard library only)."""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser

_BLOCK = {
    "p", "div", "br", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
    "tr", "table", "section", "article", "header", "footer",
}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in _BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK or tag == "li":
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(s: str | None) -> str:
    if not s:
        return ""
    # Greenhouse returns entity-escaped HTML ("&lt;p&gt;...")
    if "&lt;" in s and "<" not in s:
        s = html.unescape(s)
    p = _Text()
    p.feed(s)
    p.close()
    t = "".join(p.out).replace("\xa0", " ")
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


_CO_SUFFIX = re.compile(
    r"\b(inc|incorporated|corp|corporation|co|company|ltd|llc|plc|technologies|technology|"
    r"semiconductors?|holdings|group|the)\b"
)


def norm_company(name: str) -> str:
    n = name.lower().replace("&", " and ")
    n = re.sub(r"[^a-z0-9 ]+", " ", n)
    n = _CO_SUFFIX.sub(" ", n)
    return re.sub(r"\s+", " ", n).strip()


_TITLE_NOISE = re.compile(
    r"\b(summer|fall|autumn|winter|spring|20\d\d|internship|intern|co ?op|coop|program|"
    r"bachelor s|bachelors|master s|masters|bs|ms|phd|undergraduate|graduate)\b"
)


def norm_title(title: str) -> str:
    t = title.lower()
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = _TITLE_NOISE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def fingerprint(company: str, title: str) -> str:
    return f"{norm_company(company)}|{norm_title(title)}"


def dup_key(company: str, title: str, location: str) -> str:
    """Same role listed twice (e.g. a company's main board and its university
    board): same company, title and first location."""
    root = re.sub(r"\s*\([^)]*\)", "", company or "")
    return f"{norm_company(root)}|{norm_title(title)}|{re.sub(r'[^a-z]', '', (location or '').lower())[:24]}"


def slug(s: str, n: int = 110) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")[:n]
