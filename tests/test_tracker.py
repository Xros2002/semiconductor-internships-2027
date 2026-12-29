"""Offline tests: every source adapter is fed recorded-format responses, then a
full scan runs twice (baseline, then one new posting)."""
from __future__ import annotations

import html
import json
import shutil
from datetime import date, timedelta
import tempfile
import time
import unittest
from pathlib import Path

from tracker.match import Matcher, is_us, season_pairs
from tracker.models import Job
from tracker.run import load_config, run
from tracker.textutil import html_to_text

REPO = Path(__file__).resolve().parent.parent

TEST_SOURCES = """
[defaults]
search = ["intern"]

[[source]]
id = "amat"
company = "Applied Materials"
type = "workday"
host = "amat.wd1.myworkdayjobs.com"
tenant = "amat"
site = "External"

[[source]]
id = "tenstorrent"
company = "Tenstorrent"
type = "greenhouse"
token = "tenstorrent"

[[source]]
id = "onsemi"
company = "onsemi"
type = "oracle"
host = "hctz.fa.us2.oraclecloud.com"
site = "CX_1001"

[[source]]
id = "renesas"
company = "Renesas Electronics"
type = "smartrecruiters"
company_id = "RenesasElectronics"

[[source]]
id = "qualcomm"
company = "Qualcomm"
type = "eightfold"
host = "qualcomm.eightfold.ai"
domain = "qualcomm.com"

[[source]]
id = "amd"
company = "AMD"
type = "jibe"
host = "careers.amd.com"

[[source]]
id = "amazon"
company = "Amazon"
type = "amazon"
queries = ["mechanical engineer intern"]

[[source]]
id = "corning"
company = "Corning"
type = "successfactors"
host = "corningjobs.corning.com"

[[source]]
id = "lam"
company = "Lam Research"
type = "successfactors"
host = "careers.lamresearch.com"

[[source]]
id = "skydio"
company = "Skydio"
type = "ashby"
org = "skydio"

[[source]]
id = "zoox"
company = "Zoox"
type = "lever"
org = "zoox"

[[source]]
id = "simplify"
company = "Simplify list"
type = "simplify"
url = "https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json"
companies = ["Apple", "Tesla"]

[[source]]
id = "jobright"
company = "Jobright list"
type = "jobright"
url = "https://raw.githubusercontent.com/jobright-ai/2026-Engineer-Internship/master/README.md"
companies_from = "simplify"
"""

THERMAL_JD = (
    "<p>Join our thermal team.</p><ul><li>Run CFD and FEA simulations in ANSYS Fluent and Icepak</li>"
    "<li>Design cold plates and heat sinks for semiconductor equipment</li>"
    "<li>Heat transfer fundamentals, SolidWorks, MATLAB</li></ul>"
)



import tracker.sources.workday as _workday  # noqa: E402
_workday.PAUSE = 0


def ago(days, fmt="%Y-%m-%d"):
    """A date `days` before today, as a careers site might print it."""
    return (date.today() - timedelta(days=days)).strftime(fmt)

class FakeResp:
    def __init__(self, data=None, text=None, status=200):
        self._data, self.status_code = data, status
        self.text = text if text is not None else json.dumps(data)
        self.headers = {"content-type": "text/html" if text is not None else "application/json"}

    def json(self):
        return self._data if self._data is not None else json.loads(self.text)


