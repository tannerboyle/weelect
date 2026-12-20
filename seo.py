"""Technical SEO helpers for weelect.org: canonical base URL, verification tags, IndexNow key,
JSON-LD (structured data) and per-URL sitemap lastmod dates.

Everything here is built only from data the site already has. JSON-LD never adds a fact that is not
already in data/ or on the page, and sitemap dates come from real data/commit dates, never "today".
"""
import datetime
import json
import os
import re
import subprocess
from urllib.parse import urlsplit, urlunsplit
import slugs

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")


# ---------------------------------------------------------------- base URL
def normalize_site_url(value, default="https://weelect.org"):
    """Lowercase scheme and host, drop a trailing slash. 'HTTPS://WEELECT.ORG/' -> 'https://weelect.org'.
    A path (rare: a site served under a sub-path) keeps its case, since paths are case-sensitive."""
    v = (value or "").strip() or default
    p = urlsplit(v)
    if not p.scheme or not p.netloc:   # e.g. "weelect.org" with no scheme
        p = urlsplit("https://" + v.lstrip("/"))
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), "", ""))


# ---------------------------------------------------------------- Google Search Console
def google_site_verification(value=None):
    """Content for <meta name="google-site-verification">, from GOOGLE_SITE_VERIFICATION.
    Accepts either the bare code or the whole <meta ...> tag Google shows (people often paste that)."""
    v = (os.environ.get("GOOGLE_SITE_VERIFICATION", "") if value is None else value).strip()
    m = re.search(r'content\s*=\s*["\']([^"\']+)["\']', v)
    if m:
        v = m.group(1).strip()
    return v if re.fullmatch(r"[A-Za-z0-9_\-]{10,100}", v) else ""


# ---------------------------------------------------------------- IndexNow
# The IndexNow key is public by design: search engines fetch it from https://weelect.org/<key>.txt to confirm
# that whoever pings them controls the site. INDEXNOW_KEY in the environment overrides this committed default.
DEFAULT_INDEXNOW_KEY = "2e7d883de896a852b20070500be52d90"


def indexnow_key(value=None):
    v = (os.environ.get("INDEXNOW_KEY", "") if value is None else value).strip() or DEFAULT_INDEXNOW_KEY
    # IndexNow spec: 8-128 characters, a-z A-Z 0-9 and dashes.
    return v if re.fullmatch(r"[A-Za-z0-9\-]{8,128}", v) else DEFAULT_INDEXNOW_KEY


# ---------------------------------------------------------------- JSON-LD
def jsonld_script(obj):
    """<script type="application/ld+json"> body. '<', '>' and '&' are escaped so data can never close the tag."""
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return s.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def site_jsonld(site_url):
    """Organization + WebSite for the home page. Facts from the footer: We Elect, published by Brunner Creative LLC."""
    return {"@context": "https://schema.org", "@graph": [
        {"@type": "Organization", "@id": site_url + "/#organization", "name": "We Elect", "url": site_url + "/",
         "logo": site_url + "/static/og-default.png",
         "parentOrganization": {"@type": "Organization", "name": "Brunner Creative LLC"}},
        {"@type": "WebSite", "@id": site_url + "/#website", "name": "We Elect", "url": site_url + "/",
         "inLanguage": "en-US", "publisher": {"@id": site_url + "/#organization"}},
    ]}


def _party_org(party):
    p = (party or "").strip().lower()
    if p.startswith("democrat"):
        return {"@type": "Organization", "name": "Democratic Party"}
    if p.startswith("republican"):
        return {"@type": "Organization", "name": "Republican Party"}
    return None   # independents, other parties, nonpartisan or unknown: say nothing rather than guess


_CONGRESS = {"@type": "GovernmentOrganization", "name": "United States Congress", "url": "https://www.congress.gov/"}
_FED_CHAMBERS = {
    "sen": {"@type": "GovernmentOrganization", "name": "United States Senate", "url": "https://www.senate.gov/", "parentOrganization": _CONGRESS},
    "rep": {"@type": "GovernmentOrganization", "name": "United States House of Representatives", "url": "https://www.house.gov/", "parentOrganization": _CONGRESS},
}

# Official names of state legislatures (and the D.C. Council / Puerto Rico Legislative Assembly).
LEGISLATURES = {
    "AL": "Alabama Legislature", "AK": "Alaska Legislature", "AZ": "Arizona State Legislature", "AR": "Arkansas General Assembly",
    "CA": "California State Legislature", "CO": "Colorado General Assembly", "CT": "Connecticut General Assembly",
    "DE": "Delaware General Assembly", "DC": "Council of the District of Columbia", "FL": "Florida Legislature",
    "GA": "Georgia General Assembly", "HI": "Hawaii State Legislature", "ID": "Idaho Legislature", "IL": "Illinois General Assembly",
    "IN": "Indiana General Assembly", "IA": "Iowa General Assembly", "KS": "Kansas Legislature", "KY": "Kentucky General Assembly",
    "LA": "Louisiana State Legislature", "ME": "Maine Legislature", "MD": "Maryland General Assembly", "MA": "Massachusetts General Court",
    "MI": "Michigan Legislature", "MN": "Minnesota Legislature", "MS": "Mississippi Legislature", "MO": "Missouri General Assembly",
    "MT": "Montana Legislature", "NE": "Nebraska Legislature", "NV": "Nevada Legislature", "NH": "New Hampshire General Court",
    "NJ": "New Jersey Legislature", "NM": "New Mexico Legislature", "NY": "New York State Legislature",
    "NC": "North Carolina General Assembly", "ND": "North Dakota Legislative Assembly", "OH": "Ohio General Assembly",
    "OK": "Oklahoma Legislature", "OR": "Oregon Legislative Assembly", "PA": "Pennsylvania General Assembly",
    "PR": "Legislative Assembly of Puerto Rico", "RI": "Rhode Island General Assembly", "SC": "South Carolina General Assembly",
    "SD": "South Dakota Legislature", "TN": "Tennessee General Assembly", "TX": "Texas Legislature", "UT": "Utah State Legislature",
    "VT": "Vermont General Assembly", "VA": "Virginia General Assembly", "WA": "Washington State Legislature",
    "WV": "West Virginia Legislature", "WI": "Wisconsin Legislature", "WY": "Wyoming Legislature",
}


