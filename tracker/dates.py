"""Turns whatever a careers site says about when a job was posted into a date.

Sites report this in many ways: "Posted Today", "Posted 3 Days Ago",
"2026-11-10", "11/10/26", "Nov 10, 2026", "Tue, 10 Nov 2026", epoch numbers.
Relative phrases count back from the day the text was read.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def _month(word: str) -> int | None:
    return _MONTHS.get(word[:3].lower())


def _safe(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def posted_date(raw, seen: date) -> date | None:
    """The day a posting went up, or None when the text gives no date."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        raw = str(int(raw))
    s = str(raw).strip()
    if not s:
        return None
    low = s.lower()

    if re.fullmatch(r"\d{12,13}", s):
        return datetime.fromtimestamp(int(s) / 1000, timezone.utc).date()
    if re.fullmatch(r"\d{9,10}", s):
        return datetime.fromtimestamp(int(s), timezone.utc).date()

    if re.search(r"\b(today|just posted|just now)\b|\d+\+?\s*(minutes?|mins?|hours?|hrs?)\s+ago", low):
        return seen
    if "yesterday" in low:
        return seen - timedelta(days=1)
    m = re.search(r"(\d+)\+?\s*(day|week|month)s?\s+ago", low)
    if m:
        n = int(m.group(1)) * {"day": 1, "week": 7, "month": 30}[m.group(2)]
        return seen - timedelta(days=n)

    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return _safe(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})\b", s)
    if m:
        y = int(m.group(3))
        return _safe(y + 2000 if y < 100 else y, int(m.group(1)), int(m.group(2)))
    m = re.search(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", s)
    if m and _month(m.group(1)):
        return _safe(int(m.group(3)), _month(m.group(1)), int(m.group(2)))
    m = re.search(r"\b(\d{1,2})[\s-]+([A-Za-z]{3,9})\.?,?[\s-]+(\d{4})\b", s)
    if m and _month(m.group(2)):
        return _safe(int(m.group(3)), _month(m.group(2)), int(m.group(1)))
    return None


def age_label(d: date | None, today: date) -> str:
    """'Posted today', 'Posted yesterday', 'Posted 3 days ago (Nov 10)'."""
    if d is None:
        return "Posting date not shown by the site"
    n = (today - d).days
    if n <= 0:
        return "Posted today"
    if n == 1:
        return "Posted yesterday"
    return f"Posted {n} days ago ({d.strftime('%b')} {d.day})"