class World:
    """Fake internet. `extra_amat` lets a test add a posting between runs."""

    def __init__(self):
        self.extra_amat = []
        self.workday_down = False
        now = int(time.time())
        self.simplify = [
            {"id": "s1", "company_name": "Apple", "title": "Thermal Engineering Intern",
             "locations": ["Cupertino, CA"], "url": "https://jobs.apple.com/x", "date_posted": now - 3600,
             "active": True, "is_visible": True, "terms": ["Summer 2027"], "sponsorship": "Other"},
            {"id": "s2", "company_name": "Applied Materials",
             "title": "Thermal Engineering Intern - Summer 2027 (Master's)", "locations": ["Santa Clara, CA"],
             "url": "https://amat/x", "date_posted": now, "active": True, "is_visible": True, "terms": ["Summer 2027"]},
            {"id": "s3", "company_name": "Random Startup", "title": "Mechanical Intern", "locations": ["NYC"],
             "url": "https://r/x", "date_posted": now, "active": True, "is_visible": True, "terms": ["Summer 2027"]},
            {"id": "s4", "company_name": "Tesla", "title": "Mechanical Design Engineer Intern",
             "locations": ["Palo Alto, CA"], "url": "https://t/x", "date_posted": now, "active": True,
             "is_visible": True, "terms": ["Spring 2027"], "sponsorship": "US Citizenship Required"},
        ]

    def amat_postings(self):
        base = [
            ("/job/Santa-Clara-CA/Thermal-Engineering-Intern_R1", "Thermal Engineering Intern - Summer 2027 (Master's)", "Santa Clara, CA"),
            ("/job/Santa-Clara-CA/ME-Intern-Bachelors_R2", "2027 Summer Mechanical Engineer Intern (Bachelor’s)", "Santa Clara, CA"),
            ("/job/Austin-TX/Software-Intern_R3", "Software Engineering Intern", "Austin, TX"),
            ("/job/Austin-TX/Process-Engineer-Intern_R4", "Process Engineer Intern", "2 Locations"),
            ("/job/Singapore/ME-Intern_R5", "Mechanical Engineering Intern", "Singapore"),
            ("/job/Santa-Clara-CA/Old-Intern_R6", "Summer 2026 Mechanical Intern", "Santa Clara, CA"),
            ("/job/Santa-Clara-CA/SC-Intern_R7", "Supply Chain Intern", "Santa Clara, CA"),
            ("/job/Santa-Clara-CA/Thermal-Intern-Old_R8", "Thermal Modeling Intern", "Santa Clara, CA", "Posted 30+ Days Ago"),
        ] + self.extra_amat
        return [{"title": t, "externalPath": p, "locationsText": l, "postedOn": rest[0] if rest else "Posted Today"}
                for p, t, l, *rest in base]

    def __call__(self, method, url, kw):
        if ("amat.wd1" in url or "/cxs/amat/" in url) and self.workday_down:
            return FakeResp(text="<!DOCTYPE html><html><body>Down for maintenance</body></html>")
        if ("amat.wd1" in url or "/cxs/amat/" in url) and url.endswith("/jobs"):
            body = kw["json"]
            posts = self.amat_postings()
            page = posts[body["offset"]: body["offset"] + body["limit"]]
            return FakeResp({"total": len(posts), "jobPostings": page})
        if ("amat.wd1" in url or "/cxs/amat/" in url):
            path = url.split("/External", 1)[1]
            desc = THERMAL_JD
            locs = {"location": "Santa Clara, CA", "additionalLocations": []}
            if "Process" in path:
                desc = "<p>Wafer etch and deposition process development; DOE, SPC, yield, cleanroom work.</p>"
                locs = {"location": "Austin, TX", "additionalLocations": ["Gloucester, MA"]}
            if "Packaging" in path:
                desc = "<p>Advanced packaging: warpage, underfill, FEA of solder joints.</p>"
            extra = {"startDate": ago(30)} if "Refreshed" in path else {}
            return FakeResp({"jobPostingInfo": {"jobDescription": desc, **locs, **extra,
                                                "externalUrl": "https://amat.wd1.myworkdayjobs.com/External" + path}})
        if "boards-api.greenhouse.io" in url:
            content = html.escape("<p>Thermal mechanical design for AI servers. CFD, heat sinks. "
                                  "Candidates must pass export control screening.</p>")
            return FakeResp({"jobs": [
                {"id": 11, "title": "Thermal Mechanical Engineering Intern", "absolute_url": "https://gh/11",
                 "location": {"name": "Austin, Texas, United States"}, "updated_at": f"{ago(3)}T00:00:00Z",
                 "content": content},
                {"id": 12, "title": "Software Intern", "absolute_url": "https://gh/12",
                 "location": {"name": "Austin, TX"}, "content": ""},
            ]})
        if "recruitingCEJobRequisitions?" in url:
            return FakeResp({"items": [{"TotalJobsCount": 1, "requisitionList": [
                {"Id": "2506", "Title": "Packaging Engineering Intern", "PostedDate": ago(2),
                 "PrimaryLocation": "Phoenix, AZ, United States", "PrimaryLocationCountry": "US"}]}]})
        if "recruitingCEJobRequisitionDetails" in url:
            return FakeResp({"items": [{"ExternalDescriptionStr": "<p>Flip chip advanced packaging, warpage, thermal test.</p>"}]})
        if "api.smartrecruiters.com" in url and url.split("?")[0].endswith("/postings"):
            return FakeResp({"totalFound": 2, "content": [
                {"id": "744", "name": "Applications Engineer Intern", "releasedDate": ago(2),
                 "location": {"city": "San Jose", "region": "CA", "country": "us"}},
                {"id": "745", "name": "Reliability Engineering Intern", "releasedDate": ago(2),
                 "location": {"city": "San Jose", "region": "CA", "country": "us"}},
            ]})
        if "api.smartrecruiters.com" in url:
            return FakeResp({"jobAd": {"sections": {"jobDescription": {"text": "<p>Reliability testing, failure analysis, vibration and thermal cycling.</p>"}}}})
        if "eightfold.ai/api/apply/v2/jobs?" in url:
            return FakeResp({"count": 1, "positions": [
                {"id": 4467, "name": "Mechanical Engineering Intern - Thermal", "t_create": int(time.time()),
                 "location": "San Diego, California, United States of America",
                 "canonicalPositionUrl": "https://qualcomm.eightfold.ai/careers/job/4467"}]})
        if "eightfold.ai/api/apply/v2/jobs/" in url:
            return FakeResp({"job_description": "<p>Thermal design of mobile devices using Icepak and FloTHERM.</p>"})
        if "careers.amd.com/api/jobs" in url:
            return FakeResp({"totalCount": 1, "jobs": [{"data": {
                "req_id": "63823", "title": "Thermal Mechanical Engineer Co-op/Intern", "full_location": "Austin, Texas",
                "country": "United States", "posted_date": f"{ago(2)}T00:00:00",
                "description": "<p>Liquid cooling for GPUs. Must be a U.S. citizen.</p>"}}]})
        if "amazon.jobs" in url:
            return FakeResp({"jobs": [{"id_icims": "1059", "title": "Mechanical Engineer Intern, Project Kuiper",
                                       "normalized_location": "Redmond, Washington, USA", "posted_date": ago(2, "%B %d, %Y"),
                                       "job_path": "/en/jobs/1059", "description": "Design enclosures in Creo; FEA; vibration."}]})
        if "corningjobs.corning.com/search" in url:
            if "startrow=0" not in url:
                return FakeResp(text="<html><table></table></html>")
            page = f"""<table><tr class="data-row"><td><span class="jobTitle hidden-phone">
              <a href="/job/Corning-Intern-Haptic/1446860600/" class="jobTitle-link">Intern, Haptic Metrology &amp; Stylus Tablet Development – Summer 2027</a></span>
              <div class="visible-phone"><a class="jobTitle-link" href="/job/Corning-Intern-Haptic/1446860600/">dup</a></div></td>
              <td><span class="jobLocation">Corning, NY, US, 14831</span></td><td><span class="jobDate">{ago(2, "%b %d, %Y")}</span></td></tr></table>"""
            return FakeResp(text=page)
        if "corningjobs.corning.com/job/" in url:
            return FakeResp(text='<html><span class="jobdescription"><p>Mechanical design of test fixtures in SolidWorks; metrology; prototyping.</p></span><footer>x</footer></html>')
        if "api.ashbyhq.com" in url:
            return FakeResp({"jobs": [{"id": "a1", "title": "Hardware Test and Reliability Intern - Summer 2027",
                                       "location": "San Mateo, California", "jobUrl": "https://ashby/a1",
                                       "publishedAt": f"{ago(3)}T00:00:00Z", "isListed": True,
                                       "descriptionPlain": "Drop test, vibration, environmental test fixtures.",
                                       "address": {"postalAddress": {"addressCountry": "United States"}}}]})
        if "api.lever.co" in url:
            return FakeResp([{"id": "l1", "text": "Thermal Systems Intern", "hostedUrl": "https://lever/l1",
                              "createdAt": int(time.time() * 1000),
                              "categories": {"location": "Foster City, CA"},
                              "descriptionPlain": "Battery thermal management and CFD.", "lists": []}])
        if "listings.json" in url:
            return FakeResp(self.simplify)
        if "jobright-ai" in url:
            d = date.today().strftime("%b ") + str(date.today().day)
            return FakeResp(text="\n".join([
                "| Company | Job Title | Location | Work Model | Date Posted |",
                "| ----- | --------- |  --------- | ---- | ------- |",
                f"| **[Tesla](https://tesla.com)** | **[Battery Thermal Engineering Intern - Summer 2027](https://jobright.ai/jobs/info/t1?x=1)** | Palo Alto, CA | On Site | {d} |",
                f"| **[Apple](https://apple.com)** | **[Thermal Engineering Intern](https://jobright.ai/jobs/info/a1)** | Cupertino, CA | On Site | {d} |",
                f"| **[Random Startup](https://r.com)** | **[Thermal Engineering Intern](https://jobright.ai/jobs/info/r1)** | Austin, TX | On Site | {d} |"]))
        return FakeResp({"error": "not found"}, status=404)


