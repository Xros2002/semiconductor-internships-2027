"""Filtering and relevance scoring, driven by config/profile.toml."""
from __future__ import annotations

import re

from .models import Job

INTERN_RE = re.compile(r"\b(intern|interns|internship|internships|co-?op|coop)\b", re.I)

STATES = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas", "CA": "california",
    "CO": "colorado", "CT": "connecticut", "DE": "delaware", "FL": "florida", "GA": "georgia",
    "HI": "hawaii", "ID": "idaho", "IL": "illinois", "IN": "indiana", "IA": "iowa",
    "KS": "kansas", "KY": "kentucky", "LA": "louisiana", "ME": "maine", "MD": "maryland",
    "MA": "massachusetts", "MI": "michigan", "MN": "minnesota", "MS": "mississippi",
    "MO": "missouri", "MT": "montana", "NE": "nebraska", "NV": "nevada", "NH": "new hampshire",
    "NJ": "new jersey", "NM": "new mexico", "NY": "new york", "NC": "north carolina",
    "ND": "north dakota", "OH": "ohio", "OK": "oklahoma", "OR": "oregon", "PA": "pennsylvania",
    "RI": "rhode island", "SC": "south carolina", "SD": "south dakota", "TN": "tennessee",
    "TX": "texas", "UT": "utah", "VT": "vermont", "VA": "virginia", "WA": "washington",
    "WV": "west virginia", "WI": "wisconsin", "WY": "wyoming", "DC": "district of columbia",
}
_STATE_NAME_RE = re.compile(r"\b(" + "|".join(sorted(STATES.values(), key=len, reverse=True)) + r")\b", re.I)
# "Santa Clara, CA" or "US-CA-Santa Clara"; only trusted when no foreign country is named
_STATE_ABBR_RE = re.compile(r"(?:,\s*|\bUS[-\s])(" + "|".join(STATES) + r")(?:\b|-)")
_US_RE = re.compile(r"\b(united states|usa|puerto rico|guam|vereinigte staaten)\b|\bu\.s\.", re.I)
_US_EXACT_RE = re.compile(r"(?:^|[\s,(\-])US(?:$|[\s,)\-])")
_NON_US_RE = re.compile(
    r"\b(canada|ontario|quebec|british columbia|alberta|mexico|brazil|united kingdom|uk|england|"
    r"scotland|wales|ireland|germany|france|italy|spain|netherlands|belgium|switzerland|austria|"
    r"poland|czech|czechia|slovakia|slovenia|croatia|serbia|bulgaria|greece|sweden|finland|denmark|"
    r"norway|estonia|latvia|lithuania|luxembourg|malta|ukraine|israel|india|china|taiwan|japan|korea|"
    r"hong kong|macau|singapore|malaysia|philippines|vietnam|viet nam|thailand|indonesia|australia|"
    r"vereinigtes k\u00f6nigreich|vereinigtes konigreich|vereinigte arabische emirate|deutschland|schweden|d\u00e4nemark|"
    r"brasilien|mexiko|spanien|frankreich|italien|indien|kanada|\u00f6sterreich|schweiz|niederlande|belgien|"
    r"polen|rum\u00e4nien|tschechien|norwegen|finnland|t\u00fcrkei|saudi-arabien|katar|\u00e4gypten|s\u00fcdafrika|"
    r"australien|neuseeland|singapur|indonesien|philippinen|s\u00fcdkorea|kolumbien|argentinien|ungarn|"
    r"griechenland|irland|kroatien|kasachstan|russland|marokko|algerien|"
    r"new zealand|costa rica|argentina|chile|colombia|peru|uruguay|romania|hungary|portugal|turkey|"
    r"türkiye|egypt|morocco|tunisia|south africa|nigeria|kenya|uae|united arab emirates|saudi arabia|"
    r"qatar|pakistan|bangladesh|sri lanka|"
    # cities and regions where the listed companies hire abroad
    r"bangalore|bengaluru|hyderabad|chennai|pune|noida|gurgaon|gurugram|mumbai|delhi|kolkata|"
    r"ahmedabad|dholera|jagiroad|penang|kulim|johor|kuala lumpur|melaka|ipoh|batam|"
    r"nakhon ratchasima|korat|bangkok|ayutthaya|pathum thani|ho chi minh|hanoi|bac ninh|manila|"
    r"cebu|laguna|calamba|hsinchu|taichung|tainan|kaohsiung|taipei|shanghai|shenzhen|suzhou|wuxi|"
    r"beijing|chengdu|xi'?an|dalian|wuhan|tianjin|guangzhou|seoul|hwaseong|pyeongtaek|icheon|"
    r"cheongju|tokyo|osaka|kumamoto|yokohama|kyoto|hiroshima|munich|münchen|dresden|regensburg|"
    r"villach|eindhoven|veldhoven|delft|nijmegen|grenoble|crolles|rousset|cork|limerick|leixlip|"
    r"dublin|haifa|kiryat gat|jerusalem|herzliya|tel aviv|yokneam|migdal|toronto|ottawa|montreal|"
    r"vancouver|guadalajara|tijuana|juarez|monterrey|penang)\b",
    re.I,
)
# ISO country codes as job sites print them ("Bangalore,IND", "Nakhon Ratchasima, THA").
# Two-letter codes that are also US state abbreviations (CA, IN, DE, IL, ...) are left out.
_NON_US_CODE3_RE = re.compile(
    r"(?:^|[\s,;(\-])("
    r"IND|THA|MYS|SGP|CHN|TWN|KOR|JPN|DEU|GBR|IRL|ISR|NLD|BEL|FRA|ITA|ESP|CHE|AUT|POL|CZE|SVK|"
    r"SWE|FIN|DNK|NOR|PHL|VNM|IDN|AUS|NZL|CRI|ROU|HUN|PRT|TUR|CAN|MEX|BRA|ARG|CHL|COL|PER|HKG|"
    r"MAC|ARE|SAU|EGY|ZAF|UKR|HRV|SRB|BGR|GRC|EST|LVA|LTU|LUX|MLT|MAR|PAK|BGD|LKA)"
    r"(?=$|[\s,;)\-])"
)
_CANADA_RE = re.compile(r",\s*(ON|QC|BC|AB|MB|SK|NS|NB|NL|PE|YT|NT|NU)\s*,\s*(CA|CAN|Canada)\b")
_NON_US_CODE2_RE = re.compile(
    r"(?:^|[\s,;(\-])("
    r"TH|MY|SG|CN|TW|KR|JP|GB|IE|NL|FR|PH|VN|MX|BR|IT|ES|CH|AT|PL|CZ|SE|FI|DK|NO|AU|HK)"
    r"(?=$|[\s,;)\-])"
)
_SEASON_PAIR = re.compile(r"\b(spring|summer|fall|autumn|winter)\s*[-–/,]?\s*'?(20\d\d|\d\d)\b", re.I)
_PAIR_SEASON = re.compile(r"\b(20\d\d)\s*[-–/,]?\s*(spring|summer|fall|autumn|winter)\b", re.I)
_YEAR = re.compile(r"\b(20[2-3]\d)\b")

