"""Consistency Record (preview-only pilot): loader, deterministic counts and right-of-reply gate.

Data lives in data/integrity.json. It ships as an empty skeleton (people: []) until reviewed pilot data is added.
The record shows four factual counts with primary-source receipts. It never produces a numeric score or letter grade.
"""
import datetime, json, os, re, threading
import slugs
from urllib.parse import quote

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "integrity.json")

OUTCOMES = ("followed_through", "in_progress_partial", "explained_change", "unexplained_reversal")
LABELS = {
    "followed_through": "Followed Through",
    "in_progress_partial": "In Progress / Partial",
    "explained_change": "Explained Change",
    "unexplained_reversal": "Unexplained Reversal",
    "held_right_of_reply": "Held: right-of-reply period not complete",
    "not_yet_tested": "Not yet tested",
}
CHALLENGER_LABEL = "No legislative voting record yet — statements tracked only"
DEFAULT_REPLY_DAYS = 5

_lock = threading.Lock()
_cache = {"path": None, "mtime": None, "doc": None}
_override = None   # test hook: a dict set with use_doc()


def use_doc(doc):
    """Tests: use an in-memory document (synthetic fixtures only). Pass None to go back to the file."""
    global _override
    _override = doc


def load(path=None):
    """Load the data file, re-reading it when it changes. A missing or unreadable file gives an empty skeleton."""
    if _override is not None and path is None:
        return _override
    path = path or PATH
    try:
        m = os.path.getmtime(path)
    except OSError:
        return {"meta": {}, "people": []}
    with _lock:
        if _cache["doc"] is None or _cache["path"] != path or _cache["mtime"] != m:
            try:
                with open(path) as f:
                    d = json.load(f)
            except (OSError, ValueError):
                d = {"meta": {}, "people": []}
            if not isinstance(d, dict) or not isinstance(d.get("people"), list):
                d = {"meta": {}, "people": []}
            _cache.update(path=path, mtime=m, doc=d)
        return _cache["doc"]


def meta(doc=None):
    return (doc if doc is not None else load()).get("meta") or {}


def people(doc=None):
    return [p for p in (doc if doc is not None else load()).get("people", []) if isinstance(p, dict)]


def for_profile(kind, person_id, doc=None):
    """Entry for an official profile: kind 'fed' matches a Bioguide ID, kind 'st' a state ID."""
    for p in people(doc):
        if str(p.get("id")) != str(person_id):
            continue
        if kind == "fed" and p.get("id_type") == "bioguide":
            return p
        if kind == "st" and p.get("id_type") == "ocd_person":
            return p
    return None


_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,120}$")


def by_slug(slug, doc=None):
    if not slug or not _SLUG.match(slug):
        return None
    return next((p for p in people(doc) if p.get("slug") == slug), None)


def profile_url(entry, state_ids=None):
    """Incumbent profile URL for an entry that links to one, or None."""
    if entry.get("id_type") == "bioguide" and entry.get("id"):
        return slugs.path_for("fed", entry["id"]) or "/official/fed/" + quote(str(entry["id"]), safe="")
    if entry.get("id_type") == "ocd_person" and state_ids is not None and entry.get("id") in state_ids:
        return slugs.path_for("st", entry["id"]) or "/official/st/" + quote(str(entry["id"]), safe="")
    return None


# ---------- dates ----------
def _date(s):
    try:
        return datetime.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def _nth_weekday(year, month, weekday, n):
    d = datetime.date(year, month, 1)
    d += datetime.timedelta(days=(weekday - d.weekday()) % 7)
    return d + datetime.timedelta(weeks=n - 1)


def _last_weekday(year, month, weekday):
    d = (datetime.date(year, month + 1, 1) if month < 12 else datetime.date(year + 1, 1, 1)) - datetime.timedelta(days=1)
    return d - datetime.timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d):
    if d.weekday() == 5:
        return d - datetime.timedelta(days=1)
    if d.weekday() == 6:
        return d + datetime.timedelta(days=1)
    return d


def federal_holidays(year):
    hs = {
        _observed(datetime.date(year, 1, 1)),
        _nth_weekday(year, 1, 0, 3),    # MLK Day
        _nth_weekday(year, 2, 0, 3),    # Washington's Birthday
        _last_weekday(year, 5, 0),      # Memorial Day
        _observed(datetime.date(year, 6, 19)),
        _observed(datetime.date(year, 7, 4)),
        _nth_weekday(year, 9, 0, 1),    # Labor Day
        _nth_weekday(year, 10, 0, 2),   # Columbus Day
        _observed(datetime.date(year, 11, 11)),
        _nth_weekday(year, 11, 3, 4),   # Thanksgiving
        _observed(datetime.date(year, 12, 25)),
    }
    ny = _observed(datetime.date(year + 1, 1, 1))   # New Year's Day observed on Dec 31
    if ny.year == year:
        hs.add(ny)
    return hs


def business_days_after(start, end):
    """Business days strictly after the start date, up to and including the end date (Mon-Fri, not federal holidays)."""
    if not start or not end or end <= start:
        return 0
    hol = set()
    for y in range(start.year, end.year + 2):
        hol |= federal_holidays(y)
    n, d = 0, start
    while d < end:
        d += datetime.timedelta(days=1)
        if d.weekday() < 5 and d not in hol:
            n += 1
    return n


