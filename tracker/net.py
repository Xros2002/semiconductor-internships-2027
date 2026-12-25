"""HTTP session and a small retry helper."""
from __future__ import annotations

import time

import requests

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

RETRY_STATUS = {429, 500, 502, 503, 504}


class FetchError(Exception):
    pass


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": UA,
            "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
    )
    return s


def request(session, method: str, url: str, *, retries: int = 2, timeout: int = 25, **kw):
    """Send a request, retrying on network errors and 429/5xx. Raises FetchError."""
    last = None
    for attempt in range(retries + 1):
        try:
            # a short connect timeout: a site that drops connections fails in
            # seconds instead of tying up the run for minutes
            r = session.request(method, url, timeout=(6, timeout) if isinstance(timeout, (int, float)) else timeout, **kw)
        except requests.RequestException as e:  # network trouble
            last = f"{type(e).__name__}: {e}"
            if isinstance(e, (requests.ConnectTimeout, requests.ReadTimeout)) and attempt >= 1:
                break
        else:
            if r.status_code < 400:
                return r
            last = f"HTTP {r.status_code} from {url[:120]}"
            if r.status_code not in RETRY_STATUS:
                break
        if attempt < retries:
            wait = 2 * (attempt + 1)
            if last.startswith("HTTP 429"):
                # rate limited: wait as long as the site asks, within reason
                ra = (r.headers.get("Retry-After") or "").strip()
                wait = min(int(ra), 15) if ra.isdigit() else 5 * (attempt + 1)
            time.sleep(wait)
    raise FetchError(last or f"request failed: {url[:120]}")