_PHD = re.compile(r"\bph\.?\s?d\b|\bdoctoral\b", re.I)
_MASTERS = re.compile(r"\b(m\.?s\.?|master'?s?|masters|m\.?eng|graduate|mba)\b", re.I)
# "Currently pursuing a Bachelor's degree", with no word of Master's or graduate study
_BS_STUDENT = re.compile(r"pursuing (?:an? )?(?:bachelor'?s?|b\.?s\.?|undergraduate|associate'?s?)\b", re.I)
_BACHELORS = re.compile(r"\b(b\.?s\.?|bachelor'?s?|bachelors|undergrad|undergraduate|b\.?tech)\b", re.I)


def _phrase_re(phrase: str) -> re.Pattern:
    tokens = re.split(r"[\s\-]+", phrase.lower().strip())
    body = r"[\s\-/]*".join(re.escape(t) for t in tokens)
    plural = "s?" if tokens[-1][-1:].isalpha() else ""
    return re.compile(r"(?<![a-z0-9])" + body + plural + r"(?![a-z0-9])")


def _compile(words):
    return [(w, _phrase_re(w)) for w in words]


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("’", "'").replace("‘", "'")).lower()


def season_pairs(text: str) -> set[str]:
    out = set()
    for season, year in _SEASON_PAIR.findall(text):
        y = year if len(year) == 4 else "20" + year
        out.add(f"{'fall' if season.lower() == 'autumn' else season.lower()} {y}")
    for year, season in _PAIR_SEASON.findall(text):
        out.add(f"{'fall' if season.lower() == 'autumn' else season.lower()} {year}")
    return out


