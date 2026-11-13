"""Public job-board APIs that return full descriptions in one call:
Greenhouse, Lever and Ashby."""
from __future__ import annotations

from datetime import datetime, timezone

from ..models import Job
from ..net import request
from ..textutil import html_to_text


def greenhouse_list(src, http, search_terms):
    url = f"https://boards-api.greenhouse.io/v1/boards/{src['token']}/jobs?content=true"
    data = request(http, "GET", url).json()
    out = []
    for j in data.get("jobs") or []:
        loc = (j.get("location") or {}).get("name") or ""
        offices = [o.get("location") or o.get("name") for o in j.get("offices") or []]
        out.append(
            Job(
                source=src["id"],
                company=src["company"],
                job_id=str(j.get("id")),
                title=(j.get("title") or "").strip(),
                url=j.get("absolute_url") or "",
                location=loc,
                locations=[o for o in offices if o],
                posted=(j.get("first_published") or j.get("updated_at") or "")[:10],
                description=html_to_text(j.get("content")),
                detail_loaded=True,
            )
        )
    return out


def lever_list(src, http, search_terms):
    api = "api.eu.lever.co" if src.get("eu") else "api.lever.co"
    data = request(http, "GET", f"https://{api}/v0/postings/{src['org']}?mode=json").json()
    out = []
    for j in data or []:
        cat = j.get("categories") or {}
        locs = cat.get("allLocations") or ([cat["location"]] if cat.get("location") else [])
        parts = [j.get("descriptionPlain") or ""]
        for block in j.get("lists") or []:
            parts.append(f"{block.get('text', '')}\n{html_to_text(block.get('content'))}")
        parts.append(j.get("additionalPlain") or "")
        created = j.get("createdAt")
        posted = (
            datetime.fromtimestamp(created / 1000, tz=timezone.utc).date().isoformat() if created else ""
        )
        out.append(
            Job(
                source=src["id"],
                company=src["company"],
                job_id=str(j.get("id")),
                title=(j.get("text") or "").strip(),
                url=j.get("hostedUrl") or "",
                location=cat.get("location") or "",
                locations=locs,
                posted=posted,
                description="\n".join(p for p in parts if p).strip(),
                detail_loaded=True,
            )
        )
    return out


def ashby_list(src, http, search_terms):
    url = f"https://api.ashbyhq.com/posting-api/job-board/{src['org']}?includeCompensation=false"
    data = request(http, "GET", url).json()
    out = []
    for j in data.get("jobs") or []:
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [
            x.get("location") or "" for x in j.get("secondaryLocations") or []
        ]
        country = ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry") or ""
        job = Job(
            source=src["id"],
            company=src["company"],
            job_id=str(j.get("id")),
            title=(j.get("title") or "").strip(),
            url=j.get("jobUrl") or j.get("applyUrl") or "",
            location=j.get("location") or "",
            locations=[l for l in locs if l],
            posted=(j.get("publishedAt") or "")[:10],
            description=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml")),
            detail_loaded=True,
        )
        if country:
            job.extra["country"] = country
        out.append(job)
    return out
