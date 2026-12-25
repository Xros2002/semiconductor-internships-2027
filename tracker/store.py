"""State kept in the repo's data/ folder between runs.

data/seen.json    every candidate posting already evaluated (so nothing is re-alerted)
data/health.json  per-source status (so a broken source is reported once)
data/jobs.csv     every Strong/Possible match: the tracker you work from
data/jds/*.md     the job description of every match, for resume tailoring
"""
from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import Job
from .textutil import slug

CSV_FIELDS = [
    "found_at", "tier", "score", "company", "title", "location", "posted",
    "url", "keywords", "flags", "status", "jd_file", "key",
]
# A source has to stay unreadable this long before an email says so. Careers
# platforms (Workday, SuccessFactors) go down for hours of maintenance, mostly
# at weekends, and come back on their own.
ALERT_AFTER_HOURS = 24


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.seen_path = self.root / "seen.json"
        self.health_path = self.root / "health.json"
        self.seen: dict = self._load(self.seen_path)
        self.health: dict = self._load(self.health_path)
        self.dirty = False

    @staticmethod
    def _load(path: Path) -> dict:
        if path.exists() and path.stat().st_size:
            return json.loads(path.read_text(encoding="utf-8"))
        return {}

    # ------------------------------------------------------------ seen postings
    @property
    def is_empty(self) -> bool:
        return not self.seen

    def fingerprints(self) -> set:
        return {v["fp"] for v in self.seen.values() if v.get("fp")}

    def source_has_history(self, source_id: str, sig: str | None = None) -> bool:
        """True when the source was read successfully before with the same settings.
        A source whose settings changed may now list postings that are not new."""
        h = self.health.get(source_id) or {}
        return bool(h.get("last_ok")) and (sig is None or h.get("sig") == sig)

    def record(self, job: Job, status: str, fp: str, dk: str = "", st: str = ""):
        prev = self.seen.get(job.key) or {}
        self.seen[job.key] = {
            "first": prev.get("first") or _now().strftime("%Y-%m-%dT%H:%MZ"),
            "status": status,
            "fp": fp,
        }
        if dk or prev.get("dk"):
            self.seen[job.key]["dk"] = dk or prev["dk"]
        if st or prev.get("st"):
            self.seen[job.key]["st"] = st or prev["st"]
        self.dirty = True

    def earlier_alerts(self, days: int = 60) -> dict:
        """(source, company+title) -> states of roles alerted in the last `days` days."""
        cutoff = (_now() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%MZ")
        out: dict = {}
        for key, v in self.seen.items():
            if v.get("status") in ("Strong", "Possible") and v.get("first", "") >= cutoff and v.get("fp"):
                out.setdefault((key.split(":", 1)[0], v["fp"]), []).append((key, v.get("st", "")))
        return out

    def alerted_keys(self) -> set:
        return {v["dk"] for v in self.seen.values() if v.get("dk") and v.get("status") in ("Strong", "Possible")}

    def prune(self, days: int = 240):
        cutoff = (_now() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%MZ")
        old = [k for k, v in self.seen.items() if v.get("first", "") < cutoff]
        for k in old:
            del self.seen[k]
        if old:
            self.dirty = True

    # ------------------------------------------------------------ source health
    def update_health(self, source_id: str, ok: bool, count: int, error: str | None, sig: str = ""):
        """Returns "broken", "recovered" or None."""
        prev = self.health.get(source_id) or {}
        now = _now()
        today = now.strftime("%Y-%m-%d")
        if ok:
            event = "recovered" if prev.get("alerted") else None
            new = {"ok": True, "fails": 0, "count": count, "last_ok": today, "alerted": False, "error": "", "sig": sig}
            changed = (prev.get("ok") is not True or prev.get("alerted") or not prev.get("last_ok")
                       or prev.get("last_ok") != today or prev.get("sig") != sig)
        else:
            down_since = prev.get("down_since") if prev.get("ok") is False else None
            down_since = down_since or now.strftime("%Y-%m-%dT%H:%MZ")
            hours = (now - datetime.strptime(down_since, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)).total_seconds() / 3600
            alert_now = hours >= ALERT_AFTER_HOURS and not prev.get("alerted")
            event = "broken" if alert_now else None
            new = {
                "ok": False,
                "last_try": now.strftime("%Y-%m-%dT%H:%MZ"),
                "fails": int(prev.get("fails", 0)) + 1,
                "count": 0,
                "last_ok": prev.get("last_ok", ""),
                "down_since": down_since,
                "alerted": bool(prev.get("alerted") or alert_now),
                "error": (error or "")[:300],
                "sig": prev.get("sig", ""),
            }
            changed = True
        self.health[source_id] = new
        if changed:
            self.dirty = True
        return event

    # ------------------------------------------------------------ outputs
    def jd_path(self, job: Job) -> Path:
        return self.root / "jds" / f"{slug(job.company, 30)}--{slug(job.title, 60)}--{slug(job.job_id, 20)}.md"

    def write_jd(self, job: Job) -> str:
        path = self.jd_path(job)
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            f"# {job.title}",
            "",
            f"- Company: {job.company}",
            f"- Location: {'; '.join(job.all_locations())}",
            f"- Posted: {job.posted}",
            f"- Link: {job.url}",
            f"- Match: {job.tier} (score {job.score})",
            f"- Keywords: {', '.join(job.keywords)}",
            f"- Flags: {', '.join(job.flags) or 'none'}",
            "",
            "## Job description",
            "",
            job.description or "(description not available; open the link)",
            "",
        ]
        path.write_text("\n".join(lines), encoding="utf-8")
        self.dirty = True
        return str(path.relative_to(self.root.parent))

    def append_matches(self, jobs: list, found_at: str, jd_files: dict):
        path = self.root / "jobs.csv"
        new_file = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            if new_file:
                w.writeheader()
            for j in jobs:
                w.writerow(
                    {
                        "found_at": found_at,
                        "tier": j.tier,
                        "score": j.score,
                        "company": j.company,
                        "title": j.title,
                        "location": "; ".join(j.all_locations())[:200],
                        "posted": j.posted,
                        "url": j.url,
                        "keywords": ", ".join(j.keywords),
                        "flags": ", ".join(j.flags),
                        "status": "new",
                        "jd_file": jd_files.get(j.key, ""),
                        "key": j.key,
                    }
                )
        if jobs:
            self.dirty = True

    def save(self):
        if not self.dirty:
            return False
        self.seen_path.write_text(json.dumps(self.seen, indent=0, sort_keys=True), encoding="utf-8")
        self.health_path.write_text(json.dumps(self.health, indent=1, sort_keys=True), encoding="utf-8")
        self.dirty = False
        return True
