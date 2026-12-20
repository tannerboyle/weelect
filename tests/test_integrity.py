"""Consistency Record pilot: deterministic counts, not_yet_tested exclusion, right-of-reply gate, profile and
challenger rendering, credits methodology section.
Run: python -m pytest -q
All people below are FICTIONAL TEST DATA, injected in memory only; data/integrity.json stays an empty skeleton."""
import copy, datetime, json, os, re, unittest
from unittest import mock
from urllib.parse import unquote

import app as app_mod
import integrity as cr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AS_OF = datetime.date(2026, 12, 18)   # Friday
FED = "A000055"
SRC = "https://example.gov/TEST-DATA-NOT-REAL"


def commit(cid, status="tested", outcome=None, actions=(), changes=(), ror=None):
    c = {"id": cid, "topic": "Topic " + cid, "statement_summary": "Summary " + cid,
         "verbatim_quote": "Quote " + cid, "date": "2026-03-01", "source_type": "campaign_site",
         "source_url": SRC + "/" + cid, "archive_url": SRC + "/archive/" + cid, "status": status,
         "outcome": outcome, "actions": list(actions), "position_changes": list(changes)}
    if ror is not None:
        c["right_of_reply"] = ror
    return c


def action(alignment):
    return {"id": "a", "action_type": "vote", "date": "2026-05-01", "summary": "Voted", "bill_ref": "H.R. 1",
            "source_url": SRC + "/vote", "alignment": alignment}


def change(expl, quote=None):
    s = {"id": "s", "prior_position": "For", "new_position": "Against", "changed_date": "2026-06-01",
         "source_url": SRC + "/shift", "explanation_status": expl}
    if quote:
        s.update(explanation_quote=quote, explanation_date="2026-06-02", explanation_source_url=SRC + "/expl")
    return s


REPLIED = {"sent_date": "2026-12-01", "business_days_waited": 12, "response_received": False}


def incumbent():
    return {"id": FED, "id_type": "bioguide", "slug": "test-incumbent", "name": "Testina Example",
            "party": "Independent", "office": "U.S. Representative", "where": "WA-01", "record_status": "incumbent",
            "last_verified": "2026-12-15",
            "commitments": [
                commit("ft1", outcome="followed_through"),
                commit("ft2", actions=[action("consistent")]),
                commit("ip1", outcome="in_progress_partial"),
                commit("ip2", actions=[action("partial")]),
                commit("ec1", changes=[change("explained", "Circumstances changed.")]),
                commit("ur1", outcome="unexplained_reversal", ror=REPLIED, changes=[change("unexplained")]),
                commit("ur2", actions=[action("inconsistent")]),                       # derived, no outreach -> held
                commit("held1", outcome="unexplained_reversal",
                       ror={"sent_date": "2026-12-16", "response_received": False}),    # 2 business days -> held
                commit("nt1", status="not_yet_tested"),
                commit("nt2", status="not_yet_tested", outcome="followed_through"),
            ]}


def challenger():
    return {"id": "test-challenger", "id_type": "candidate", "slug": "test-challenger", "name": "Chal Fixture",
            "party": "Independent", "office": "U.S. Representative", "where": "WA-01",
            "record_status": "challenger_no_votes", "last_verified": "2026-12-15",
            "commitments": [
                commit("p1", status="not_yet_tested"),
                commit("p2", status="not_yet_tested", changes=[change("explained", "New information.")]),
                commit("p3", status="not_yet_tested", changes=[change("unexplained")]),
            ]}


def doc(*people):
    return {"meta": {"schema_version": 1, "right_of_reply_business_days": 5, "status": "pilot_skeleton"},
            "people": list(people)}


class Base(unittest.TestCase):
    def setUp(self):
        self.addCleanup(cr.use_doc, None)
        app_mod.app.config["TESTING"] = True
        self.c = app_mod.app.test_client()


class DataFile(Base):
    def test_skeleton_is_empty(self):
        with open(os.path.join(ROOT, "data", "integrity.json")) as f:
            d = json.load(f)
        self.assertEqual(d["people"], [])
        self.assertEqual(d["meta"]["schema_version"], 1)
        self.assertEqual(d["meta"]["right_of_reply_business_days"], 5)
        self.assertEqual(d["meta"]["status"], "pilot_skeleton")

    def test_loader_custom_path_and_missing(self):
        self.assertEqual(cr.load(os.path.join(ROOT, "data", "does-not-exist.json")), {"meta": {}, "people": []})
        self.assertEqual(cr.load(os.path.join(ROOT, "data", "integrity.json"))["people"], [])


