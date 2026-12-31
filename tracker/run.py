"""Orchestrates one scan: fetch sources -> filter -> fetch new descriptions ->
score -> email -> save state."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import notify
from .match import us_state, INTERN_RE, Matcher, is_us
from .net import make_session
from .sources import ADAPTERS
from .store import Store
from .dates import posted_date
from .textutil import dup_key, fingerprint, norm_company

MAX_DETAIL_FETCHES = 600
WORKERS = 24


def load_config(root: Path):
    with open(root / "config" / "sources.toml", "rb") as f:
        sources = tomllib.load(f)
    with open(root / "config" / "profile.toml", "rb") as f:
        profile = tomllib.load(f)
    return sources, profile


class _Sessions:
    """One requests.Session per worker thread."""

    def __init__(self, factory):
        self.factory = factory
        self.local = threading.local()

    def get(self):
        if not hasattr(self.local, "s"):
            self.local.s = self.factory()
        return self.local.s


# community lists that carry many companies; only companies on the list are kept
FEEDS = ("simplify", "jobright")


def _feed_list(src, srcs):
    """A feed may borrow its company list from another feed (companies_from = "simplify")."""
    other = src.get("companies_from")
    if other and not src.get("companies"):
        for s in srcs:
            if s["id"] == other:
                return {**src, "companies": s.get("companies", [])}
    return src


def _allowlist(src, direct_sources):
    names = [norm_company(n) for n in src.get("companies", [])]
    names += [norm_company(s["company"]) for s in direct_sources]
    return [n for n in names if n]


def _allowed_company(name: str, allow: list) -> bool:
    padded = f" {norm_company(name)} "
    return any(f" {a} " in padded for a in allow)


# Bump when an adapter starts reading a site differently (more pages, a new
# API): the next scan then files unseen roles as "already open", not "new".
ADAPTER_VERSION = 2


def source_sig(src: dict) -> str:
    keep = {k: v for k, v in src.items() if k not in ("covers", "company", "enabled", "budget") and not k.startswith("_")}
    raw = json.dumps(keep, sort_keys=True, default=str) + f"|{ADAPTER_VERSION}"
    return hashlib.sha1(raw.encode()).hexdigest()[:10]


def run(mode: str = "scan", root: Path | None = None, dry_run: bool = False,
        session_factory=make_session, sender=notify.send, env=None, log=print):
    env = os.environ if env is None else env
    from .sources import workday as _wd
    _wd.reset()
    root = Path(root or Path(__file__).resolve().parent.parent)
    sources_cfg, profile = load_config(root)
    terms = sources_cfg.get("defaults", {}).get("search", ["intern", "co-op"])
    srcs = [s for s in sources_cfg["source"] if s.get("enabled", True)]
    only = {x.strip() for x in str(env.get("CHECK_ONLY") or "").split(",") if x.strip()}
    from .sources import extra as _extra
    _extra.STRICT = mode == "check"
    if mode == "check" and only:
        # a check of just these sources (switched-off ones too)
        srcs = [s for s in sources_cfg["source"] if s["id"] in only]
    direct = [s for s in srcs if s["type"] not in FEEDS]
    store = Store(root / "data")
    if mode != "check":
        for gone in set(store.health) - {s["id"] for s in srcs}:   # sources since removed
            del store.health[gone]
            store.dirty = True
    matcher = Matcher(profile)
    tz = ZoneInfo(profile.get("timezone", "America/Chicago"))
    today = datetime.now(tz).date()
    fresh = profile.get("freshness", {})
    catch_up_days = int(fresh.get("catch_up_days", 5))   # first look at a source, "recent" and "rescore" runs
    new_days = int(fresh.get("new_days", 1))             # later alerts: posted today or yesterday
    if mode == "recent" and str(env.get("RECENT_DAYS") or "").strip().isdigit():
        catch_up_days = int(env["RECENT_DAYS"])         # a "recent" run asked for a different span
    baseline = store.is_empty and mode == "scan"
    sessions = _Sessions(session_factory)

    # A site that has refused connections for over an hour is tried once an
    # hour instead of every run, so it doesn't slow every run down; it comes
    # back by itself once the site answers again.
    resting = set()
    if mode in ("scan", "recent", "rescore"):
        now_utc = datetime.now(timezone.utc)
        for x in srcs:
            h = store.health.get(x["id"]) or {}
            if h.get("ok") is False and re.search(r"Timeout|ConnectionError", h.get("error", "")) and h.get("last_try"):
                since_down = (now_utc - datetime.strptime(h.get("down_since"), "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc))
                since_try = (now_utc - datetime.strptime(h["last_try"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc))
                if since_down.total_seconds() > 3600 and since_try.total_seconds() < 3300:
                    resting.add(x["id"])
        if resting:
            log(f"Resting unreachable sites this run: {', '.join(sorted(resting))}")

    # ---------------------------------------------------------------- 1. list postings
    def fetch(src):
        t0 = time.time()
        try:
            jobs = ADAPTERS[src["type"]][0](src, sessions.get(), terms)
            return src, jobs, None, time.time() - t0
        except Exception as e:  # noqa: BLE001 - any failure is reported per source
            return src, [], f"{type(e).__name__}: {e}"[:300], time.time() - t0

    with ThreadPoolExecutor(WORKERS) as ex:
        results = list(ex.map(fetch, [x for x in srcs if x["id"] not in resting]))

    health_events, failing, table = [], [], []
    first_scan, gap = set(), {}
    for src, jobs, err, dt in results:
        interns = sum(1 for j in jobs if INTERN_RE.search(j.title))
        if err is None and not store.source_has_history(src["id"], source_sig(src)) and not baseline:
            first_scan.add(src["id"])
        last_ok = (store.health.get(src["id"]) or {}).get("last_ok")
        if err is None and last_ok:
            # a source that was down for days gets a wider "new" window once back
            gap[src["id"]] = max(0, (today - datetime.fromisoformat(last_ok).date()).days)
        if mode != "check":
            ev = store.update_health(src["id"], err is None, interns, err, source_sig(src))
            if ev:
                health_events.append((ev, src["company"], err or "", src["type"]))
        if err:
            failing.append(src["company"])
        table.append((src["company"], src["type"], "FAIL" if err else "ok", len(jobs), interns, f"{dt:.1f}s", err or ""))

    # ---------------------------------------------------------------- 2. cheap filters
    reasons = Counter()
    known_fps = store.fingerprints()
    if mode in ("recent", "rescore"):
        # these runs re-list roles already seen, so a Simplify role is dropped
        # only when a company's own site has it, not because Simplify showed it before
        feed_ids = tuple(f"{s['id']}:" for s in srcs if s["type"] in FEEDS) or ("simplify:",)
        known_fps = {v["fp"] for k, v in store.seen.items() if v.get("fp") and not k.startswith(feed_ids)}
    direct_fps, cands = set(), []
    simplify_fps = set()
    for src, jobs, err, _ in results:
        allow = _allowlist(_feed_list(src, srcs), direct) if src["type"] in FEEDS else None
        for j in jobs:
            r = matcher.title_gate(j)
            if r:
                reasons[r.split(":")[0]] += 1
                continue
            if allow is not None and not _allowed_company(j.company, allow):
                reasons["company-not-in-list"] += 1
                continue
            if matcher.location_ok(j) is False:
                reasons["not-us"] += 1
                continue
            pd = posted_date(j.posted, today)
            j.extra["posted_date"] = pd.isoformat() if pd else ""
            fp = fingerprint(j.company, j.title)
            if src["type"] in FEEDS:
                if fp in simplify_fps:
                    continue
                simplify_fps.add(fp)
            else:
                direct_fps.add(fp)
            cands.append((src, j, fp))

    # drop feed (Simplify, Jobright) duplicates of postings the direct sources already cover
    cands = [
        (s, j, fp) for s, j, fp in cands
        if s["type"] not in FEEDS or (fp not in direct_fps and fp not in known_fps)
    ]

    if mode == "absorb":
        # one-off: file every open posting of these site types as already known,
        # without emailing, after the tracker starts reading them more fully
        kinds = set((env.get("ABSORB_TYPES") or "successfactors").split(","))
        n = 0
        for s_, j, fp in cands:
            if s_["type"] in kinds and j.key not in store.seen:
                store.record(j, "skip:absorbed", fp)
                n += 1
        log(f"Absorbed {n} already-open postings from {', '.join(sorted(kinds))} sites")
        if not dry_run:
            store.save()
        return {"absorbed": n}

    if mode == "check":
        _report(table, reasons, len(cands), 0, [], log, env)
        for src, jobs, err, _ in results:
            interns = [j for j in jobs if INTERN_RE.search(j.title)]
            dated = sum(1 for j in interns if posted_date(j.posted, today))
            log(f"DATES {src['id']}: {dated}/{len(interns)} intern postings dated")
            # a check of named sources lists every posting it found, not just three internships
            for j in (jobs[:250] if only else interns[:3]):
                log(f"SAMPLE {src['id']}: {j.title[:80]} | {'; '.join(j.all_locations())[:60]} | "
                    f"{j.posted or '-'} | {j.url[:140]}")
        # for named sources, open a few internship pages too, to show the date and
        # location the tracker reads from them
        if only:
            from .sources import ADAPTERS as _AD
            for src, jobs, err, _ in results:
                det = _AD.get(src["type"], (None, None))[1]
                if not det:
                    continue
                for j in [x for x in jobs if INTERN_RE.search(x.title)][:6]:
                    try:
                        det(src, sessions.get(), j)
                        log(f"DETAIL {src['id']}: {j.title[:70]} | {'; '.join(j.all_locations())[:70]} | "
                            f"posted {j.posted or '-'} → {posted_date(j.posted, today)} | US {is_us(j.all_locations(), j.extra.get("country", ""))}")
                    except Exception as e:  # noqa: BLE001
                        log(f"DETAIL {src['id']}: {j.title[:70]} | failed: {str(e)[:100]}")
        from .sources import workday as _wd
        for sid, how in sorted(_wd.STATS.items()):
            log(f"WORKDAY {sid}: {how}")
        unknown = Counter()
        for s_, j, _ in cands:
            if matcher.location_ok(j) is None and unknown[s_["id"]] < 4:
                unknown[s_["id"]] += 1
                log(f"UNKNOWN-LOC {s_['id']}: {j.title[:70]} | {'; '.join(j.all_locations())[:80] or '(none)'}")
        return {"table": table, "candidates": len(cands)}

    def age(job):
        d = job.extra.get("posted_date")
        return (today - datetime.fromisoformat(d).date()).days if d else None

    todo = []
    for s, j, fp in cands:
        a = age(j)
        if mode in ("rescore", "recent"):
            # only roles that can be shown as posted within the catch-up window
            if a is not None and a <= catch_up_days:
                todo.append((s, j, fp))
            continue
        if j.key in store.seen:
            continue
        catch_up = baseline or s["id"] in first_scan
        if a is None and catch_up:
            # a company's first look lists only roles it can date; undated ones
            # already open are taken as old, and later undated ones count as new
            store.record(j, "skip:undated", fp)
            reasons["undated-on-first-look"] += 1
        elif a is not None and a > (int(s.get("catch_up_days", catch_up_days)) if catch_up
                                    else new_days + gap.get(s["id"], 0)):
            store.record(j, "skip:posted-earlier", fp)
            reasons["posted-earlier"] += 1
        else:
            todo.append((s, j, fp))
    todo = todo[:MAX_DETAIL_FETCHES]

    # ---------------------------------------------------------------- 3. descriptions for new ones
    def detail(item):
        src, job, fp = item
        fn = ADAPTERS[src["type"]][1]
        if fn and not job.detail_loaded:
            try:
                fn(src, sessions.get(), job)
            except Exception as e:  # noqa: BLE001
                job.extra["title_only"] = True
                job.extra["detail_error"] = f"{type(e).__name__}: {e}"[:200]
        return item

    with ThreadPoolExecutor(WORKERS) as ex:
        todo = list(ex.map(detail, todo))

    # a job page may state an earlier posting date than the list did (a refreshed
    # or re-posted listing); the earlier date counts
    for _, job, _ in todo:
        pd = posted_date(job.extra.get("posted_detail"), today)
        listed = job.extra.get("posted_date")
        if pd and (not listed or pd < datetime.fromisoformat(listed).date()):
            job.extra["posted_date"] = pd.isoformat()

    # ---------------------------------------------------------------- 4. score
    new_matches, already_open, fresh_finds = [], [], set()
    alerted_before, shown = store.alerted_keys(), set()
    earlier = store.earlier_alerts(60)
    for src, job, fp in todo:
        prev_status = (store.seen.get(job.key) or {}).get("status", "")
        reason = matcher.evaluate(job)
        if not reason:
            a = age(job)
            catch_up = mode in ("recent", "rescore") or baseline or src["id"] in first_scan
            if mode in ("recent", "rescore"):
                limit = catch_up_days
            elif catch_up:
                limit = int(src.get("catch_up_days", catch_up_days))
            else:
                limit = new_days + gap.get(src["id"], 0)
            if a is not None and a > limit:
                reason = "posted-earlier:job-page"
        status = f"skip:{reason}" if reason else job.tier
        if job.extra.get("detail_error"):
            job.flags.append("JD could not be loaded")
        dk = dup_key(job.company, job.title, (job.all_locations() or [""])[0])
        st = us_state(job.all_locations())
        store.record(job, status, fp, dk, st)
        if not reason and job.tier in ("Strong", "Possible"):
            # the same role on a second board of the same company
            if dk in shown or (mode == "scan" and dk in alerted_before):
                reasons["duplicate-listing"] += 1
                continue
            # the same title from the same company already sent in the last 60 days,
            # in the same state or where a state can't be told: a re-post, not a new role
            prior = [k for k, s_ in earlier.get((src["id"], fp), []) if k != job.key and (not st or not s_ or s_ == st)]
            if mode == "scan" and prior and prev_status not in ("Strong", "Possible"):
                store.record(job, "skip:repost", fp, dk, st)
                reasons["repost"] += 1
                continue
            shown.add(dk)
        if reason or job.tier not in ("Strong", "Possible"):
            if reason:
                reasons[reason.split(":")[0]] += 1
            continue
        if mode == "rescore" and prev_status in ("Strong", "Possible"):
            continue
        if mode == "recent":
            if prev_status not in ("Strong", "Possible"):
                fresh_finds.add(job.key)
            already_open.append(job)
        elif baseline or src["id"] in first_scan:
            already_open.append(job)
        else:
            new_matches.append(job)

    # ---------------------------------------------------------------- 5. email, then save
    now_ct = datetime.now(timezone.utc).astimezone(tz)
    found_at = now_ct.strftime("%b %d, %I:%M %p %Z")
    repo = env.get("GITHUB_REPOSITORY")
    repo_url = f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}" if repo else ""
    # a source coming back is mentioned in the next email that goes out anyway
    broken = any(ev[0] == "broken" for ev in health_events)
    if new_matches or already_open or broken or baseline or mode == "recent":
        if baseline:
            section = f"Open right now, posted in the last {catch_up_days} days"
        elif mode == "recent":
            section = f"Posted in the last {catch_up_days} days"
        else:
            section = f"Posted in the last {catch_up_days} days at newly added companies"
        subject, text, body = notify.build_digest(
            new_matches, already_open, found_at=found_at, repo_url=repo_url,
            health_events=health_events, failing_sources=failing, baseline=baseline,
            today=today, section=section,
        )
        if dry_run:
            out = root / "out"
            out.mkdir(exist_ok=True)
            (out / "digest.html").write_text(body, encoding="utf-8")
            (out / "digest.txt").write_text(f"Subject: {subject}\n\n{text}", encoding="utf-8")
            log(f"[dry-run] email not sent; preview in {out / 'digest.html'}")
        else:
            user, pw = env.get("GMAIL_USER"), env.get("GMAIL_APP_PASSWORD")
            if not user or not pw:
                log("ERROR: GMAIL_USER / GMAIL_APP_PASSWORD secrets are not set; nothing was saved "
                    "so these postings will be retried on the next run.")
                _report(table, reasons, len(cands), len(todo), new_matches + already_open, log, env)
                return {"error": "missing-email-secrets"}
            sender(subject, text, body, user=user, password=pw, to=env.get("ALERT_TO") or user)
            log(f"Email sent: {subject}")

    logged = new_matches + [j for j in already_open if mode != "recent" or j.key in fresh_finds]
    jd_files = {j.key: store.write_jd(j) for j in logged}
    store.append_matches(logged, now_ct.strftime("%Y-%m-%d %H:%M %Z"), jd_files)
    store.prune()
    if not dry_run:
        store.save()
    _report(table, reasons, len(cands), len(todo), new_matches + already_open, log, env)
    return {
        "new": new_matches, "already_open": already_open, "health_events": health_events,
        "evaluated": len(todo), "candidates": len(cands), "table": table, "baseline": baseline,
    }


def _report(table, reasons, n_cands, n_eval, matches, log, env):
    lines = ["| Source | Type | Status | Postings | Intern | Time | Error |", "|---|---|---|---|---|---|---|"]
    for row in sorted(table, key=lambda r: (r[2] != "FAIL", r[0])):
        lines.append("| " + " | ".join(str(x).replace("|", "/")[:120] for x in row) + " |")
    summary = [
        f"Candidates after filters: {n_cands} · evaluated this run: {n_eval} · alerts: {len(matches)}",
        "",
        "Filtered out: " + ", ".join(f"{k} {v}" for k, v in reasons.most_common()),
        "",
        *lines,
    ]
    if matches:
        summary += ["", "### Matches"] + [f"- **{j.tier}** {j.company} — [{j.title}]({j.url})" for j in matches]
    text = "\n".join(summary)
    log(text)
    path = env.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry-run" in argv
    argv = [a for a in argv if a != "--dry-run"]
    mode = argv[0] if argv else "scan"
    if mode not in ("scan", "check", "rescore", "recent", "absorb"):
        print("usage: python -m tracker [scan|check|rescore|recent|absorb] [--dry-run]")
        return 2
    result = run(mode, dry_run=dry)
    return 1 if result.get("error") else 0