def right_of_reply_met(commitment, as_of=None, required=DEFAULT_REPLY_DAYS):
    """True when the person has responded (response_received is true), or when outreach is documented (sent_date)
    and at least the required number of business days have passed, and a recorded business_days_waited, if given,
    is also at least that number. With no documented outreach and no response, the gate stays closed."""
    ror = commitment.get("right_of_reply")
    if not isinstance(ror, dict):
        return False
    if ror.get("response_received") is True:
        return True
    sent = _date(ror.get("sent_date"))
    if not sent:
        return False
    as_of = as_of or datetime.date.today()
    waited = business_days_after(sent, as_of)
    rec = ror.get("business_days_waited")
    if isinstance(rec, int) and not isinstance(rec, bool):
        waited = min(waited, rec)
    return waited >= required


# ---------- outcomes ----------
def derive_outcome(c):
    """Outcome of a tested commitment before the right-of-reply gate. See data/integrity.json meta.documentation."""
    explicit = c.get("outcome")
    if explicit in OUTCOMES:
        return explicit
    changes = [x.get("explanation_status") for x in c.get("position_changes") or [] if isinstance(x, dict)]
    if "unexplained" in changes:
        return "unexplained_reversal"
    if "explained" in changes:
        return "explained_change"
    if "partial" in changes:
        return "in_progress_partial"
    aligns = [a.get("alignment") for a in c.get("actions") or [] if isinstance(a, dict)]
    if "inconsistent" in aligns:
        return "unexplained_reversal"
    if "partial" in aligns:
        return "in_progress_partial"
    if aligns and all(a == "consistent" for a in aligns):
        return "followed_through"
    return "in_progress_partial"


def classify(c, as_of=None, required=DEFAULT_REPLY_DAYS):
    """Published classification: one of the four outcomes, 'held_right_of_reply', or 'not_yet_tested'."""
    if c.get("status") != "tested":
        return "not_yet_tested"
    o = derive_outcome(c)
    if o == "unexplained_reversal" and not right_of_reply_met(c, as_of, required):
        return "held_right_of_reply"
    return o


def is_challenger_no_votes(entry):
    return entry.get("record_status") == "challenger_no_votes"


def summarize(entry, as_of=None, doc=None):
    """Deterministic factual counts. No score, no grade.

    items holds only what may be shown publicly: items held by the right-of-reply gate are left out entirely,
    so no template can render them. held_right_of_reply is an internal editor figure and is never rendered."""
    required = meta(doc).get("right_of_reply_business_days", DEFAULT_REPLY_DAYS)
    if not isinstance(required, int) or isinstance(required, bool) or required < DEFAULT_REPLY_DAYS:
        required = DEFAULT_REPLY_DAYS   # the policy floor cannot be lowered by data
    counts = {k: 0 for k in OUTCOMES}
    not_yet, held = 0, 0
    items = []
    for c in entry.get("commitments") or []:
        if not isinstance(c, dict):
            continue
        k = classify(c, as_of, required)
        if k == "not_yet_tested":
            not_yet += 1
        elif k == "held_right_of_reply":
            held += 1
        else:
            counts[k] += 1
        if k != "held_right_of_reply":
            items.append(dict(c, classification=k, classification_label=LABELS[k]))
    return {
        "counts": counts,
        "labels": {k: LABELS[k] for k in OUTCOMES},
        "tested_total": sum(counts.values()),
        "not_yet_tested": not_yet,
        "held_right_of_reply": held,
        "items": items,
        "is_challenger_no_votes": is_challenger_no_votes(entry),
        "right_of_reply_business_days": required,
    }


SHIFT_LABELS = {"explained": "Explained shift", "partial": "Partly explained shift", "unexplained": "Unexplained shift"}


def challenger_view(entry, as_of=None, doc=None):
    """Stated positions and campaign-trail shifts for a challenger (never the incumbent counts).

    An unexplained shift (including a shift with no recorded explanation_status, which would read as unexplained)
    gets the same right-of-reply gate as an incumbent's Unexplained Reversal, using the parent commitment's
    right_of_reply. While held, the shift is left out entirely, with no label, note or count."""
    required = summarize(entry, as_of, doc)["right_of_reply_business_days"]
    positions, shifts, held = [], [], 0
    for c in entry.get("commitments") or []:
        if not isinstance(c, dict):
            continue
        positions.append(c)
        for sh in c.get("position_changes") or []:
            if not isinstance(sh, dict):
                continue
            st = sh.get("explanation_status")
            if st not in ("explained", "partial"):
                st = "unexplained"
                if not right_of_reply_met(c, as_of, required):
                    held += 1
                    continue
            shifts.append(dict(sh, topic=c.get("topic"), shift_status=st, shift_label=SHIFT_LABELS[st]))
    return {"positions": positions, "shifts": shifts, "label": CHALLENGER_LABEL, "held_shifts": held}


def correction_mailto(entry, email):
    """Prefilled mailto: link, or None when CORRECTIONS_EMAIL is unset (template shows fallback text)."""
    email = (email or "").strip()
    if not email or "@" not in email:
        return None
    subject = "We Elect Consistency Record — Correction or Explanation: %s (%s)" % (entry.get("name", ""), entry.get("id", ""))
    body = ("Person: %s (%s)\n" % (entry.get("name", ""), entry.get("id", "")) +
            "Commitment or item:\nWhat should be corrected, or your explanation:\nSource link:\n")
    return "mailto:%s?subject=%s&body=%s" % (quote(email, safe="@.+-_"), quote(subject), quote(body))