def _absolute(site_url, u):
    if not u:
        return None
    return site_url + u if u.startswith("/") else u


def _dedupe(urls):
    out = []
    for u in urls:
        if u and u.startswith("https://") and u not in out:
            out.append(u)
    return out


def fed_person_jsonld(site_url, leg, summary, social):
    """Person for a member of Congress, from unitedstates/congress-legislators (+ its social-media file)."""
    t = leg["terms"][-1]
    ids = leg.get("id", {})
    url = site_url + (slugs.path_for("fed", ids["bioguide"]) or f"/official/fed/{ids['bioguide']}")
    same = [t.get("url"), f"https://bioguide.congress.gov/search/bio/{ids['bioguide']}"]
    if ids.get("wikipedia"): same.append("https://en.wikipedia.org/wiki/" + ids["wikipedia"].replace(" ", "_"))
    if ids.get("wikidata"): same.append("https://www.wikidata.org/wiki/" + ids["wikidata"])
    if ids.get("ballotpedia"): same.append("https://ballotpedia.org/" + ids["ballotpedia"].replace(" ", "_"))
    if social.get("twitter"): same.append("https://x.com/" + social["twitter"])
    if social.get("facebook"): same.append("https://www.facebook.com/" + social["facebook"])
    if social.get("youtube"):
        yt = social["youtube"]
        same.append("https://www.youtube.com/" + ("channel/" + yt if re.fullmatch(r"UC[\w-]{22}", yt) else yt))
    p = {"@context": "https://schema.org", "@type": "Person", "@id": url + "#person", "name": summary["name"],
         "jobTitle": summary["office"], "url": url}
    if summary.get("photo"): p["image"] = _absolute(site_url, summary["photo"])
    chamber = _FED_CHAMBERS.get(t.get("type"))
    if chamber: p["memberOf"] = chamber
    party = _party_org(t.get("party"))
    if party: p["affiliation"] = party
    sa = _dedupe(same)
    if sa: p["sameAs"] = sa
    return p


def state_person_jsonld(site_url, person, summary):
    """Person for a state legislator, D.C. councilmember or mayor, from Open States / our verified local data."""
    role = person["roles"][0]
    url = site_url + (slugs.path_for("st", person["id"]) or f"/official/st/{person['id']}")
    title = summary["office"]
    leg = LEGISLATURES.get(person.get("state"))
    if role["type"] == "legislature" and title == "legislature":   # unknown unicameral body: say what they belong to
        title = f"Member of the {leg}" if leg else None
    p = {"@context": "https://schema.org", "@type": "Person", "@id": url + "#person", "name": person["name"], "url": url}
    if title: p["jobTitle"] = title
    if summary.get("photo", "") and str(summary["photo"]).startswith(("https://", "/")): p["image"] = _absolute(site_url, summary["photo"])
    if role["type"] in ("upper", "lower", "legislature") and leg:
        p["memberOf"] = {"@type": "GovernmentOrganization", "name": leg}
    party = _party_org(person.get("party"))
    if party: p["affiliation"] = party
    sa = _dedupe(list(person.get("links") or [])[:3] + [person.get("ballotpedia")])
    if sa: p["sameAs"] = sa
    return p


def measure_faq_jsonld(site_url, it):
    """FAQPage built only from the measure's own visible Q&A content (yes/no meaning, what it does, cost).
    Answers are the same sentences shown on the page."""
    name = f"{it['state_name']} {it['label']}"
    qa = []
    if it.get("summary"): qa.append((f"What does {name} do?", it["summary"]))
    if it.get("yes"): qa.append((f"What does a yes vote on {name} mean?", it["yes"]))
    if it.get("no"): qa.append((f"What does a no vote on {name} mean?", it["no"]))
    if (it.get("fiscal") or {}).get("text"): qa.append((f"What would {name} cost?", it["fiscal"]["text"]))
    if len(qa) < 2:
        return None
    url = f"{site_url}/measures/{it['id']}"
    return {"@context": "https://schema.org", "@type": "FAQPage", "@id": url + "#faq", "url": url,
            "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]}


# ---------------------------------------------------------------- sitemap lastmod
LASTMOD_FILE = os.path.join(DATA, "lastmod.json")


def _iso(d):
    if not d:
        return None
    try:
        return datetime.date.fromisoformat(str(d)[:10]).isoformat()
    except ValueError:
        return None


def newest(*dates):
    ds = [x for x in (_iso(d) for d in dates) if x]
    return max(ds) if ds else None


_LASTMOD = None


def lastmod_doc():
    """data/lastmod.json, written by scripts/build_lastmod.py from git history: the last commit date for each
    source file and for each item (measure / vote / finance entry) whose content actually changed."""
    global _LASTMOD
    if _LASTMOD is None:
        try:
            with open(LASTMOD_FILE) as f:
                _LASTMOD = json.load(f)
        except (OSError, ValueError):
            _LASTMOD = {}
    return _LASTMOD


def file_date(*paths):
    files = lastmod_doc().get("files", {})
    return newest(*(files.get(p) for p in paths))


def item_date(group, key):
    return _iso(lastmod_doc().get("items", {}).get(group, {}).get(key))
