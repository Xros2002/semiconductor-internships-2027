# Internship tracker (semiconductor & hardware)

Polls ~38 company career sites (Workday, Oracle, SmartRecruiters, Greenhouse,
Eightfold, AMD's site, amazon.jobs, SuccessFactors) plus the Simplify community
list, keeps US mechanical / thermal / packaging / manufacturing internships for
Summer 2027, Fall 2027 and Winter 2027, and emails you each new match.

## How it works

1. **List**: every enabled source in `config/sources.toml` is searched for "intern" and "co-op".
2. **Cheap filters** (title and listed location): must be an internship; skips software,
   firmware, electrical, finance, etc. unless the title also names a mechanical/thermal
   keyword; skips Bachelor's-only and PhD-only postings; skips other terms (e.g. Spring 2027,
   anything 2026); US only.
3. **New postings only**: anything already in `data/seen.json` is ignored.
4. **Description + score**: for new postings the full job description is fetched and scored
   against `config/profile.toml`. Strong / Possible matches are emailed; Low ones are logged.
5. **Flags** (shown, never filtered): US citizenship or clearance, export-control screening,
   "no visa sponsorship".
6. **State** is committed back to the repo: `data/jobs.csv` (your tracker),
   `data/jds/*.md` (each match's job description, used for resume tailoring),
   `data/seen.json`, `data/health.json`.

The first scan sends one "tracker is live" email listing every matching role open right now.
After that you only hear about new postings. A source that fails 3 runs in a row triggers
one notice; so does its recovery.

## Setup (about 10 minutes)

1. **Create a repository** on GitHub, e.g. `internship-tracker`, private.
   (Private: 2,000 free Actions minutes a month, enough for a run every 30 minutes.
   Public: unlimited minutes, so you can poll every 15 minutes, but anyone can see `jobs.csv`.)
2. **Push these files** to it (or let Claude push them once the repo is attached to the chat).
3. **Sender account + app password**: use a separate Gmail account just for sending alerts, so
   your main account's credentials never sit in GitHub. On that account, turn on 2-Step
   Verification, then create an app password at https://myaccount.google.com/apppasswords
   (name it "internship tracker").
4. **Secrets**: repo → Settings → Secrets and variables → Actions → New repository secret:
   - `GMAIL_USER`: the sender account's address
   - `GMAIL_APP_PASSWORD`: the sender account's 16-character app password
   - `ALERT_TO`: the inbox that should receive alerts (e.g. your main Gmail); defaults to `GMAIL_USER`
5. **Allow pushes**: Settings → Actions → General → Workflow permissions → "Read and write".
6. **Test the sources**: Actions → "Internship scan" → Run workflow → mode `check`.
   The run summary lists every source as ok / FAIL with how many intern postings it saw.
   `check` sends no email and saves nothing.
7. **Go live**: Run workflow → mode `scan`. You get the baseline email; the schedule takes over.

## Day to day

- **Tracker**: `data/jobs.csv` has every match with a `status` column (starts as `new`).
- **Add a company**: copy a block of the same type in `config/sources.toml`, then run `check`.
- **Change keywords**: edit `config/profile.toml`, then run `rescore` to re-score open postings;
  anything posted in the last 5 days that now qualifies is emailed.
- **Catch up**: run mode `recent` to get one email listing every matching role posted in the
  last 5 days.
- **How fresh**: alerts only carry roles the site dates today or yesterday and that the tracker had
  not seen before; a company's first look lists roles from the last 5 days. Both limits are under
  `[freshness]` in `config/profile.toml`.
- **Speed**: edit the `cron` line in `.github/workflows/scan.yml`. GitHub can delay scheduled
  runs by several minutes at busy times.

## Run locally

```
pip install requests
python -m tracker check          # test sources
python -m tracker scan --dry-run # writes out/digest.html instead of emailing, saves nothing
python -m unittest discover tests
```