class Counts(Base):
    def test_four_buckets_and_not_yet_tested_excluded(self):
        with mock.patch.object(cr.datetime, "date", wraps=datetime.date) as d:
            pass
        s = cr.summarize(incumbent(), as_of=AS_OF)
        self.assertEqual(s["counts"], {"followed_through": 2, "in_progress_partial": 2,
                                       "explained_change": 1, "unexplained_reversal": 1})
        self.assertEqual(s["tested_total"], 6)
        self.assertEqual(s["not_yet_tested"], 2)
        self.assertEqual(s["held_right_of_reply"], 2)
        self.assertFalse(s["is_challenger_no_votes"])
        self.assertEqual(list(s["labels"].values()),
                         ["Followed Through", "In Progress / Partial", "Explained Change", "Unexplained Reversal"])
        self.assertNotIn("score", s)
        self.assertNotIn("grade", s)

    def test_only_untested_gives_zero_denominator(self):
        e = incumbent()
        e["commitments"] = [commit("n%d" % i, status="not_yet_tested", outcome="followed_through") for i in range(3)]
        s = cr.summarize(e, as_of=AS_OF)
        self.assertEqual(s["tested_total"], 0)
        self.assertEqual(s["not_yet_tested"], 3)
        self.assertEqual(sum(s["counts"].values()), 0)

    def test_derivation_rules(self):
        d = cr.derive_outcome
        self.assertEqual(d(commit("x", actions=[action("consistent")])), "followed_through")
        self.assertEqual(d(commit("x", actions=[action("consistent"), action("partial")])), "in_progress_partial")
        self.assertEqual(d(commit("x", actions=[action("inconsistent")])), "unexplained_reversal")
        self.assertEqual(d(commit("x", changes=[change("explained")])), "explained_change")
        self.assertEqual(d(commit("x", changes=[change("partial")])), "in_progress_partial")
        self.assertEqual(d(commit("x", changes=[change("explained"), change("unexplained")])), "unexplained_reversal")
        self.assertEqual(d(commit("x")), "in_progress_partial")
        # explicit outcome wins over derivation
        self.assertEqual(d(commit("x", outcome="followed_through", actions=[action("inconsistent")])), "followed_through")

    def test_challenger_flag(self):
        self.assertTrue(cr.summarize(challenger())["is_challenger_no_votes"])


class RightOfReply(Base):
    def test_business_days_skip_weekends_and_holidays(self):
        b = cr.business_days_after
        self.assertEqual(b(datetime.date(2026, 12, 11), datetime.date(2026, 12, 18)), 5)   # Fri -> next Fri
        self.assertEqual(b(datetime.date(2026, 12, 11), datetime.date(2026, 12, 17)), 4)
        # Thanksgiving Thu Nov 26 2026: Wed Nov 25 -> Thu Dec 3 = Fri 27, Mon 30, Tue 1, Wed 2, Thu 3 = 5
        self.assertEqual(b(datetime.date(2026, 11, 25), datetime.date(2026, 12, 3)), 5)
        self.assertEqual(b(datetime.date(2026, 11, 25), datetime.date(2026, 12, 2)), 4)

    def test_gate(self):
        met = cr.right_of_reply_met
        self.assertFalse(met(commit("x"), AS_OF))
        self.assertFalse(met(commit("x", ror={"business_days_waited": 30}), AS_OF))        # no sent_date
        self.assertFalse(met(commit("x", ror={"sent_date": "2026-12-16"}), AS_OF))
        self.assertTrue(met(commit("x", ror={"sent_date": "2026-12-11"}), AS_OF))
        self.assertFalse(met(commit("x", ror={"sent_date": "2026-12-11", "business_days_waited": 3}), AS_OF))
        held = commit("x", outcome="unexplained_reversal")
        self.assertEqual(cr.classify(held, AS_OF), "held_right_of_reply")
        self.assertEqual(cr.classify(commit("x", outcome="unexplained_reversal", ror=REPLIED), AS_OF), "unexplained_reversal")

    def test_policy_floor(self):
        s = cr.summarize(incumbent(), as_of=AS_OF, doc={"meta": {"right_of_reply_business_days": 1}})
        self.assertEqual(s["right_of_reply_business_days"], 5)


class Lookups(Base):
    def test_lookups(self):
        d = doc(incumbent(), challenger())
        self.assertEqual(cr.for_profile("fed", FED, d)["slug"], "test-incumbent")
        self.assertIsNone(cr.for_profile("st", FED, d))
        self.assertIsNone(cr.for_profile("fed", "Z999999", d))
        self.assertEqual(cr.by_slug("test-challenger", d)["name"], "Chal Fixture")
        self.assertIsNone(cr.by_slug("../x", d))
        self.assertEqual(cr.profile_url(incumbent()), "/official/fed/" + FED)

    def test_mailto(self):
        u = cr.correction_mailto(incumbent(), "corrections@example.org")
        self.assertTrue(u.startswith("mailto:corrections@example.org?subject="))
        self.assertIn("We Elect Consistency Record — Correction or Explanation: Testina Example (%s)" % FED, unquote(u))
        self.assertIsNone(cr.correction_mailto(incumbent(), ""))


SCORE_RE = re.compile(r"(integrity score|consistency score|\bgrade\b|\b\d+\s*/\s*(10|100)\b|\b\d+(\.\d+)?\s*%)", re.I)


