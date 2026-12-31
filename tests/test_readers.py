"""Offline tests for the readers in tracker/sources/extra.py: each is fed a
response shaped like the real site's and must return the exact posting links."""
from __future__ import annotations

import json
import unittest

from tracker.net import FetchError
from tracker.sources import ADAPTERS
from tracker.sources import extra


class R:
    def __init__(self, data=None, text=None, status=200, url=""):
        self._data, self.status_code, self.url = data, status, url
        self.text = text if text is not None else json.dumps(data)
        self.headers = {}

    def json(self):
        return self._data if self._data is not None else json.loads(self.text)


class Web:
    """Routes (method, url-substring) -> response; records every call."""

    def __init__(self, routes):
        self.routes, self.calls, self.headers = routes, [], {}

    def request(self, method, url, timeout=None, **kw):
        self.calls.append((method, url, kw))
        for (m, part), resp in self.routes.items():
            if m == method and part in url:
                return resp(url, kw) if callable(resp) else resp
        return R({"error": "not found"}, status=404)


def src(**kw):
    return {"id": "x", "company": "Co", **kw}


class Readers(unittest.TestCase):
    def test_every_type_is_registered(self):
        for t in ("workable", "rippling", "ukg", "paylocity", "dayforce", "talentbrew", "ttc",
                  "brassring", "csod", "dejobs", "tesla", "links"):
            self.assertIn(t, ADAPTERS)

    def test_workable(self):
        page1 = {"total": 2, "nextPage": "t2", "results": [
            {"shortcode": "23C41F91C3", "title": "Battery Engineering Intern", "published": "2026-12-28T10:00:00Z",
             "location": {"city": "Berkeley", "region": "California", "country": "United States", "countryCode": "US"}}]}
        page2 = {"results": [{"shortcode": "AB12", "title": "Chemist", "published": "2026-11-01T00:00:00Z",
                              "location": {"city": "Toronto", "country": "Canada", "countryCode": "CA"}}]}
        web = Web({("POST", "/api/v3/accounts/anthro/jobs"):
                   lambda u, kw: R(page2 if kw["json"].get("token") == "t2" else page1),
                   ("GET", "/api/v2/accounts/anthro/jobs/23C41F91C3"): R({"description": "<p>Cell testing</p>",
                                                                          "requirements": "<p>MS students</p>"})})
        jobs = extra.workable_list(src(account="anthro"), web, ["intern"])
        self.assertEqual([j.url for j in jobs], ["https://apply.workable.com/anthro/j/23C41F91C3/",
                                                 "https://apply.workable.com/anthro/j/AB12/"])
        self.assertEqual((jobs[0].location, jobs[0].posted, jobs[0].extra["country"]),
                         ("Berkeley, California, United States", "2026-12-28", "US"))
        extra.workable_detail(src(account="anthro"), web, jobs[0])
        self.assertIn("Cell testing", jobs[0].description)

    def test_workable_falls_back_to_widget(self):
        web = Web({("GET", "/api/v1/widget/accounts/crg"): R({"jobs": [
            {"shortcode": "8C6BAEB41F", "title": "Materials Engineering Intern", "published_on": "2026-12-20",
             "city": "Dayton", "state": "Ohio", "country": "United States"}]})})
        jobs = extra.workable_list(src(account="crg"), web, [])
        self.assertEqual((jobs[0].url, jobs[0].location), ("https://apply.workable.com/crg/j/8C6BAEB41F/",
                                                          "Dayton, Ohio, United States"))

    def test_rippling(self):
        web = Web({("GET", "/board/lilac-solutions/jobs/8d7d"): R({"description": {"company": "<p>Lithium</p>",
                                                                                   "role": "<p>Run skids</p>"},
                                                                   "createdOn": "2026-12-27T00:00:00Z"}),
                   ("GET", "/board/lilac-solutions/jobs"): R([
                       {"uuid": "8d7d7543-274b-4530-b437-3c1412642cf7", "name": "Process Engineer Intern",
                        "url": "https://ats.rippling.com/lilac-solutions/jobs/8d7d7543-274b-4530-b437-3c1412642cf7",
                        "workLocation": {"label": "Oakland, CA"}}])})
        jobs = extra.rippling_list(src(board="lilac-solutions"), web, [])
        self.assertEqual((jobs[0].title, jobs[0].location), ("Process Engineer Intern", "Oakland, CA"))
        self.assertTrue(jobs[0].url.endswith("/jobs/8d7d7543-274b-4530-b437-3c1412642cf7"))
        extra.rippling_detail(src(board="lilac-solutions"), web, jobs[0])
        self.assertEqual(jobs[0].posted, "2026-12-27")
        self.assertIn("Run skids", jobs[0].description)

    def test_ukg(self):
        base = "https://recruiting2.ultipro.com/PRO1047PROTI/JobBoard/e33a1c2e-8d7a-4008-851e-f7bd1d7bf788"
        opp = {"Id": "0a47336f-c891-4e7a-9972-da587c182127", "Title": "Thermal Engineering Co-op",
               "PostedDate": "2026-12-29T15:00:00.000Z", "BriefDescription": "Battery pack thermal",
               "Locations": [{"Address": {"City": "Greenville", "State": {"Code": "SC"}, "Country": {"Code": "USA"}}}]}
        web = Web({("GET", "/?q=&o=postedDateDesc"): R(text='<input name="__RequestVerificationToken" value="tok1" />'),
                   ("POST", "/JobBoardView/LoadSearchResults"): R({"opportunities": [opp], "totalCount": 1}),
                   ("GET", "OpportunityDetail"): R(text='<script>x({"Description":"\\u003cp\\u003eDesign cold plates\\u003c/p\\u003e"})</script>')})
        s = src(tenant="PRO1047PROTI", board="e33a1c2e-8d7a-4008-851e-f7bd1d7bf788")
        jobs = extra.ukg_list(s, web, [])
        self.assertEqual(jobs[0].url, f"{base}/OpportunityDetail?opportunityId=0a47336f-c891-4e7a-9972-da587c182127")
        self.assertEqual((jobs[0].location, jobs[0].posted, jobs[0].extra["country"]),
                         ("Greenville, SC, USA", "2026-12-29", "US"))
        post = [c for c in web.calls if c[0] == "POST"][0]
        self.assertEqual(post[2]["headers"]["X-RequestVerificationToken"], "tok1")
        extra.ukg_detail(s, web, jobs[0])
        self.assertIn("Design cold plates", jobs[0].description)

    def test_ukg_finds_its_board(self):
        web = Web({("GET", "/AMS1003AMSII/JobBoard/?"): R({}),
                   ("GET", "/AMS1003AMSII/JobBoard/"): R(text='<a href="/AMS1003AMSII/JobBoard/11111111-2222-3333-4444-555555555555/?q=">Jobs</a>'),
                   ("POST", "LoadSearchResults"): R({"opportunities": [], "totalCount": 0})})
        extra.ukg_list(src(tenant="AMS1003AMSII"), web, [])
        self.assertIn("/JobBoard/11111111-2222-3333-4444-555555555555/JobBoardView", [c for c in web.calls if c[0] == "POST"][0][1])

    def test_paylocity_from_a_seed_job(self):
        guid = "a1b2c3d4-e5f6-4711-8899-aabbccddeeff"
        page = ('<script>window.pageData = {"Jobs": [{"JobId": 4619091, "JobTitle": "Engineering Assistant (Intern)",'
                ' "PublishedDate": "2026-12-22T00:00:00", "JobLocation": {"City": "Auburn Hills", "State": "MI",'
                ' "Country": "USA"}}]};</script>')
        web = Web({("GET", "/Recruiting/Jobs/Details/4619091"): R(text=f'<a href="/Recruiting/Jobs/All/{guid}/FEV">All</a>'),
                   ("GET", f"/recruiting/jobs/All/{guid}"): R(text=page)})
        jobs = extra.paylocity_list(src(seed_jobs=[4619091]), web, [])
        self.assertEqual((jobs[0].url, jobs[0].location, jobs[0].posted),
                         ("https://recruiting.paylocity.com/Recruiting/Jobs/Details/4619091", "Auburn Hills, MI, USA",
                          "2026-12-22"))

    def test_paylocity_without_an_id_says_what_to_add(self):
        with self.assertRaises(FetchError):
            extra.paylocity_list(src(seed_jobs=[1]), Web({}), [])

    def test_dayforce(self):
        web = Web({("GET", "/api/auth/csrf"): R({"csrfToken": "c5rf"}),
                   ("POST", "/api/geo/zahgroup/jobposting/search"): R({"maxCount": 1, "jobPostings": [
            {"jobPostingId": 8550, "jobTitle": "Manufacturing Engineer Intern", "postingStartTimestampUTC": "2026-12-14T07:00:00+00:00",
             "postingLocations": [{"cityName": "Mansfield", "stateCode": "TX", "isoCountryCode": "US"}]}]})})
        jobs = extra.dayforce_list(src(namespace="zahgroup"), web, [])
        self.assertEqual((jobs[0].url, jobs[0].location, jobs[0].posted),
                         ("https://jobs.dayforcehcm.com/en-US/zahgroup/CANDIDATEPORTAL/jobs/8550", "Mansfield, TX, US",
                          "2026-12-14"))
        post = [c for c in web.calls if c[0] == "POST"][0]
        self.assertEqual(post[2]["headers"]["X-CSRF-Token"], "c5rf")

    def test_dayforce_old_portal(self):
        page = ('<a href="/CandidatePortal/en-US/zahgroup/Posting/View/7677">Engineering Intern</a>'
                '<div>Mansfield, TX, USA</div><div>Posted Dec 18, 2026</div>')
        web = Web({("GET", "Search?page=1"): R(text=page), ("GET", "Search?page=2"): R(text="")})
        jobs = extra.dayforce_list(src(namespace="zahgroup", portal_host="us242.dayforcehcm.com"), web, [])
        self.assertEqual((jobs[0].url, jobs[0].posted),
                         ("https://us242.dayforcehcm.com/CandidatePortal/en-US/zahgroup/Posting/View/7677", "Dec 18, 2026"))

    def test_talentbrew(self):
        frag = ('<section id="search-results-list"><ul><li><a href="/en/job/seymour/intern/3091/47582346112" '
                'data-job-id="47582346112"><h2>Engineering Intern</h2><span class="job-location">Seymour, Indiana</span>'
                '<span class="job-date-posted">12/18/2026</span></a></li></ul></section>')
        web = Web({("GET", "CurrentPage=1"): R({"results": frag}), ("GET", "CurrentPage=2"): R({"results": ""})})
        jobs = extra.talentbrew_list(src(host="jobs.veolia.com", prefix="/en"), web, ["intern"])
        self.assertEqual((jobs[0].url, jobs[0].title, jobs[0].location, jobs[0].posted),
                         ("https://jobs.veolia.com/en/job/seymour/intern/3091/47582346112", "Engineering Intern",
                          "Seymour, Indiana", "12/18/2026"))

    def test_ttc(self):
        page = ('<div class="jobs-section__item"><a href="https://parkercareers.ttcportals.com/jobs/18609376-engineer-intern">'
                'Engineer Intern</a><div>USA MANITOWOC WI HPD</div></div>')
        web = Web({("GET", "/search/jobs?q=intern&page=1"): R(text=page), ("GET", "/search/jobs?q=intern&page=2"): R(text="")})
        jobs = extra.ttc_list(src(host="parkercareers.ttcportals.com"), web, ["intern"])
        self.assertEqual((jobs[0].job_id, jobs[0].url, jobs[0].location),
                         ("18609376", "https://parkercareers.ttcportals.com/jobs/18609376-engineer-intern",
                          "USA MANITOWOC WI HPD"))
        web.routes[("GET", "/jobs/18609376")] = R(text="<main><p>Location : USA MANITOWOC WI HPD</p><p>Posted : Dec 16, 2026</p></main>")
        extra.ttc_detail(src(host="parkercareers.ttcportals.com"), web, jobs[0])
        self.assertEqual(jobs[0].posted, "Dec 16, 2026")

    def test_brassring(self):
        home = ('<input name="__RequestVerificationToken" type="hidden" value="rv-tok" />'
                '<input type="hidden" id="CookieValue" value="ENC" />')
        reply = {"JobsCount": 1, "Jobs": {"Job": [{"Link": "https://sjobs.brassring.com/...&PageType=JobDetails&jobid=3403842",
                                                   "Questions": [{"QuestionName": "jobtitle", "Value": "Process Engineering Intern"},
                                                                 {"QuestionName": "formtext8", "Value": "Decatur      "},
                                                                 {"QuestionName": "formtext9", "Value": "IL - Illinois "},
                                                                 {"QuestionName": "lastupdated", "Value": "20-Dec-2026"},
                                                                 {"QuestionName": "jobdescription", "Value": "<p>Plant process work</p>"}]}]}}
        web = Web({("GET", "/Home/Home?partnerid=25416"): R(text=home), ("POST", "/Ajax/MatchedJobs"): R(reply)})
        jobs = extra.brassring_list(src(partnerid=25416, siteid=5998), web, ["intern"])
        self.assertEqual((jobs[0].job_id, jobs[0].title, jobs[0].location, jobs[0].posted),
                         ("3403842", "Process Engineering Intern", "Decatur, IL - Illinois", "20-Dec-2026"))
        self.assertIn("jobid=3403842", jobs[0].url)
        post = [c for c in web.calls if c[0] == "POST"][0]
        self.assertEqual((post[2]["headers"]["RFT"], post[2]["json"]["encryptedsessionvalue"], post[2]["json"]["Keyword"]),
                         ("rv-tok", "ENC", "intern"))
        self.assertIn("Plant process work", jobs[0].description)

    def test_csod(self):
        home = '<script>csod.context = {"token":"T0K","endpoints":{"cloud":"https://us.api.csod.com/"}};</script>'
        reply = {"data": {"totalCount": 1, "requisitions": [
            {"requisitionId": 72500, "displayJobTitle": "Kohler Intern - Accelerated Engineering",
             "postingEffectiveDate": "2026-12-15T00:00:00", "locations": [{"city": "Kohler", "state": "WI", "country": "US"}]}]}}
        web = Web({("GET", "/ux/ats/careersite/1/home"): R(text=home),
                   ("POST", "us.api.csod.com/rec-job-search/external/jobs"): R(reply)})
        jobs = extra.csod_list(src(tenant="kohler", site_id=1), web, ["intern"])
        self.assertEqual(jobs[0].url, "https://kohler.csod.com/ux/ats/careersite/1/home/requisition/72500?c=kohler")
        self.assertEqual([c for c in web.calls if c[0] == "POST"][0][2]["headers"]["Authorization"], "Bearer T0K")

    def test_dejobs(self):
        reply = {"pagination": {"has_more_pages": False}, "jobs": [
            {"guid": "970F26D067254D94B262D7E3AD4F0E09", "title_exact": "Mechanical Engineering Intern (Raleigh)",
             "title_slug": "mechanical-engineering-intern-raleigh", "location_exact": "Raleigh, NC",
             "country_short_exact": "USA", "date_new": "2026-10-09T16:36:28Z", "description": "**Description** HVAC design"},
            {"guid": "8D8B562C48324398A1A51362B71CC38C", "title_exact": "Mechanical Engineering Intern (Minneapolis)",
             "title_slug": "mechanical-engineering-intern-minneapolis", "location_exact": "Minneapolis/St Paul, MN",
             "country_short_exact": "USA", "date_new": "2026-10-09T16:36:28Z"}]}
        web = Web({("GET", "/api/v1/solr/search?q=intern&page=1"): R(reply)})
        jobs = extra.dejobs_list(src(host="burnsmcd.jobs"), web, ["intern"])
        self.assertEqual([j.url for j in jobs], [
            "https://burnsmcd.jobs/raleigh-nc/mechanical-engineering-intern-raleigh/970F26D067254D94B262D7E3AD4F0E09/job/",
            "https://burnsmcd.jobs/minneapolisst-paul-mn/mechanical-engineering-intern-minneapolis/8D8B562C48324398A1A51362B71CC38C/job/"])
        self.assertEqual((jobs[0].posted, jobs[0].extra["country"]), ("2026-10-09", "US"))
        self.assertTrue(jobs[0].detail_loaded)

    def test_tesla(self):
        web = Web({("GET", "cua-api/apps/careers/state"): R({"lookup": {"locations": {"5": "Fremont, California"}},
                                                             "listings": [{"id": "251234", "t": "Thermal Engineering Intern, Cell",
                                                                           "l": 5}]})})
        jobs = extra.tesla_list(src(), web, [])
        self.assertEqual((jobs[0].url, jobs[0].location),
                         ("https://www.tesla.com/careers/search/job/thermal-engineering-intern-cell-251234", "Fremont, California"))

    def test_links(self):
        page = ('<a href="/jobslisting/thermal-fluids-development-engineer/">Thermal Fluids Development Engineer</a>'
                '<a href="/jobslisting/thermal-fluids-development-engineer/">Apply</a><a href="/about/">About us</a>')
        web = Web({("GET", "gtisoft.com/careers"): R(text=page)})
        jobs = extra.links_list(src(url="https://www.gtisoft.com/careers/", pattern=r"/jobslisting/([^/]+)/"), web, [])
        self.assertEqual([(j.job_id, j.url) for j in jobs],
                         [("thermal-fluids-development-engineer", "https://www.gtisoft.com/jobslisting/thermal-fluids-development-engineer/")])

    def test_avature_student_list_and_posted_since(self):
        from tracker.sources import more
        row = ('<h3><a href="https://jobs.omterra.com/en_US/CareersMarketplace/FolderDetail/'
               'Turbine-Blades-Vanes-US-Intern-Summer-2027/309249">Turbine Blades &amp; Vanes US Intern - Summer 2027</a></h3>'
               '<span class="list-item-location">Orlando, Florida, United States</span>'
               '<span>Date Posted: 14-Dec-2026</span>')
        web = Web({("GET", "folderOffset=0"): R(text=row), ("GET", "folderOffset=20"): R(text="")})
        s = src(host="jobs.omterra.com", base="en_US", list_path="CareersMarketplace/searchJobsStudents")
        jobs = more.avature_list(s, web, ["intern"])
        self.assertEqual((jobs[0].job_id, jobs[0].posted), ("309249", "14-Dec-2026"))
        self.assertIn("folderRecordsPerPage=20&folderOffset=0", web.calls[0][1])
        self.assertEqual(more._av_posted("<dt>Posted since</dt><dd>08-Sep-2026</dd>"), "08-Sep-2026")
        from tracker.models import Job
        j = Job(source="x", company="Siemens", job_id="520722", title="Manufacturing Engineering Intern",
                url="https://jobs.siemens.com/en_US/externaljobs/JobDetail/520722", location="Raleigh")
        page = ('<main><dt>Posted since</dt><dd>08-Sep-2026</dd><span>Location(s)</span>'
                '<ul><li>Raleigh - North Carolina - United States of America</li></ul><p>About</p></main>')
        more.avature_detail(src(), Web({("GET", "JobDetail/520722"): R(text=page)}), j)
        self.assertEqual((j.posted, j.location), ("08-Sep-2026", "Raleigh - North Carolina - United States of America"))


if __name__ == "__main__":
    unittest.main()
