"""Data model shared by every source adapter."""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Job:
    source: str            # source id from config/sources.toml, e.g. "amat"
    company: str           # display name, e.g. "Applied Materials"
    job_id: str            # unique within the source
    title: str
    url: str
    location: str = ""     # location text as shown in the listing
    locations: list = field(default_factory=list)  # full list, once known
    posted: str = ""       # whatever the site reports ("Posted Today", "2026-11-10", ...)
    description: str = ""  # plain-text job description
    terms: list = field(default_factory=list)      # e.g. ["Summer 2027"] when the site says
    detail_loaded: bool = False                    # description/locations already complete
    extra: dict = field(default_factory=dict)

    # filled in by the matcher
    tier: str = ""
    score: float = 0.0
    keywords: list = field(default_factory=list)
    flags: list = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.source}:{self.job_id}"

    def all_locations(self) -> list:
        locs = [l for l in ([self.location] + list(self.locations)) if l]
        if len(locs) > 1:  # drop Workday's "2 Locations" placeholder once real ones are known
            locs = [l for l in locs if not re.fullmatch(r"\d+ Locations?", l.strip())] or locs
        out, seen = [], set()
        for l in locs:
            if l not in seen:
                seen.add(l)
                out.append(l)
        return out