class FakeSession:
    def __init__(self, world):
        self.world = world
        self.headers = {}

    def request(self, method, url, timeout=None, **kw):
        return self.world(method, url, kw)


def make_root(tmp: Path) -> Path:
    (tmp / "config").mkdir(parents=True)
    shutil.copy(REPO / "config" / "profile.toml", tmp / "config" / "profile.toml")
    (tmp / "config" / "sources.toml").write_text(TEST_SOURCES)
    return tmp


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = make_root(self.tmp)
        self.world = World()
        self.sent = []
        self.env = {"GMAIL_USER": "me@example.com", "GMAIL_APP_PASSWORD": "x",
                    "GITHUB_REPOSITORY": "someone/internship-tracker"}

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def _run(self, mode="scan"):
        return run(mode, root=self.root, session_factory=lambda: FakeSession(self.world),
                   sender=lambda *a, **k: self.sent.append((a, k)), env=self.env, log=lambda *_: None)

    def test_baseline_then_new_posting(self):
        r1 = self._run()
        self.assertTrue(r1["baseline"])
        titles = {(j.company, j.title): j for j in r1["already_open"]}
        expected = {
            ("Applied Materials", "Thermal Engineering Intern - Summer 2027 (Master's)"),
            ("Applied Materials", "Process Engineer Intern"),
            ("Tenstorrent", "Thermal Mechanical Engineering Intern"),
            ("onsemi", "Packaging Engineering Intern"),
            ("Renesas Electronics", "Reliability Engineering Intern"),
            ("Qualcomm", "Mechanical Engineering Intern - Thermal"),
            ("AMD", "Thermal Mechanical Engineer Co-op/Intern"),
            ("Amazon", "Mechanical Engineer Intern, Project Kuiper"),
            ("Corning", "Intern, Haptic Metrology & Stylus Tablet Development – Summer 2027"),
            ("Skydio", "Hardware Test and Reliability Intern - Summer 2027"),
            ("Zoox", "Thermal Systems Intern"),
            ("Apple", "Thermal Engineering Intern"),
            ("Tesla", "Battery Thermal Engineering Intern - Summer 2027"),   # Jobright; its Apple row is a duplicate
        }
        self.assertEqual(set(titles), expected)
        # filtered: bachelor's-only, software, Singapore, 2026, supply chain, apps engineer,
        # Simplify duplicate of AMAT, company not in list, Tesla spring term
        self.assertEqual(titles[("Applied Materials", "Thermal Engineering Intern - Summer 2027 (Master's)")].tier, "Strong")
        self.assertIn("export-control screening", titles[("Tenstorrent", "Thermal Mechanical Engineering Intern")].flags)
        self.assertIn("US citizenship / clearance", titles[("AMD", "Thermal Mechanical Engineer Co-op/Intern")].flags)
        self.assertIn("matched on title only", titles[("Apple", "Thermal Engineering Intern")].flags)
        tesla = titles[("Tesla", "Battery Thermal Engineering Intern - Summer 2027")]
        self.assertNotIn("jobright.ai", tesla.url)
        self.assertTrue(any("Jobright" in f for f in tesla.flags))
        lam = [row for row in r1["table"] if row[0] == "Lam Research"][0]
        self.assertEqual(lam[2], "FAIL")
        self.assertEqual(len(self.sent), 1)
        self.assertIn("Internship tracker is live", self.sent[0][0][0])
        csv_text = (self.root / "data" / "jobs.csv").read_text()
        self.assertEqual(csv_text.count("\n"), len(expected) + 1)
        self.assertTrue(list((self.root / "data" / "jds").glob("*.md")))

        # second run: nothing new -> no email
        r2 = self._run()
        self.assertEqual(r2["new"], [])
        self.assertEqual(r2["evaluated"], 0)
        self.assertEqual(len(self.sent), 1)

        # third run: a new AMAT packaging posting appears
        self.world.extra_amat.append(
            ("/job/Tempe-AZ/Packaging-Engineer-Intern_R9", "Packaging Engineer Intern", "Tempe, AZ"))
        r3 = self._run()
        self.assertEqual([j.title for j in r3["new"]], ["Packaging Engineer Intern"])
        self.assertEqual(len(self.sent), 2)
        self.assertIn("Applied Materials – Packaging Engineer Intern", self.sent[1][0][0])

        # Lam keeps failing, but no notice until it has been down for a day
        self.assertFalse(any(e[0] == "broken" for e in r3["health_events"]))

    def test_changed_source_settings_file_roles_as_already_open(self):
        self._run()
        health_path = self.root / "data" / "health.json"
        health = json.loads(health_path.read_text())
        amat_id = next(k for k in health if k.startswith("amat"))
        health[amat_id]["sig"] = "old-settings"
        health_path.write_text(json.dumps(health))
        self.world.extra_amat.append(
            ("/job/Tempe-AZ/Packaging-Engineer-Intern_R9", "Packaging Engineer Intern", "Tempe, AZ"))
        r = self._run()
        self.assertEqual(r["new"], [])
        self.assertEqual([j.title for j in r["already_open"]], ["Packaging Engineer Intern"])
        # the next scan treats AMAT normally again
        self.world.extra_amat.append(
            ("/job/Tempe-AZ/Thermal-Intern_R10", "Thermal Engineering Intern", "Tempe, AZ"))
        r = self._run()
        self.assertEqual([j.title for j in r["new"]], ["Thermal Engineering Intern"])

    def test_only_recent_postings_are_emailed(self):
        r1 = self._run()
        titles = {j.title for j in r1["already_open"]}
        self.assertNotIn("Thermal Modeling Intern", titles)  # posted 30+ days ago
        # later scans: a newly listed role dated three days back is not "new"; today's is
        self.world.extra_amat += [
            ("/job/Tempe-AZ/Packaging-Intern-R11", "Packaging Engineer Intern", "Tempe, AZ", "Posted 3 Days Ago"),
            ("/job/Tempe-AZ/Thermal-Intern-R12", "Thermal Engineering Intern", "Tempe, AZ", "Posted Yesterday"),
            ("/job/Tempe-AZ/CFD-Intern-R13", "CFD Intern", "Tempe, AZ", ""),
        ]
        r2 = self._run()
        self.assertEqual(sorted(j.title for j in r2["new"]), ["CFD Intern", "Thermal Engineering Intern"])
        body = self.sent[-1][0][2]
        self.assertIn("Posted yesterday", body)
        self.assertIn("Posting date not shown by the site", body)
        # the catch-up mode lists every matching role posted in the last 5 days
        r3 = self._run("recent")
        recent = {j.title for j in r3["already_open"]}
        self.assertIn("Packaging Engineer Intern", recent)
        self.assertIn("Thermal Engineering Intern", recent)
        self.assertNotIn("Thermal Modeling Intern", recent)
        self.assertNotIn("CFD Intern", recent)  # undated
        # roles found only through Simplify are listed again too
        self.assertIn(("Apple", "Thermal Engineering Intern"), {(j.company, j.title) for j in r3["already_open"]})
        self.assertIn("posted in the last 5 days", self.sent[-1][0][0])
        # ...or the span asked for
        self.env["RECENT_DAYS"] = "1"
        r4 = self._run("recent")
        recent = {j.title for j in r4["already_open"]}
        self.assertIn("Thermal Engineering Intern", recent)
        self.assertNotIn("Packaging Engineer Intern", recent)   # 3 days ago
        self.assertIn("posted in the last 1 days", self.sent[-1][0][0])
        del self.env["RECENT_DAYS"]

    def test_outage_is_reported_once_after_a_day(self):
        self._run()
        self.world.workday_down = True
        sent_before = len(self.sent)
        r = self._run()
        self.assertEqual(r["health_events"], [])
        self.assertEqual(len(self.sent), sent_before)  # no email for a short outage
        health_path = self.root / "data" / "health.json"
        health = json.loads(health_path.read_text())
        amat_id = next(k for k in health if k.startswith("amat"))
        self.assertIn("maintenance page", health[amat_id]["error"])
        health[amat_id]["down_since"] = "2020-01-01T00:00Z"
        health_path.write_text(json.dumps(health))
        r = self._run()
        self.assertEqual([e[0] for e in r["health_events"]], ["broken"])
        self.assertIn("Unreadable for over a day", self.sent[-1][0][2])
        r = self._run()
        self.assertEqual(r["health_events"], [])  # reported once
        self.world.workday_down = False
        sent_before = len(self.sent)
        r = self._run()
        self.assertEqual([e[0] for e in r["health_events"]], ["recovered"])
        self.assertEqual(len(self.sent), sent_before)  # "working again" waits for the next real email

    def test_reposts_and_refreshed_listings_are_not_new(self):
        self._run()
        sent = len(self.sent)
        self.world.extra_amat += [
            # the same title from the same company under a new ID: a re-post
            ("/job/Santa-Clara-CA/Thermal-Repost_R20", "Thermal Engineering Intern", "Santa Clara, CA"),
            # the list says today, the job page says it went up a month ago
            ("/job/Santa-Clara-CA/Refreshed-CFD-Intern_R21", "CFD Intern", "Santa Clara, CA"),
        ]
        r = self._run()
        self.assertEqual(r["new"], [])
        self.assertEqual(len(self.sent), sent)
        # a genuinely new title still comes through
        self.world.extra_amat.append(("/job/Santa-Clara-CA/Heat-Transfer_R22", "Heat Transfer Intern", "Santa Clara, CA"))
        r = self._run()
        self.assertEqual([j.title for j in r["new"]], ["Heat Transfer Intern"])

    def test_absorb_files_open_postings_without_email(self):
        self._run()
        seen_path = self.root / "data" / "seen.json"
        seen = json.loads(seen_path.read_text())
        corning = [k for k in seen if k.startswith("corning")]
        self.assertTrue(corning)
        for k in corning:
            del seen[k]
        seen_path.write_text(json.dumps(seen))
        sent = len(self.sent)
        r = self._run("absorb")
        self.assertEqual(r["absorbed"], len(corning))
        self.assertEqual(len(self.sent), sent)
        r = self._run()
        self.assertEqual(r["new"], [])

    def test_missing_secrets_saves_nothing(self):
        self.env = {}
        r = self._run()
        self.assertEqual(r.get("error"), "missing-email-secrets")
        self.assertFalse((self.root / "data" / "seen.json").exists())

    def test_check_mode_is_read_only(self):
        r = self._run("check")
        self.assertGreater(r["candidates"], 5)
        self.assertFalse((self.root / "data" / "seen.json").exists())
        self.assertEqual(self.sent, [])