def is_us(locations: list, country: str = ""):
    """True / False / None (unknown)."""
    c = (country or "").strip().lower()
    if c:
        if c in ("us", "usa", "united states", "united states of america", "u.s.", "u.s.a."):
            return True
        return False
    texts = [l for l in locations if l and l.strip()]
    if not texts:
        return None
    verdicts = []
    for t in texts:
        # explicit US markers win; then a foreign country in the country slot (the
        # last part) or a three-letter country code; then a US state abbreviation,
        # which beats foreign-sounding town names (Malta NY, Dublin CA, Vancouver WA)
        if _US_EXACT_RE.search(t) or _US_RE.search(t) or _STATE_NAME_RE.search(t):
            return True
        if _CANADA_RE.search(t):
            verdicts.append(True)    # "Toronto, ON, CA": a province, then Canada's code
            continue
        last = re.split(r"[,\-]", t.strip().rstrip(",;- "))[-1].strip()
        if _NON_US_CODE3_RE.search(t) or (last and (_NON_US_RE.search(last) or _NON_US_CODE2_RE.search(last))):
            verdicts.append(True)    # "Penang, MYS", "Dresden, DE, Germany"
            continue
        if _STATE_ABBR_RE.search(t):
            return True
        if _NON_US_RE.search(t) or _NON_US_CODE2_RE.search(t):
            verdicts.append(True)
            continue
        verdicts.append(False)
    return False if all(verdicts) else None


_LOC_FIELD = re.compile(r"\b(?:job\s+|work\s+|primary\s+)?locations?\s*[:|]\s*([^\n|]{3,100})", re.I)


def us_state(locations) -> str:
    """Two-letter US state of the first location that names one, else ""."""
    for t in locations or []:
        m = _STATE_ABBR_RE.search(t or "")
        if m:
            return m.group(1)
        m = _STATE_NAME_RE.search(t or "")
        if m:
            name = m.group(1).lower()
            return next((k for k, v in STATES.items() if v == name), "")
    return ""


def us_from_text(text: str):
    """Where a job is, judged from its description when the site gives no location:
    a "Location: ..." line if there is one, else which countries the opening names.
    True / False / None."""
    if not text:
        return None
    m = _LOC_FIELD.search(text)
    if m:
        v = is_us([m.group(1)])
        if v is not None:
            return v
    head = text[:3000]
    us = bool(_US_RE.search(head) or _STATE_NAME_RE.search(head) or _STATE_ABBR_RE.search(head))
    foreign = bool(_NON_US_RE.search(head) or _NON_US_CODE3_RE.search(head))
    if foreign != us:
        return us
    return None


