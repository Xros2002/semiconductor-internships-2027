"""One-off helper: find which applicant-tracking system each company uses.
Fetches the company's home and careers pages, follows career/jobs links one
level, greps for known ATS URLs, and probes common ATS slugs."""
from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")

PATTERNS = {
    "workday": r"https?://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)",
    "workdaysite": r"https?://(wd\d+)\.myworkdaysite\.com/(?:[a-z]{2}-[A-Z]{2}/)?recruiting/([a-z0-9_-]+)/([A-Za-z0-9_-]+)",
    "greenhouse": r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([A-Za-z0-9_-]+)",
    "greenhouse_embed": r"greenhouse\.io/embed/job_board(?:/js)?\?for=([A-Za-z0-9_-]+)",
    "lever": r"jobs\.lever\.co/([A-Za-z0-9_-]+)",
    "ashby": r"jobs\.ashbyhq\.com/([A-Za-z0-9_.-]+)",
    "smartrecruiters": r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)",
    "icims": r"https?://([a-z0-9-]+)\.icims\.com",
    "oracle": r"https?://([a-z0-9-]+\.fa\.[a-z0-9.]+\.oraclecloud\.com)/hcmUI/CandidateExperience/[a-z]{2}/sites/([A-Za-z0-9_]+)",
    "successfactors": r"(career\d*\.successfactors\.(?:com|eu))/[^\"'\s]*?company=([A-Za-z0-9_]+)",
    "eightfold": r"([a-z0-9-]+)\.eightfold\.ai",
    "phenom": r"(cdn\.phenompeople\.com|phenom-feeds|phApp\.ddo)",
    "avature": r"([a-z0-9-]+)\.avature\.net",
    "jobvite": r"jobs\.jobvite\.com/([a-z0-9-]+)",
    "ukg": r"recruiting\d*\.ultipro\.com/([A-Z0-9]+)/JobBoard/([a-f0-9-]{36})",
    "paylocity": r"recruiting\.paylocity\.com/[Rr]ecruiting/[Jj]obs/(?:All|List)/(\d+)",
    "adp": r"workforcenow\.adp\.com/[^\"'\s]*?cid=([a-f0-9-]{36})",
    "taleo": r"([a-z0-9-]+)\.taleo\.net/careersection/([a-z0-9_]+)",
    "brassring": r"brassring\.com/TGnewUI/Search/Home/Home\?partnerid=(\d+)&(?:amp;)?siteid=(\d+)",
    "bamboohr": r"([a-z0-9-]+)\.bamboohr\.com/(?:careers|jobs)",
    "dayforce": r"jobs\.dayforcehcm\.com/(?:[a-z]{2}-[A-Z]{2}/)?([a-z0-9-]+)/([A-Za-z0-9_-]+)",
    "workable": r"apply\.workable\.com/([a-z0-9-]+)",
    "rippling": r"ats\.rippling\.com/([a-z0-9-]+)",
    "jibe": r"(careers-home/jobs|jibecdn\.com|jibeapply)",
    "talentbrew": r"(tbcdn\.talentbrew\.com|radancy)",
    "sap_rmk": r"(rmkcdn\.successfactors\.com|jobs2web)",
    "teamtailor": r"([a-z0-9-]+)\.teamtailor\.com",
    "recruitee": r"([a-z0-9-]+)\.recruitee\.com",
    "personio": r"([a-z0-9-]+)\.jobs\.personio\.(?:de|com)",
}
LINK_RE = re.compile(r"""href=["']([^"'#]+)["']""", re.I)
CAREER_WORD = re.compile(r"career|jobs|join|work-with|work-at|opportunit|vacanc|employment", re.I)


def get(s, url, timeout=15):
    try:
        r = s.get(url, timeout=timeout, allow_redirects=True)
        return r.status_code, r.url, r.text[:600000]
    except Exception as e:  # noqa: BLE001
        return None, url, f"ERR {type(e).__name__}"


def scan_text(text):
    found = {}
    for name, pat in PATTERNS.items():
        for m in re.finditer(pat, text):
            g = "|".join(x for x in m.groups() if x)
            found.setdefault(f"{name}:{g}", 0)
            found[f"{name}:{g}"] += 1
    return found


def probe_slugs(s, slugs):
    hits = []
    for slug in slugs:
        checks = [
            ("greenhouse", f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", lambda j: len(j.get("jobs", []))),
            ("lever", f"https://api.lever.co/v0/postings/{slug}?mode=json", lambda j: len(j) if isinstance(j, list) else -1),
            ("ashby", f"https://api.ashbyhq.com/posting-api/job-board/{slug}", lambda j: len(j.get("jobs", []))),
            ("smartrecruiters", f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=1", lambda j: j.get("totalFound", 0)),
        ]
        for name, url, count in checks:
            try:
                r = s.get(url, timeout=12)
                if r.status_code == 200:
                    n = count(r.json())
                    if n and n > 0:
                        hits.append(f"{name}:{slug} ({n} jobs)")
            except Exception:  # noqa: BLE001
                pass
    return hits


def discover(item):
    name, domains, slugs = item["name"], item.get("domains", []), item.get("slugs", [])
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    pages, found = [], {}
    seeds = []
    for d in domains:
        seeds += [f"https://www.{d}/", f"https://careers.{d}/", f"https://jobs.{d}/", f"https://www.{d}/careers"]
    seeds += item.get("urls", [])
    seen = set()
    queue = list(seeds)
    level2 = []
    for url in queue:
        if url in seen:
            continue
        seen.add(url)
        code, final, text = get(s, url)
        pages.append(f"{code} {url} -> {final}")
        if code and code < 400:
            for k, v in scan_text(final + "\n" + text).items():
                found[k] = found.get(k, 0) + v
            host = urlparse(final).netloc
            for href in LINK_RE.findall(text):
                full = urljoin(final, href)
                if CAREER_WORD.search(full) and full not in seen and len(level2) < 8:
                    if urlparse(full).scheme.startswith("http"):
                        level2.append(full)
    for url in level2:
        if url in seen:
            continue
        seen.add(url)
        code, final, text = get(s, url)
        pages.append(f"{code} {url} -> {final}")
        if code and code < 400:
            for k, v in scan_text(final + "\n" + text).items():
                found[k] = found.get(k, 0) + v
    hits = probe_slugs(s, slugs)
    ats = sorted(((k, v) for k, v in found.items() if not k.startswith(("phenom", "jibe", "talentbrew", "sap_rmk"))), key=lambda kv: -kv[1])
    markers = sorted(k for k in found if k.startswith(("phenom", "jibe", "talentbrew", "sap_rmk")))
    return {"name": name, "ats": ats[:8], "markers": markers, "slug_hits": hits,
            "pages": [p for p in pages if not p.startswith("None")][:12]}


def main(path):
    items = json.load(open(path))
    with ThreadPoolExecutor(16) as ex:
        for res in ex.map(discover, items):
            print("DISCOVER " + json.dumps(res), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