class Units(unittest.TestCase):
    def setUp(self):
        _, profile = load_config(REPO)
        self.m = Matcher(profile)

    def gate(self, title, terms=()):
        return self.m.title_gate(Job("x", "X", "1", title, "u", terms=list(terms)))

    def test_posted_dates(self):
        from tracker.dates import posted_date
        today = date(2026, 11, 13)
        cases = {
            "Posted Today": date(2026, 11, 13), "Posted Yesterday": date(2026, 11, 12),
            "Posted 3 Days Ago": date(2026, 11, 10), "Posted 30+ Days Ago": date(2026, 10, 14),
            "2026-11-10": date(2026, 11, 10), "2026-11-10T08:00:00Z": date(2026, 11, 10),
            "11/10/26": date(2026, 11, 10), "Nov 4, 2026": date(2026, 11, 4),
            "November 11, 2026": date(2026, 11, 11), "Tue, 10 Nov 2026": date(2026, 11, 10),
            "": None, "Full time": None,
        }
        for raw, want in cases.items():
            self.assertEqual(posted_date(raw, today), want, raw)
        self.assertEqual(posted_date(1794499200000, today), date(2026, 11, 12))

    def test_duplicate_listing_key(self):
        from tracker.textutil import dup_key
        a = dup_key("KLA", "Packaging Engineering Intern", "Milpitas, CA")
        self.assertEqual(a, dup_key("KLA (university)", "Packaging Engineering Intern", "Milpitas, CA"))
        self.assertNotEqual(a, dup_key("KLA", "Packaging Engineering Intern", "Ann Arbor, MI"))

    def test_bachelors_only_description_is_flagged(self):
        import tomllib
        from tracker.match import Matcher
        from tracker.models import Job
        m = Matcher(tomllib.load(open(REPO / "config" / "profile.toml", "rb")))
        j = Job(source="x", company="Micron", job_id="1", title="Equipment Engineer Intern", url="u",
                location="Manassas, VA", description="Currently pursuing a Bachelor's degree in Mechanical Engineering. "
                "Equipment reliability, vacuum systems, cleanroom, manufacturing.", detail_loaded=True)
        m.evaluate(j)
        self.assertIn("asks for Bachelor's students only", j.flags)
        j2 = Job(source="x", company="Micron", job_id="2", title="Equipment Engineer Intern", url="u",
                 location="Manassas, VA", description="Currently pursuing a Bachelor's or Master's degree. "
                 "Equipment reliability, vacuum systems, cleanroom, manufacturing.", detail_loaded=True)
        m.evaluate(j2)
        self.assertNotIn("asks for Bachelor's students only", j2.flags)

    def test_workday_filters(self):
        from tracker.sources.workday import _filters
        facets = [
            {"facetParameter": "Country", "values": [{"descriptor": "India", "id": "in1"},
                                                      {"descriptor": "United States of America", "id": "us1"}]},
            {"facetParameter": "workerSubType", "values": [{"descriptor": "Regular", "id": "r"},
                                                           {"descriptor": "Intern (Fixed Term)", "id": "i1"},
                                                           {"descriptor": "Co-Op", "id": "c1"}]},
            {"facetParameter": "locationMainGroup", "values": [
                {"facetParameter": "locationHierarchy1", "values": [{"descriptor": "United States", "id": "us2"}]}]},
        ]
        us, intern = _filters(facets)
        self.assertEqual(us, ("Country", "us1"))
        self.assertEqual(intern, ("workerSubType", ["i1", "c1"]))

    def test_title_gate(self):
        self.assertIsNone(self.gate("Thermal Engineering Intern"))
        self.assertIsNone(self.gate("Electrical/Mechanical Engineering Co-op"))
        self.assertIsNone(self.gate("Graduate Intern - Process Engineering"))
        self.assertIsNone(self.gate("Mechanical Engineering Intern (BS/MS)"))
        self.assertTrue(self.gate("Mechanical Engineering Intern (Bachelor's)").startswith("degree"))
        self.assertTrue(self.gate("PhD Thermal Intern").startswith("degree"))
        self.assertTrue(self.gate("ASIC Verification Intern").startswith("title-excluded"))
        self.assertTrue(self.gate("Internal Audit Analyst").startswith("not-intern"))
        self.assertTrue(self.gate("International Sales Manager").startswith("not-intern"))
        self.assertTrue(self.gate("Thermal Intern - Spring 2027").startswith("term"))
        self.assertIsNone(self.gate("Thermal Intern - Fall 2027"))
        self.assertIsNone(self.gate("Thermal Co-op (Winter 2027)"))
        self.assertTrue(self.gate("2026 Thermal Intern").startswith("term"))
        self.assertTrue(self.gate("Thermal Intern", ["Summer 2026"]).startswith("term"))

    def test_us(self):
        self.assertTrue(is_us(["Santa Clara, CA"]))
        self.assertTrue(is_us(["US-CA-Santa Clara"]))
        self.assertTrue(is_us(["USA - Texas - Austin"]))
        self.assertTrue(is_us(["Fremont, CA, US, 94538"]))
        self.assertTrue(is_us(["Singapore", "Austin, TX"]))
        self.assertFalse(is_us(["Markham, ON, Canada"]))
        self.assertFalse(is_us(["Vancouver, BC, Canada"]))
        self.assertFalse(is_us(["Dresden, DE, Germany"]))
        cases = {"Nakhon Ratchasima, THA,": False, "Bangalore,IND": False, "Hsinchu,TWN": False, "Penang, MY": False,
                 "Toronto, ON, CAN": False, "Kulim, Kedah, MYS": False, "Cork, IE": False, "Kumamoto": False,
                 "Malta, NY": True, "Dublin, CA": True, "Vancouver, WA": True, "Chicago, IL": True, "Mexico, MO": True,
                 "Indianapolis, IN": True, "Wilmington, DE": True, "Aguadilla, Puerto Rico, Puerto Rico": True,
                 "Remote": None, "Austin": None, "Toronto, ON, CA": False, "Fremont, CA, US": True}
        for loc, want in cases.items():
            self.assertEqual(is_us([loc]), want, loc)
        from tracker.match import us_from_text
        self.assertFalse(us_from_text("Location: Nakhon Ratchasima, Thailand\nAbout the role"))
        self.assertFalse(us_from_text("Join our wafer fab team in Penang, Malaysia."))
        self.assertTrue(us_from_text("Join our team in Austin, Texas."))
        self.assertIsNone(us_from_text("A great internship."))
        self.assertFalse(is_us(["Bangalore, India"]))
        self.assertTrue(is_us(["Indianapolis, Indiana"]))
        self.assertIsNone(is_us(["2 Locations"]))
        self.assertTrue(is_us([], "United States of America"))

    def test_jobright_feed(self):
        import datetime as dt
        from tracker.sources.pages import jobright_list
        readme = "\n".join([
            "| Company | Job Title | Location | Work Model | Date Posted |",
            "| ----- | --------- |  --------- | ---- | ------- |",
            "| **[Peak Energy](https://peakenergy.com)** | **[Mechanical Design Intern (Summer 2027)](https://jobright.ai/jobs/info/abc123?utm_campaign=1048&utm_source=git)** | Burlingame, CA, United States | On Site | Dec 29 |",
            "| ↳ | **[Cell Test Engineer Intern](https://jobright.ai/jobs/info/def456?utm_campaign=1048)** | Broomfield, CO | On Site | Dec 31 |",
            "| **[Other Co](https://x.com)** | **[Intern](https://jobright.ai/jobs/info/ghi789)** | Austin, TX | Remote | Jan 2 |",
        ])
        class H:
            def request(self, method, url, timeout=None, **kw):
                return FakeResp(text=readme)
        jobs = jobright_list({"id": "jobright", "url": "u"}, H(), [], today=dt.date(2027, 1, 2))
        self.assertEqual([(j.company, j.title, j.posted) for j in jobs], [
            ("Peak Energy", "Mechanical Design Intern (Summer 2027)", "2026-12-29"),
            ("Peak Energy", "Cell Test Engineer Intern", "2026-12-31"),
            ("Other Co", "Intern", "2027-01-02")])
        self.assertTrue(jobs[0].url.startswith("https://www.google.com/search?q="))
        self.assertIn("Peak%20Energy", jobs[0].url)
        self.assertEqual(jobs[0].extra["list_url"], "https://jobright.ai/jobs/info/abc123")
        self.assertEqual(jobs[1].job_id, "def456")

    def test_terms_and_html(self):
        self.assertEqual(season_pairs("Summer '27 or Fall 2027"), {"summer 2027", "fall 2027"})
        self.assertEqual(season_pairs("2027 Summer Intern"), {"summer 2027"})
        self.assertEqual(html_to_text("&lt;p&gt;A&lt;/p&gt;&lt;ul&gt;&lt;li&gt;B&lt;/li&gt;&lt;/ul&gt;"), "A\n\n- B")


if __name__ == "__main__":
    unittest.main()