class ProfileRendering(Base):
    def test_without_record_unchanged(self):
        cr.use_doc(doc())
        html = self.c.get("/official/fed/" + FED).get_data(as_text=True)
        self.assertEqual(self.c.get("/official/fed/" + FED).status_code, 200)
        self.assertNotIn("Consistency Record", html)
        self.assertNotIn("consistency-record", html)

    def test_with_record(self):
        cr.use_doc(doc(incumbent()))
        with mock.patch.object(app_mod, "CORRECTIONS_EMAIL", "corrections@example.org"):
            html = self.c.get("/official/fed/" + FED).get_data(as_text=True)
        block = html[html.index('id="consistency-record"'):]
        self.assertIn("<h2>Consistency Record</h2>", block)
        for label in ("Followed Through", "In Progress / Partial", "Explained Change", "Unexplained Reversal"):
            self.assertIn("<dt>%s</dt>" % label, block)
        self.assertIn("Tested items counted: 6", block)
        self.assertIn("2 stated positions not yet tested", block)
        self.assertIn("<details", block)
        self.assertIn(SRC + "/ft1", block)
        self.assertIn("archived copy", block)
        self.assertIn("Circumstances changed.", block)
        self.assertIn("No public explanation found as of 2026-12-15", block)
        self.assertIn("Held: right-of-reply period not complete", block)
        self.assertIn('href="/credits#integrity"', block)
        self.assertIn("Submit a correction or candidate explanation", block)
        self.assertIn("mailto:corrections@example.org?subject=", block)
        self.assertIn("Testina%20Example", block)
        text = re.sub(r"<[^>]+>", " ", block)
        self.assertIn("no numeric score or letter grade", text)
        self.assertIsNone(SCORE_RE.search(text.replace("letter grade", "")))

    def test_mailto_fallback_without_email(self):
        cr.use_doc(doc(incumbent()))
        with mock.patch.object(app_mod, "CORRECTIONS_EMAIL", ""):
            html = self.c.get("/official/fed/" + FED).get_data(as_text=True)
        self.assertIn('href="/credits#who">Submit a correction or candidate explanation</a>', html)
        self.assertNotIn("mailto:?subject", html)

    def test_challenger_entry_on_profile_not_scored(self):
        e = challenger()
        e.update(id=FED, id_type="bioguide")
        cr.use_doc(doc(e))
        html = self.c.get("/official/fed/" + FED).get_data(as_text=True)
        self.assertIn(cr.CHALLENGER_LABEL, html)
        self.assertNotIn("cr-counts", html)


class CandidatePages(Base):
    def test_challenger(self):
        cr.use_doc(doc(challenger()))
        r = self.c.get("/candidate/test-challenger")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("No legislative voting record yet — statements tracked only", html)
        self.assertIn("Stated Positions", html)
        self.assertIn("Campaign-Trail Shifts", html)
        self.assertIn("Quote p1", html)
        self.assertIn(SRC + "/p1", html)
        self.assertIn("Explained shift", html)
        self.assertIn("Unexplained shift", html)
        self.assertIn("New information.", html)
        self.assertNotIn("cr-counts", html)
        self.assertNotIn("<dt>Followed Through</dt>", html)
        self.assertIn('href="/credits#integrity"', html)
        self.assertIn("Submit a correction or candidate explanation", html)
        self.assertIn("noindex", html)
        self.assertIn("noindex", r.headers.get("X-Robots-Tag", ""))

    def test_incumbent_by_slug_links_profile(self):
        cr.use_doc(doc(incumbent()))
        html = self.c.get("/candidate/test-incumbent").get_data(as_text=True)
        self.assertIn('href="/official/fed/%s"' % FED, html)
        self.assertIn("<dt>Followed Through</dt>", html)

    def test_unknown_404(self):
        cr.use_doc(doc(challenger()))
        for slug in ("nobody", "Test-Challenger"):
            self.assertEqual(self.c.get("/candidate/" + slug).status_code, 404)
        cr.use_doc(doc())
        self.assertEqual(self.c.get("/candidate/test-challenger").status_code, 404)

    def test_not_in_sitemap(self):
        cr.use_doc(doc(challenger()))
        self.assertNotIn("/candidate/", self.c.get("/sitemap.xml").get_data(as_text=True))


class Credits(Base):
    def test_integrity_section(self):
        html = self.c.get("/credits").get_data(as_text=True)
        self.assertIn('id="integrity"', html)
        i = html.index('id="integrity"')
        sec = html[i:html.index('id="donations"')]
        self.assertIn("5 business days", sec)
        self.assertIn("No legislative voting record yet — statements tracked only", sec)
        self.assertIn("Unexplained Reversal", sec)
        self.assertIn("not yet tested", sec)
        with open(os.path.join(ROOT, "templates", "credits.html")) as f:
            self.assertIn("DRAFT PLACEHOLDER COPY", f.read())


if __name__ == "__main__":
    unittest.main()