class Matcher:
    def __init__(self, profile: dict):
        self.p = profile
        kw = profile["keywords"]
        self.strong = _compile(kw["strong"])
        self.medium = _compile(kw["medium"])
        self.exclude = _compile(profile["title"]["exclude"])
        self.always_exclude = _compile(profile["title"].get("always_exclude", []))
        fl = profile["flags"]
        self.flag_rules = [(label, _compile(words)) for label, words in fl.items()]
        sc = profile["scoring"]
        self.w = sc
        self.allowed_terms = {t.lower() for t in profile.get("allowed_terms", [])}
        self.allowed_years = {t.split()[-1] for t in self.allowed_terms}
        self.degree = profile.get("degree", "ms").lower()

    # ------------------------------------------------------------ title gate
    def title_gate(self, job: Job):
        """Cheap checks on title (and listed terms). Returns a reject reason or None."""
        title = _clean(job.title)
        if not INTERN_RE.search(title):
            return "not-intern"
        for w, r in self.always_exclude:
            if r.search(title):
                return f"title-excluded:{w}"
        positive = [w for w, r in self.strong + self.medium if r.search(title)]
        if not positive:
            for w, r in self.exclude:
                if r.search(title):
                    return f"title-excluded:{w}"
        reason = self._degree_reason(title)
        if reason:
            return reason
        pairs = season_pairs(title) | {_clean(t) for t in job.terms if t}
        pairs = {p.replace("autumn", "fall") for p in pairs}
        if pairs:
            if not pairs & self.allowed_terms:
                return "term:" + ",".join(sorted(pairs))
        else:
            years = set(_YEAR.findall(title))
            if years and not years & self.allowed_years:
                return "term:" + ",".join(sorted(years))
        return None

    def _degree_reason(self, title: str):
        phd, ms, bs = bool(_PHD.search(title)), bool(_MASTERS.search(title)), bool(_BACHELORS.search(title))
        if self.degree == "ms":
            if phd and not ms and not bs:
                return "degree:phd-only"
            if bs and not ms and not phd:
                return "degree:bachelors-only"
        elif self.degree == "bs":
            if (ms or phd) and not bs:
                return "degree:graduate-only"
        elif self.degree == "phd":
            if (bs or ms) and not phd:
                return "degree:not-phd"
        return None

    # ------------------------------------------------------------ location gate
    def location_ok(self, job: Job):
        if not self.p.get("us_only", True):
            return True
        return is_us(job.all_locations(), job.extra.get("country", ""))

    # ------------------------------------------------------------ full evaluation
    def evaluate(self, job: Job):
        """Score a job whose description (if any) is loaded. Sets tier/score/keywords/flags.
        Returns a reject reason or None."""
        where = self.location_ok(job)
        if where is None and self.p.get("us_only", True):
            where = us_from_text(job.description)
            if where is False:
                job.extra["location_from_description"] = True
        if where is False:
            return "not-us"
        title = _clean(job.title)
        desc = _clean(job.description)

        stale = season_pairs(desc)
        if stale and not stale & self.allowed_terms and all(int(p[-4:]) < min(map(int, self.allowed_years)) for p in stale):
            return "term:stale-description"

        t_strong = [w for w, r in self.strong if r.search(title)]
        t_medium = [w for w, r in self.medium if r.search(title)]
        d_strong = [w for w, r in self.strong if w not in t_strong and r.search(desc)]
        d_medium = [w for w, r in self.medium if w not in t_medium and r.search(desc)]
        w = self.w
        title_only = job.extra.get("title_only") or not desc
        score = w["strong_title"] * len(t_strong) + w["medium_title"] * len(t_medium)
        if not title_only:
            score += min(w["desc_cap"], w["strong_desc"] * len(d_strong) + w["medium_desc"] * len(d_medium))
        job.score = round(score, 1)
        job.keywords = t_strong + t_medium + d_strong[:8] + d_medium[:6]

        if title_only:
            job.tier = "Strong" if t_strong else ("Possible" if t_medium else "Low")
        elif score >= w["strong_tier"]:
            job.tier = "Strong"
        elif score >= w["possible_tier"]:
            job.tier = "Possible"
        else:
            job.tier = "Low"

        flags = []
        blob = f"{title} {desc}"
        for label, rules in self.flag_rules:
            if any(r.search(blob) for _, r in rules):
                flags.append(label)
        sp = (job.extra.get("sponsorship") or "").lower()
        if "citizenship" in sp and "US citizenship / clearance" not in flags:
            flags.append("US citizenship / clearance")
        if sp.startswith("no sponsorship") and "no visa sponsorship" not in flags:
            flags.append("no visa sponsorship")
        if title_only:
            flags.append("matched on title only")
        if job.extra.get("feed_note"):
            flags.append(job.extra["feed_note"])
        if where is None:
            flags.append("location not shown – check it's in the US")
        if self.degree == "ms" and _BS_STUDENT.search(desc or "") and not _MASTERS.search(desc or ""):
            flags.append("asks for Bachelor's students only")
        job.flags = flags
        return None
