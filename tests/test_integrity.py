"""Consistency Record pilot: deterministic counts, not_yet_tested exclusion, right-of-reply gate, profile and
challenger rendering, credits methodology section.
Run: python -m pytest -q
All people below are FICTIONAL TEST DATA, injected in memory only; data/integrity.json stays an empty skeleton."""
import copy, datetime, html as html_mod, json, os, re, unittest
from unittest import mock
from urllib.parse import unquote

import app as app_mod
import integrity as cr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import slugs as _slugs


def FP(b):
    return _slugs.path_for("fed", b)


def SP(i):
    return _slugs.path_for("st", i)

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


# Relative to the run date so the rendered-page tests (which use date.today()) stay valid on every future date.
RECENT_SENT = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()   # active right-of-reply hold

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
                       ror={"sent_date": RECENT_SENT, "response_received": False}),    # sent yesterday -> held on any run date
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
    def test_pilot_file_schema(self):
        with open(os.path.join(ROOT, "data", "integrity.json")) as f:
            d = json.load(f)
        self.assertEqual(d["meta"]["schema_version"], 1)
        self.assertEqual(d["meta"]["right_of_reply_business_days"], 5)
        self.assertIn(d["meta"]["status"], ("pilot_skeleton", "senate_rollout_live"))

    def test_loader_custom_path_and_missing(self):
        self.assertEqual(cr.load(os.path.join(ROOT, "data", "does-not-exist.json")), {"meta": {}, "people": []})
        self.assertIsInstance(cr.load(os.path.join(ROOT, "data", "integrity.json"))["people"], list)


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
        self.assertEqual(cr.profile_url(incumbent()), FP(FED))

    def test_mailto(self):
        u = cr.correction_mailto(incumbent(), "corrections@example.org")
        self.assertTrue(u.startswith("mailto:corrections@example.org?subject="))
        self.assertIn("We Elect Consistency Record — Correction or Explanation: Testina Example (%s)" % FED, unquote(u))
        self.assertIsNone(cr.correction_mailto(incumbent(), ""))


SCORE_RE = re.compile(r"(integrity score|consistency score|\bgrade\b|\b\d+\s*/\s*(10|100)\b|\b\d+(\.\d+)?\s*%)", re.I)


class ProfileRendering(Base):
    def test_without_record_unchanged(self):
        cr.use_doc(doc())
        other = next(b for b in sorted(app_mod.FED_BY_ID) if b != "R000621")
        self.assertEqual(self.c.get(FP(other)).status_code, 200)
        self.assertNotIn("Consistency Record", self.c.get(FP(other)).get_data(as_text=True))
        html = self.c.get(FP(FED)).get_data(as_text=True)
        self.assertEqual(self.c.get(FP(FED)).status_code, 200)
        self.assertNotIn("Consistency Record", html)
        self.assertNotIn("consistency-record", html)

    def test_with_record(self):
        cr.use_doc(doc(incumbent()))
        with mock.patch.object(app_mod, "CORRECTIONS_EMAIL", "corrections@example.org"):
            html = self.c.get(FP(FED)).get_data(as_text=True)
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
        # Held items are completely hidden from public HTML (no item, label, note or count).
        for hidden in ("Held", "held", "right-of-reply period", "Topic ur2", "Topic held1"):
            self.assertNotIn(hidden, block)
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
            html = self.c.get(FP(FED)).get_data(as_text=True)
        self.assertIn('href="/credits#who">Submit a correction or candidate explanation</a>', html)
        self.assertNotIn("mailto:?subject", html)

    def test_challenger_entry_on_profile_not_scored(self):
        e = challenger()
        e.update(id=FED, id_type="bioguide")
        cr.use_doc(doc(e))
        html = self.c.get(FP(FED)).get_data(as_text=True)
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
        self.assertNotIn("Unexplained shift", html)   # p3 has no right-of-reply record, so it is held and hidden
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
        self.assertIn('href="%s"' % FP(FED), html)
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
        self.assertIn("Not yet tested", sec)
        with open(os.path.join(ROOT, "templates", "credits.html")) as f:
            self.assertIn("DRAFT COPY for Bob Brunner to review and rewrite", f.read())


NO_REPLY = None
RECENT = {"sent_date": RECENT_SENT, "response_received": False}      # sent yesterday: hold still active
DONE = {"sent_date": "2026-12-11", "response_received": False}        # 5 business days before AS_OF; still elapsed on any later run date
RESPONDED = {"sent_date": "2026-12-17", "response_received": True, "response_summary": "Reply text."}


def held_incumbent(ror_recent=RECENT):
    e = incumbent()
    e["commitments"] = [
        commit("ok1", outcome="followed_through"),
        commit("secretA", outcome="unexplained_reversal", ror=ror_recent,
               changes=[change("unexplained")]),
        dict(commit("secretB", actions=[action("inconsistent")]), topic="Topic secretB"),
    ]
    e["commitments"][1]["topic"] = "Topic secretA"
    e["commitments"][1]["verbatim_quote"] = "Quote secretA"
    e["commitments"][2]["verbatim_quote"] = "Quote secretB"
    return e


def shift_challenger(ror=None, status="unexplained"):
    e = challenger()
    c = commit("sh1", status="not_yet_tested", changes=[change(status)], ror=ror)
    c["topic"] = "Shift topic"
    e["commitments"] = [commit("p1", status="not_yet_tested"), c]
    return e


class HiddenHeldItems(Base):
    """Fairness update 2: held items never appear in public HTML."""

    def assertHidden(self, html):
        block = html[html.index('id="consistency-record"'):]
        for hidden in ("Held", "held", "secretA", "secretB", "right-of-reply period"):
            self.assertNotIn(hidden, block)

    def test_summary_drops_held_items(self):
        s = cr.summarize(held_incumbent(), as_of=AS_OF)
        self.assertEqual(s["held_right_of_reply"], 2)
        self.assertEqual([c["id"] for c in s["items"]], ["ok1"])
        self.assertEqual(s["tested_total"], 1)

    def test_incumbent_profile_hides_held(self):
        cr.use_doc(doc(held_incumbent()))
        html = self.c.get(FP(FED)).get_data(as_text=True)
        self.assertIn("Topic ok1", html)
        self.assertHidden(html)

    def test_incumbent_candidate_page_hides_held(self):
        cr.use_doc(doc(held_incumbent()))
        self.assertHidden(self.c.get("/candidate/test-incumbent").get_data(as_text=True))

    def test_challenger_on_profile_hides_held_shift(self):
        e = shift_challenger()
        e.update(id=FED, id_type="bioguide", slug="chal-profile")
        e["commitments"][1]["position_changes"][0]["new_position"] = "secretshift"
        cr.use_doc(doc(e))
        html = self.c.get(FP(FED)).get_data(as_text=True)
        self.assertIn(cr.CHALLENGER_LABEL, html)
        for hidden in ("secretshift", "Unexplained shift", "Held", "held"):
            self.assertNotIn(hidden, html[html.index('id="consistency-record"'):])

    def test_challenger_page_hides_held_shift(self):
        e = shift_challenger(RECENT)
        e["commitments"][1]["position_changes"][0]["new_position"] = "secretshift"
        cr.use_doc(doc(e))
        html = self.c.get("/candidate/test-challenger").get_data(as_text=True)
        self.assertIn("Stated Positions", html)
        self.assertIn("No campaign-trail shifts recorded.", html)
        for hidden in ("secretshift", "Unexplained shift", "Held", "held", "right-of-reply"):
            self.assertNotIn(hidden, html[html.index('id="consistency-record"'):])

    def test_published_after_gate_for_incumbent(self):
        cr.use_doc(doc(held_incumbent(DONE)))
        html = self.c.get(FP(FED)).get_data(as_text=True)
        self.assertIn("Topic secretA: Unexplained Reversal", html)
        self.assertNotIn("Topic secretB", html)   # derived reversal, no outreach documented: still held


class ChallengerReplyParity(Base):
    """Fairness update 1: challenger unexplained shifts use the same 5-business-day gate."""

    def labels(self, e, as_of=AS_OF):
        return [s["shift_label"] for s in cr.challenger_view(e, as_of=as_of)["shifts"]]

    def test_same_gate_as_incumbent(self):
        for ror, expect_shown in ((None, False), (RECENT, False), (DONE, True), (RESPONDED, True),
                                  ({"sent_date": "2026-12-11", "business_days_waited": 3}, False)):
            inc = commit("x", outcome="unexplained_reversal", ror=ror)
            inc_shown = cr.classify(inc, AS_OF) == "unexplained_reversal"
            ch_shown = "Unexplained shift" in self.labels(shift_challenger(ror))
            self.assertEqual(inc_shown, expect_shown, ror)
            self.assertEqual(ch_shown, inc_shown, ror)

    def test_day_boundary(self):
        e = shift_challenger({"sent_date": "2026-12-11"})
        self.assertEqual(self.labels(e, datetime.date(2026, 12, 17)), [])
        self.assertEqual(self.labels(e, datetime.date(2026, 12, 18)), ["Unexplained shift"])

    def test_missing_status_treated_as_unexplained_and_gated(self):
        e = shift_challenger()
        del e["commitments"][1]["position_changes"][0]["explanation_status"]
        self.assertEqual(self.labels(e), [])
        e["commitments"][1]["right_of_reply"] = DONE
        self.assertEqual(self.labels(e), ["Unexplained shift"])

    def test_explained_and_partial_not_gated(self):
        self.assertEqual(self.labels(shift_challenger(None, "explained")), ["Explained shift"])
        self.assertEqual(self.labels(shift_challenger(None, "partial")), ["Partly explained shift"])

    def test_rendered_after_gate(self):
        cr.use_doc(doc(shift_challenger(RESPONDED)))
        html = self.c.get("/candidate/test-challenger").get_data(as_text=True)
        self.assertIn("Unexplained shift", html)
        self.assertNotIn("cr-counts", html)


class PilotData(Base):
    def test_wa06_pages_render(self):
        r = self.c.get(FP("R000621"))
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn('id="consistency-record"', html)
        self.assertIn("<h2>Consistency Record</h2>", html)
        self.assertNotIn("Held", html[html.index('id="consistency-record"'):])
        r = self.c.get("/candidate/teresa-fox-wa06")
        self.assertEqual(r.status_code, 200)
        self.assertIn("No legislative voting record yet — statements tracked only", r.get_data(as_text=True))


class InteractiveAndAnchors(Base):
    def incumbent(self):
        return self.c.get(FP("R000621")).get_data(as_text=True)

    def test_count_boxes_interactive_only_when_positive(self):
        html = self.incumbent()
        block = html[html.index('class="cr-counts"'):html.index('class="cr-list"')]
        # WA-06 pilot: Followed Through 3, In Progress / Partial 3, Explained Change 1, Unexplained Reversal 0
        for k in ("followed_through", "in_progress_partial", "explained_change"):
            self.assertIn('<button type="button" class="cr-count-btn" data-cr-filter="%s"' % k, block)
        self.assertNotIn('data-cr-filter="unexplained_reversal"', block)
        self.assertIn('<span class="cr-count-plain">0</span>', block)
        self.assertIn('data-cr-show-all', block)
        self.assertIn('/static/integrity.js', html)
        self.assertNotIn("<script>", block)

    def test_zero_and_positive_with_fixture(self):
        e = incumbent()
        cr.use_doc(doc(e))
        block = self.c.get(FP(FED)).get_data(as_text=True)
        # fixture has unexplained_reversal 1 and the other three > 0
        for k in cr.OUTCOMES:
            self.assertIn('data-cr-filter="%s"' % k, block)
        e["commitments"] = [commit("a", outcome="followed_through")]
        cr.use_doc(doc(e))
        block = self.c.get(FP(FED)).get_data(as_text=True)
        self.assertIn('data-cr-filter="followed_through"', block)
        for k in ("in_progress_partial", "explained_change", "unexplained_reversal"):
            self.assertNotIn('data-cr-filter="%s"' % k, block)
        self.assertEqual(block.count('class="cr-count-plain">0<'), 3)

    def test_receipt_anchors_and_permalinks(self):
        html = self.incumbent()
        ids = re.findall(r'<details class="bs-details cr-receipt" id="(cr-[^"]+)" data-cr-category="([a-z_]+)"', html)
        self.assertEqual(len(ids), 7)
        for aid, cat in ids:
            self.assertIn('<a class="cr-permalink" href="#%s"' % aid, html)
        self.assertIn('id="cr-randall-i4-israel-military-support" data-cr-category="explained_change"', html)
        ch = self.c.get("/candidate/teresa-fox-wa06").get_data(as_text=True)
        pos = re.findall(r'<details class="cr-position" id="(cr-[^"]+)"', ch)
        self.assertEqual(len(pos), 5)
        for aid in pos:
            self.assertIn('<a class="cr-permalink" href="#%s"' % aid, ch)
        self.assertIn('/static/integrity.js', ch)

    def test_explanation_archive_url(self):
        html = self.incumbent()
        self.assertIn('Explanation source</a> (<a href="https://web.archive.org/web/20261114065631/'
                      'https://randall.house.gov/media/press-releases/randall-votes-103-house-democrats-end-military-aid-israel"', html)
        e = incumbent()
        e["commitments"] = [commit("x", changes=[change("explained", "Because.")])]
        e["commitments"][0]["position_changes"][0]["explanation_archive_url"] = SRC + "/expl-archive"
        cr.use_doc(doc(e))
        h = self.c.get(FP(FED)).get_data(as_text=True)
        self.assertIn('Explanation source</a> (<a href="%s/expl-archive"' % SRC, h)
        del e["commitments"][0]["position_changes"][0]["explanation_archive_url"]
        cr.use_doc(doc(e))
        h = self.c.get(FP(FED)).get_data(as_text=True)
        self.assertIn("Explanation source</a>", h)
        self.assertNotIn("expl-archive", h)

    def test_no_doubled_quotes_in_pilot_html(self):
        for u in (FP("R000621"), "/candidate/teresa-fox-wa06"):
            h = self.c.get(u).get_data(as_text=True)
            text = html_mod.unescape(re.sub(r"<[^>]+>", " ", h))
            for bad in ('""', "\u201c\u201c", "\u201d\u201d", '\u201c"', '"\u201d', "\u201c\u201d"):
                self.assertNotIn(bad, text, (u, bad))
            for q in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S):
                q = html_mod.unescape(q).strip()
                self.assertFalse(q[1] in '"\u201c' or q[-2] in '"\u201d', q)


class GuideAndQuoteFix(Base):
    def test_guide_page(self):
        r = self.c.get("/consistency-guide")
        self.assertEqual(r.status_code, 200)
        h = r.get_data(as_text=True)
        self.assertIn("<title>How to Read a WeElect Consistency Record", h)
        self.assertIn('<meta name="description"', h)
        for t in ("What it is, and what it isn", "The 4 clickable count boxes", "Inside a receipt card",
                  "No legislative voting record yet — statements tracked only", "5-business-day right of reply",
                  "Read the receipts, check the sources, and decide for yourself."):
            self.assertIn(t, h)
        self.assertNotIn("DRAFT", h)
        self.assertIn("/consistency-guide", self.c.get("/sitemap.xml").get_data(as_text=True))

    def test_guide_link_in_record_footer(self):
        for u in (FP("R000621"), "/candidate/teresa-fox-wa06"):
            h = self.c.get(u).get_data(as_text=True)
            foot = h[h.index('class="cr-fine"'):]
            self.assertIn('<a href="/consistency-guide">How to read a Consistency Record</a>', foot)
            self.assertIn('<a href="/credits#integrity">How we compile Consistency Records</a>', foot)

    def test_israel_explanation_no_stray_quote(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        q = d["people"][0]["commitments"][3]["position_changes"][0]["explanation_quote"]
        self.assertEqual(q.count('"'), 0)
        h = self.c.get(FP("R000621")).get_data(as_text=True)
        bq = [html_mod.unescape(x).strip() for x in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S)]
        israel = [x for x in bq if "My neighbors have been clear" in x]
        self.assertEqual(len(israel), 1)
        self.assertNotIn('"', israel[0])
        self.assertIn("being used. ... My vote reflects", israel[0])


class ScriptTagClosed(Base):
    """Regression: the integrity.js tag must be closed with a real <\/script>, otherwise the browser never runs it
    and the count boxes, Show all and #cr- anchors do nothing."""

    def test_script_tag_properly_closed(self):
        for u in (FP("R000621"), "/candidate/teresa-fox-wa06"):
            h = self.c.get(u).get_data(as_text=True)
            self.assertNotIn("<" + chr(92) + "/script>", h, u)
            m = re.search(r'<script src="/static/integrity[.]js[?]v=[0-9]+" defer><\/script>', h)
            self.assertIsNotNone(m, u)
            # the script element must end before the page footer, i.e. it does not swallow the rest of the page
            self.assertLess(m.end(), h.index("<footer>"), u)

    def test_template_source_has_no_escaped_closing_tag(self):
        import glob
        for f in glob.glob(os.path.join(ROOT, "templates", "*.html")):
            with open(f) as fh:
                self.assertNotIn("<" + chr(92) + "/", fh.read(), f)


WA_FEDERAL = {
    "M001111": "/official/wa/patty-murray",
    "C000127": "/official/wa/maria-cantwell",
    "D000617": "/official/wa/suzan-k-delbene",
    "L000560": "/official/wa/rick-larsen",
    "G000600": "/official/wa/marie-gluesenkamp-perez",
    "R000621": "/official/wa/emily-randall",
    "N000189": "/official/wa/dan-newhouse",
    "B001322": "/official/wa/michael-baumgartner",
    "J000298": "/official/wa/pramila-jayapal",
    "S001216": "/official/wa/kim-schrier",
    "S000510": "/official/wa/adam-smith",
    "S001159": "/official/wa/marilyn-strickland",
}


class WaDelegationBatch(Base):
    """Live Washington federal delegation batch: 12 WA federal incumbents + the WA-06 challenger."""

    def test_thirteen_people_unique_ids_and_slugs(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        people = d["people"][:13]  # the 13 live WA entries stay first; later preview batches are appended after them
        self.assertGreaterEqual(len(d["people"]), 13)
        ids = [p["id"] for p in people]
        slugs_ = [p["slug"] for p in people]
        self.assertEqual(len(set(ids)), 13)
        self.assertEqual(len(set(slugs_)), 13)
        self.assertEqual(set(ids), set(WA_FEDERAL) | {"teresa-fox-wa06"})
        cids = [c["id"] for p in people for c in p["commitments"]]
        self.assertEqual(len(cids), len(set(cids)))
        self.assertEqual(d["meta"]["status"], "senate_rollout_live")
        for p in people:
            self.assertTrue(cr.summarize(p, doc=d)["items"], p["id"])

    def test_all_twelve_wa_federal_incumbents_render(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        by_id = {p["id"]: p for p in d["people"]}
        for bid, path in WA_FEDERAL.items():
            with self.subTest(bid):
                self.assertEqual(FP(bid), path)
                r = self.c.get(path)
                self.assertEqual(r.status_code, 200)
                h = r.get_data(as_text=True)
                self.assertIn('<link rel="canonical" href="https://weelect.org%s">' % path, h)
                self.assertIn('id="consistency-record"', h)
                s = cr.summarize(by_id[bid], doc=d)
                items = re.findall(r'<details class="bs-details cr-receipt" id="(cr-[^"]+)" data-cr-category="([^"]+)"', h)
                self.assertEqual(len(items), len(s["items"]))
                anchors = {a for a, _ in items}
                self.assertEqual(len(anchors), len(items))
                perma = re.findall(r'class="cr-permalink" href="#([^"]+)"', h)
                self.assertTrue(perma)
                self.assertTrue(set(perma) <= anchors, (path, set(perma) - anchors))
                for k, n in s["counts"].items():
                    if n > 0:
                        self.assertIn('class="cr-count-btn" data-cr-filter="%s"' % k, h)
                text = html_mod.unescape(re.sub(r"<[^>]+>", " ", h))
                for bad in ('""', "““", "””", '“"', '"”', "“”"):
                    self.assertNotIn(bad, text, (path, bad))
                for q in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S):
                    q = html_mod.unescape(q).strip()
                    self.assertFalse(q[1] in '"“' or q[-2] in '"”', (path, q))

    def test_reclassified_counts_and_wa06_entries_intact(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        by_id = {p["id"]: p for p in d["people"]}
        self.assertEqual([p["id"] for p in d["people"][:2]], ["R000621", "teresa-fox-wa06"])
        expected = {
            "D000617": (4, 0, 1, 0),  # DelBene SD-4 -> explained_change
            "B001322": (4, 1, 0, 0),  # Baumgartner MB-5 -> in_progress_partial
            "S000510": (2, 0, 3, 0),  # Smith AS-3 -> explained_change
            "S001159": (3, 0, 2, 0),  # Strickland MS-5, MS-1 -> explained_change
            "M001111": (4, 0, 1, 0),
            "R000621": (3, 3, 1, 0),
        }
        order = ("followed_through", "in_progress_partial", "explained_change", "unexplained_reversal")
        for bid, want in expected.items():
            with self.subTest(bid):
                counts = cr.summarize(by_id[bid], doc=d)["counts"]
                self.assertEqual(tuple(counts[k] for k in order), want)

SENATE_BATCH2 = {
    "M001153": ("/official/ak/lisa-murkowski", (3, 1, 1, 0)),
    "S001198": ("/official/ak/dan-sullivan", (5, 0, 0, 0)),
    "B001319": ("/official/al/katie-boyd-britt", (5, 0, 0, 0)),
    "T000278": ("/official/al/tommy-tuberville", (5, 0, 0, 0)),
    "B001236": ("/official/ar/john-boozman", (5, 0, 0, 0)),
    "C001095": ("/official/ar/tom-cotton", (5, 0, 0, 0)),
    "G000574": ("/official/az/ruben-gallego", (4, 0, 1, 0)),
    "K000377": ("/official/az/mark-kelly", (4, 0, 1, 0)),
    "P000145": ("/official/ca/alex-padilla", (4, 0, 1, 0)),
    "S001150": ("/official/ca/adam-b-schiff", (4, 0, 1, 0)),
    "B001267": ("/official/co/michael-f-bennet", (3, 0, 2, 0)),
    "H000273": ("/official/co/john-w-hickenlooper", (4, 0, 1, 0)),
}


class SenateBatch2(Base):
    """Preview-only Senate Batch 2: 12 U.S. Senators (AK, AL, AR, AZ, CA, CO), appended after the 13 live WA entries."""

    def test_twentyfive_people_unique_ids_slugs_and_commitments(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        people = d["people"][:25]  # the 25 live WA + Senate Batch 2 entries stay first; later preview batches are appended after them
        self.assertGreaterEqual(len(d["people"]), 25)
        self.assertEqual([p["id"] for p in people[13:]], list(SENATE_BATCH2))
        ids = [p["id"] for p in people]
        slugs_ = [p["slug"] for p in people]
        self.assertEqual(len(set(ids)), 25)
        self.assertEqual(len(set(slugs_)), 25)
        cids = [c["id"] for p in people for c in p["commitments"]]
        self.assertEqual(len(cids), 127)
        self.assertEqual(len(set(cids)), 127)
        self.assertEqual(sum(len(p["commitments"]) for p in people[13:]), 60)
        self.assertEqual(d["meta"]["status"], "senate_rollout_live")
        order = ("followed_through", "in_progress_partial", "explained_change", "unexplained_reversal")
        for bid, (path, want) in SENATE_BATCH2.items():
            with self.subTest(bid):
                p = next(x for x in people if x["id"] == bid)
                counts = cr.summarize(p, doc=d)["counts"]
                self.assertEqual(tuple(counts[k] for k in order), want)

    def test_all_twelve_senators_render(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        by_id = {p["id"]: p for p in d["people"]}
        for bid, (path, want) in SENATE_BATCH2.items():
            with self.subTest(bid):
                self.assertEqual(FP(bid), path)
                r = self.c.get(path)
                self.assertEqual(r.status_code, 200)
                h = r.get_data(as_text=True)
                self.assertIn('<link rel="canonical" href="https://weelect.org%s">' % path, h)
                self.assertIn('id="consistency-record"', h)
                s = cr.summarize(by_id[bid], doc=d)
                items = re.findall(r'<details class="bs-details cr-receipt" id="(cr-[^"]+)" data-cr-category="([^"]+)"', h)
                self.assertEqual(len(items), len(s["items"]))
                self.assertEqual(len(items), 5)
                anchors = {a for a, _ in items}
                self.assertEqual(len(anchors), len(items))
                perma = re.findall(r'class="cr-permalink" href="#([^"]+)"', h)
                self.assertTrue(perma)
                self.assertTrue(set(perma) <= anchors, (path, set(perma) - anchors))
                for k, n in s["counts"].items():
                    if n > 0:
                        self.assertIn('class="cr-count-btn" data-cr-filter="%s"' % k, h)
                m = re.search(r'<dl class="cr-counts">(.*?)</dl>', h, re.S)
                shown = tuple(int(x) for x in re.findall(r'class="cr-count-(?:btn|plain)"[^>]*>\s*(\d+)\s*<', m.group(1)))
                self.assertEqual(shown, want, path)
                text = html_mod.unescape(re.sub(r"<[^>]+>", " ", h))
                for bad in ('""', "““", "””", '“"', '"”', "“”"):
                    self.assertNotIn(bad, text, (path, bad))
                for q in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S):
                    q = html_mod.unescape(q).strip()
                    self.assertFalse(q[1] in '"“' or q[-2] in '"”', (path, q))


SENATE_BATCH3 = {
    "B001277": ("/official/ct/richard-blumenthal", (5, 0, 0, 0)),
    "M001169": ("/official/ct/christopher-murphy", (5, 0, 0, 0)),
    "B001303": ("/official/de/lisa-blunt-rochester", (4, 0, 1, 0)),
    "C001088": ("/official/de/christopher-a-coons", (5, 0, 0, 0)),
    "M001244": ("/official/fl/ashley-moody", (5, 0, 0, 0)),
    "S001217": ("/official/fl/rick-scott", (4, 1, 0, 0)),
    "O000174": ("/official/ga/jon-ossoff", (4, 0, 1, 0)),
    "W000790": ("/official/ga/raphael-g-warnock", (4, 0, 1, 0)),
    "H001042": ("/official/hi/mazie-k-hirono", (5, 0, 0, 0)),
    "S001194": ("/official/hi/brian-schatz", (3, 0, 2, 0)),
    "E000295": ("/official/ia/joni-ernst", (5, 0, 0, 0)),
    "G000386": ("/official/ia/chuck-grassley", (4, 0, 1, 0)),
}


class SenateBatch3(Base):
    """Preview-only Senate Batch 3: 12 U.S. Senators (CT, DE, FL, GA, HI, IA), appended after the 25 live entries."""

    def test_thirtyseven_people_unique_ids_slugs_and_commitments(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        people = d["people"][:37]  # the 37 live entries stay first; later preview batches are appended after them
        self.assertGreaterEqual(len(d["people"]), 37)
        self.assertEqual([p["id"] for p in people[25:]], list(SENATE_BATCH3))
        ids = [p["id"] for p in people]
        slugs_ = [p["slug"] for p in people]
        self.assertEqual(len(set(ids)), 37)
        self.assertEqual(len(set(slugs_)), 37)
        cids = [c["id"] for p in people for c in p["commitments"]]
        self.assertEqual(len(cids), 187)
        self.assertEqual(len(set(cids)), 187)
        self.assertEqual(sum(len(p["commitments"]) for p in people[25:]), 60)
        self.assertEqual(d["meta"]["status"], "senate_rollout_live")
        # The 25 live WA + Senate Batch 2 entries (and meta) are preserved intact and in order.
        try:
            import subprocess
            raw = subprocess.run(["git", "show", "a480137:data/integrity.json"], cwd=ROOT,
                                 capture_output=True, text=True, timeout=20)
            live = json.loads(raw.stdout) if raw.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            live = None
        if live is not None:
            live_people = live["people"]
            for _p in live_people:
                if _p.get("party") == "Democrat":
                    _p["party"] = "Democratic"  # older entries normalized from Democrat to Democratic
            self.assertEqual(people[:25], live_people)
            self.assertEqual(d["meta"], live["meta"])
        self.assertEqual([p["id"] for p in people[13:25]], list(SENATE_BATCH2))
        order = ("followed_through", "in_progress_partial", "explained_change", "unexplained_reversal")
        for bid, (path, want) in SENATE_BATCH3.items():
            with self.subTest(bid):
                p = next(x for x in people if x["id"] == bid)
                s = cr.summarize(p, doc=d)
                self.assertEqual(tuple(s["counts"][k] for k in order), want)
                self.assertEqual(len(s["items"]), 5)

    def test_all_twelve_senators_render(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        by_id = {p["id"]: p for p in d["people"]}
        for bid, (path, want) in SENATE_BATCH3.items():
            with self.subTest(bid):
                self.assertEqual(FP(bid), path)
                r = self.c.get(path)
                self.assertEqual(r.status_code, 200)
                h = r.get_data(as_text=True)
                self.assertIn('<link rel="canonical" href="https://weelect.org%s">' % path, h)
                self.assertIn('id="consistency-record"', h)
                s = cr.summarize(by_id[bid], doc=d)
                items = re.findall(r'<details class="bs-details cr-receipt" id="(cr-[^"]+)" data-cr-category="([^"]+)"', h)
                self.assertEqual(len(items), len(s["items"]))
                self.assertEqual(len(items), 5)
                anchors = {a for a, _ in items}
                self.assertEqual(len(anchors), len(items))
                perma = re.findall(r'class="cr-permalink" href="#([^"]+)"', h)
                self.assertEqual(len(perma), 5)
                self.assertTrue(set(perma) <= anchors, (path, set(perma) - anchors))
                for k, n in s["counts"].items():
                    if n > 0:
                        self.assertIn('class="cr-count-btn" data-cr-filter="%s"' % k, h)
                    else:
                        self.assertNotIn('data-cr-filter="%s"' % k, h)
                m = re.search(r'<dl class="cr-counts">(.*?)</dl>', h, re.S)
                shown = tuple(int(x) for x in re.findall(r'class="cr-count-(?:btn|plain)"[^>]*>\s*(\d+)\s*<', m.group(1)))
                self.assertEqual(shown, want, path)
                text = html_mod.unescape(re.sub(r"<[^>]+>", " ", h))
                for bad in ('""', "““", "””", '“"', '"”', "“”"):
                    self.assertNotIn(bad, text, (path, bad))
                for q in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S):
                    q = html_mod.unescape(q).strip()
                    self.assertFalse(q[1] in '"“' or q[-2] in '"”', (path, q))


SENATE_BATCH4 = {
    "C000880": ("/official/id/mike-crapo", (5, 0, 0, 0)),
    "R000584": ("/official/id/james-e-risch", (5, 0, 0, 0)),
    "D000622": ("/official/il/tammy-duckworth", (4, 0, 1, 0)),
    "D000563": ("/official/il/richard-j-durbin", (3, 0, 2, 0)),
    "B001299": ("/official/in/jim-banks", (5, 0, 0, 0)),
    "Y000064": ("/official/in/todd-young", (4, 0, 1, 0)),
    "M001198": ("/official/ks/roger-marshall", (5, 0, 0, 0)),
    "M000934": ("/official/ks/jerry-moran", (4, 1, 0, 0)),
    "M000355": ("/official/ky/mitch-mcconnell", (5, 0, 0, 0)),
    "P000603": ("/official/ky/rand-paul", (5, 0, 0, 0)),
    "C001075": ("/official/la/bill-cassidy", (5, 0, 0, 0)),
    "K000393": ("/official/la/john-kennedy", (5, 0, 0, 0)),
}


class SenateBatch4(Base):
    """Preview-only Senate Batch 4: 12 U.S. Senators (ID, IL, IN, KS, KY, LA), appended after the 37 live entries."""

    def test_fortynine_people_unique_ids_slugs_and_commitments(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        people = d["people"][:49]  # the 49 live entries stay first; later preview batches are appended after them
        self.assertGreaterEqual(len(d["people"]), 49)
        self.assertEqual([p["id"] for p in people[37:]], list(SENATE_BATCH4))
        ids = [p["id"] for p in people]
        slugs_ = [p["slug"] for p in people]
        self.assertEqual(len(set(ids)), 49)
        self.assertEqual(len(set(slugs_)), 49)
        cids = [c["id"] for p in people for c in p["commitments"]]
        self.assertEqual(len(cids), 247)
        self.assertEqual(len(set(cids)), 247)
        self.assertEqual(sum(len(p["commitments"]) for p in people[37:]), 60)
        self.assertEqual(d["meta"]["status"], "senate_rollout_live")
        # The 37 live WA + Senate Batch 2 + Batch 3 entries (and meta) are preserved intact and in order.
        try:
            import subprocess
            raw = subprocess.run(["git", "show", "c36ae2d:data/integrity.json"], cwd=ROOT,
                                 capture_output=True, text=True, timeout=20)
            live = json.loads(raw.stdout) if raw.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            live = None
        self.assertIsNotNone(live, "could not read c36ae2d:data/integrity.json for the preservation check")
        live_people = live["people"]
        for _p in live_people:
            if _p.get("party") == "Democrat":
                _p["party"] = "Democratic"  # older entries normalized from Democrat to Democratic
        self.assertEqual(people[:37], live_people)
        self.assertEqual(d["meta"], live["meta"])
        order = ("followed_through", "in_progress_partial", "explained_change", "unexplained_reversal")
        for bid, (path, want) in SENATE_BATCH4.items():
            with self.subTest(bid):
                p = next(x for x in people if x["id"] == bid)
                s = cr.summarize(p, doc=d)
                self.assertEqual(tuple(s["counts"][k] for k in order), want)
                self.assertEqual(len(s["items"]), 5)

    def test_all_twelve_senators_render(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        by_id = {p["id"]: p for p in d["people"]}
        for bid, (path, want) in SENATE_BATCH4.items():
            with self.subTest(bid):
                self.assertEqual(FP(bid), path)
                r = self.c.get(path)
                self.assertEqual(r.status_code, 200)
                h = r.get_data(as_text=True)
                self.assertIn('<link rel="canonical" href="https://weelect.org%s">' % path, h)
                self.assertIn('id="consistency-record"', h)
                s = cr.summarize(by_id[bid], doc=d)
                items = re.findall(r'<details class="bs-details cr-receipt" id="(cr-[^"]+)" data-cr-category="([^"]+)"', h)
                self.assertEqual(len(items), len(s["items"]))
                self.assertEqual(len(items), 5)
                anchors = {a for a, _ in items}
                self.assertEqual(len(anchors), len(items))
                perma = re.findall(r'class="cr-permalink" href="#([^"]+)"', h)
                self.assertEqual(len(perma), 5)
                self.assertTrue(set(perma) <= anchors, (path, set(perma) - anchors))
                for k, n in s["counts"].items():
                    if n > 0:
                        self.assertIn('class="cr-count-btn" data-cr-filter="%s"' % k, h)
                    else:
                        self.assertNotIn('data-cr-filter="%s"' % k, h)
                m = re.search(r'<dl class="cr-counts">(.*?)</dl>', h, re.S)
                shown = tuple(int(x) for x in re.findall(r'class="cr-count-(?:btn|plain)"[^>]*>\s*(\d+)\s*<', m.group(1)))
                self.assertEqual(shown, want, path)
                text = html_mod.unescape(re.sub(r"<[^>]+>", " ", h))
                for bad in ('""', "\u201c\u201c", "\u201d\u201d", '\u201c"', '"\u201d', "\u201c\u201d"):
                    self.assertNotIn(bad, text, (path, bad))
                for q in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S):
                    q = html_mod.unescape(q).strip()
                    self.assertFalse(q[1] in '"\u201c' or q[-2] in '"\u201d', (path, q))



SENATE_BATCH5 = {
    "M000133": ("/official/ma/edward-j-markey", (5, 0, 0, 0)),
    "W000817": ("/official/ma/elizabeth-warren", (5, 0, 0, 0)),
    "A000382": ("/official/md/angela-d-alsobrooks", (4, 0, 1, 0)),
    "V000128": ("/official/md/chris-van-hollen", (5, 0, 0, 0)),
    "C001035": ("/official/me/susan-m-collins", (3, 0, 2, 0)),
    "K000383": ("/official/me/angus-s-king-jr", (3, 0, 2, 0)),
    "P000595": ("/official/mi/gary-c-peters", (4, 0, 1, 0)),
    "S001208": ("/official/mi/elissa-slotkin", (4, 0, 1, 0)),
    "K000367": ("/official/mn/amy-klobuchar", (5, 0, 0, 0)),
    "S001203": ("/official/mn/tina-smith", (5, 0, 0, 0)),
    "H001089": ("/official/mo/josh-hawley", (3, 0, 2, 0)),
    "S001227": ("/official/mo/eric-schmitt", (5, 0, 0, 0)),
}


class SenateBatch5(Base):
    """Preview-only Senate Batch 5: 12 U.S. Senators (MA, MD, ME, MI, MN, MO), appended after the 49 live entries."""

    def test_sixtyone_people_unique_ids_slugs_and_commitments(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        people = d["people"][:61]  # the 61 live entries stay first; later preview batches are appended after them
        self.assertGreaterEqual(len(d["people"]), 61)
        self.assertEqual([p["id"] for p in people[49:]], list(SENATE_BATCH5))
        ids = [p["id"] for p in people]
        slugs_ = [p["slug"] for p in people]
        self.assertEqual(len(set(ids)), 61)
        self.assertEqual(len(set(slugs_)), 61)
        cids = [c["id"] for p in people for c in p["commitments"]]
        self.assertEqual(len(cids), 307)
        self.assertEqual(len(set(cids)), 307)
        self.assertEqual(sum(len(p["commitments"]) for p in people[49:]), 60)
        self.assertEqual(d["meta"]["status"], "senate_rollout_live")
        # The 49 live WA + Senate Batch 2 + Batch 3 + Batch 4 entries (and meta) are preserved intact and in order.
        try:
            import subprocess
            raw = subprocess.run(["git", "show", "1f2a3a7:data/integrity.json"], cwd=ROOT,
                                 capture_output=True, text=True, timeout=20)
            live = json.loads(raw.stdout) if raw.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            live = None
        self.assertIsNotNone(live, "could not read 1f2a3a7:data/integrity.json for the preservation check")
        live_people = live["people"]
        for _p in live_people:
            if _p.get("party") == "Democrat":
                _p["party"] = "Democratic"  # older entries normalized from Democrat to Democratic
        self.assertEqual(people[:49], live_people)
        self.assertEqual(d["meta"], live["meta"])
        order = ("followed_through", "in_progress_partial", "explained_change", "unexplained_reversal")
        for bid, (path, want) in SENATE_BATCH5.items():
            with self.subTest(bid):
                p = next(x for x in people if x["id"] == bid)
                s = cr.summarize(p, doc=d)
                self.assertEqual(tuple(s["counts"][k] for k in order), want)
                self.assertEqual(len(s["items"]), 5)

    def test_all_twelve_senators_render(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        by_id = {p["id"]: p for p in d["people"]}
        for bid, (path, want) in SENATE_BATCH5.items():
            with self.subTest(bid):
                self.assertEqual(FP(bid), path)
                r = self.c.get(path)
                self.assertEqual(r.status_code, 200)
                h = r.get_data(as_text=True)
                self.assertIn('<link rel="canonical" href="https://weelect.org%s">' % path, h)
                self.assertIn('id="consistency-record"', h)
                s = cr.summarize(by_id[bid], doc=d)
                items = re.findall(r'<details class="bs-details cr-receipt" id="(cr-[^"]+)" data-cr-category="([^"]+)"', h)
                self.assertEqual(len(items), len(s["items"]))
                self.assertEqual(len(items), 5)
                anchors = {a for a, _ in items}
                self.assertEqual(len(anchors), len(items))
                perma = re.findall(r'class="cr-permalink" href="#([^"]+)"', h)
                self.assertEqual(len(perma), 5)
                self.assertTrue(set(perma) <= anchors, (path, set(perma) - anchors))
                for k, n in s["counts"].items():
                    if n > 0:
                        self.assertIn('class="cr-count-btn" data-cr-filter="%s"' % k, h)
                    else:
                        self.assertNotIn('data-cr-filter="%s"' % k, h)
                m = re.search(r'<dl class="cr-counts">(.*?)</dl>', h, re.S)
                shown = tuple(int(x) for x in re.findall(r'class="cr-count-(?:btn|plain)"[^>]*>\s*(\d+)\s*<', m.group(1)))
                self.assertEqual(shown, want, path)
                text = html_mod.unescape(re.sub(r"<[^>]+>", " ", h))
                for bad in ('""', "\u201c\u201c", "\u201d\u201d", '\u201c"', '"\u201d', "\u201c\u201d"):
                    self.assertNotIn(bad, text, (path, bad))
                for q in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S):
                    q = html_mod.unescape(q).strip()
                    self.assertFalse(q[1] in '"\u201c' or q[-2] in '"\u201d', (path, q))



SENATE_BATCH6 = {
    "H001079": ("/official/ms/cindy-hyde-smith", (5, 0, 0, 0)),
    "W000437": ("/official/ms/roger-f-wicker", (5, 0, 0, 0)),
    "D000618": ("/official/mt/steve-daines", (5, 0, 0, 0)),
    "S001232": ("/official/mt/tim-sheehy", (5, 0, 0, 0)),
    "B001305": ("/official/nc/ted-budd", (4, 0, 1, 0)),
    "T000476": ("/official/nc/thom-tillis", (5, 0, 0, 0)),
    "C001096": ("/official/nd/kevin-cramer", (5, 0, 0, 0)),
    "H001061": ("/official/nd/john-hoeven", (4, 0, 1, 0)),
    "F000463": ("/official/ne/deb-fischer", (5, 0, 0, 0)),
    "R000618": ("/official/ne/pete-ricketts", (5, 0, 0, 0)),
    "H001076": ("/official/nh/margaret-wood-hassan", (2, 0, 3, 0)),
    "S001181": ("/official/nh/jeanne-shaheen", (3, 0, 2, 0)),
}


class SenateBatch6(Base):
    """Preview-only Senate Batch 6: 12 U.S. Senators (MS, MT, NC, ND, NE, NH), appended after the 61 live entries."""

    def test_seventythree_people_unique_ids_slugs_and_commitments(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        people = d["people"][:73]  # the 73 live entries stay first; later preview batches are appended after them
        self.assertGreaterEqual(len(d["people"]), 73)
        self.assertEqual([p["id"] for p in people[61:]], list(SENATE_BATCH6))
        ids = [p["id"] for p in people]
        slugs_ = [p["slug"] for p in people]
        self.assertEqual(len(set(ids)), 73)
        self.assertEqual(len(set(slugs_)), 73)
        cids = [c["id"] for p in people for c in p["commitments"]]
        self.assertEqual(len(cids), 367)
        self.assertEqual(len(set(cids)), 367)
        self.assertEqual(sum(len(p["commitments"]) for p in people[61:]), 60)
        self.assertEqual(d["meta"]["status"], "senate_rollout_live")
        # The 61 live WA + Senate Batch 2-5 entries (and meta) are preserved intact and in order.
        try:
            import subprocess
            raw = subprocess.run(["git", "show", "8174f0e:data/integrity.json"], cwd=ROOT,
                                 capture_output=True, text=True, timeout=20)
            live = json.loads(raw.stdout) if raw.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            live = None
        self.assertIsNotNone(live, "could not read 8174f0e:data/integrity.json for the preservation check")
        live_people = live["people"]
        for _p in live_people:
            if _p.get("party") == "Democrat":
                _p["party"] = "Democratic"  # older entries normalized from Democrat to Democratic
        self.assertEqual(people[:61], live_people)
        self.assertEqual(d["meta"], live["meta"])
        order = ("followed_through", "in_progress_partial", "explained_change", "unexplained_reversal")
        for bid, (path, want) in SENATE_BATCH6.items():
            with self.subTest(bid):
                p = next(x for x in people if x["id"] == bid)
                s = cr.summarize(p, doc=d)
                self.assertEqual(tuple(s["counts"][k] for k in order), want)
                self.assertEqual(len(s["items"]), 5)

    def test_all_twelve_senators_render(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        by_id = {p["id"]: p for p in d["people"]}
        for bid, (path, want) in SENATE_BATCH6.items():
            with self.subTest(bid):
                self.assertEqual(FP(bid), path)
                r = self.c.get(path)
                self.assertEqual(r.status_code, 200)
                h = r.get_data(as_text=True)
                self.assertIn('<link rel="canonical" href="https://weelect.org%s">' % path, h)
                self.assertIn('id="consistency-record"', h)
                s = cr.summarize(by_id[bid], doc=d)
                items = re.findall(r'<details class="bs-details cr-receipt" id="(cr-[^"]+)" data-cr-category="([^"]+)"', h)
                self.assertEqual(len(items), len(s["items"]))
                self.assertEqual(len(items), 5)
                anchors = {a for a, _ in items}
                self.assertEqual(len(anchors), len(items))
                perma = re.findall(r'class="cr-permalink" href="#([^"]+)"', h)
                self.assertEqual(len(perma), 5)
                self.assertTrue(set(perma) <= anchors, (path, set(perma) - anchors))
                for k, n in s["counts"].items():
                    if n > 0:
                        self.assertIn('class="cr-count-btn" data-cr-filter="%s"' % k, h)
                    else:
                        self.assertNotIn('data-cr-filter="%s"' % k, h)
                m = re.search(r'<dl class="cr-counts">(.*?)</dl>', h, re.S)
                shown = tuple(int(x) for x in re.findall(r'class="cr-count-(?:btn|plain)"[^>]*>\s*(\d+)\s*<', m.group(1)))
                self.assertEqual(shown, want, path)
                text = html_mod.unescape(re.sub(r"<[^>]+>", " ", h))
                for bad in ('""', "\u201c\u201c", "\u201d\u201d", '\u201c"', '"\u201d', "\u201c\u201d"):
                    self.assertNotIn(bad, text, (path, bad))
                for q in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S):
                    q = html_mod.unescape(q).strip()
                    self.assertFalse(q[1] in '"\u201c' or q[-2] in '"\u201d', (path, q))



SENATE_BATCH7 = {
    "B001288": ("/official/nj/cory-a-booker", (4, 0, 1, 0)),
    "K000394": ("/official/nj/andy-kim", (5, 0, 0, 0)),
    "H001046": ("/official/nm/martin-heinrich", (5, 0, 0, 0)),
    "L000570": ("/official/nm/ben-ray-lujan", (5, 0, 0, 0)),
    "C001113": ("/official/nv/catherine-cortez-masto", (3, 0, 2, 0)),
    "R000608": ("/official/nv/jacky-rosen", (3, 0, 2, 0)),
    "G000555": ("/official/ny/kirsten-e-gillibrand", (3, 0, 2, 0)),
    "S000148": ("/official/ny/charles-e-schumer", (3, 0, 2, 0)),
    "H001104": ("/official/oh/jon-husted", (5, 0, 0, 0)),
    "M001242": ("/official/oh/bernie-moreno", (5, 0, 0, 0)),
    "A000383": ("/official/ok/alan-armstrong", (5, 0, 0, 0)),
    "L000575": ("/official/ok/james-lankford", (5, 0, 0, 0)),
}


class SenateBatch7(Base):
    """Preview-only Senate Batch 7: 12 U.S. Senators (NJ, NM, NV, NY, OH, OK), appended after the 73 live entries."""

    def test_eightyfive_people_unique_ids_slugs_and_commitments(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        people = d["people"][:85]  # the 85 live entries stay first; later preview batches are appended after them
        self.assertGreaterEqual(len(d["people"]), 85)
        self.assertEqual([p["id"] for p in people[73:]], list(SENATE_BATCH7))
        ids = [p["id"] for p in people]
        slugs_ = [p["slug"] for p in people]
        self.assertEqual(len(set(ids)), 85)
        self.assertEqual(len(set(slugs_)), 85)
        cids = [c["id"] for p in people for c in p["commitments"]]
        self.assertEqual(len(cids), 427)
        self.assertEqual(len(set(cids)), 427)
        self.assertEqual(sum(len(p["commitments"]) for p in people[73:]), 60)
        self.assertEqual(d["meta"]["status"], "senate_rollout_live")
        # The 73 live WA + Senate Batch 2-6 entries (and meta) are preserved intact and in order.
        try:
            import subprocess
            raw = subprocess.run(["git", "show", "351538e:data/integrity.json"], cwd=ROOT,
                                 capture_output=True, text=True, timeout=20)
            live = json.loads(raw.stdout) if raw.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            live = None
        self.assertIsNotNone(live, "could not read 351538e:data/integrity.json for the preservation check")
        live_people = live["people"]
        for _p in live_people:
            if _p.get("party") == "Democrat":
                _p["party"] = "Democratic"  # older entries normalized from Democrat to Democratic
        self.assertEqual(people[:73], live_people)
        self.assertEqual(d["meta"], live["meta"])
        order = ("followed_through", "in_progress_partial", "explained_change", "unexplained_reversal")
        for bid, (path, want) in SENATE_BATCH7.items():
            with self.subTest(bid):
                p = next(x for x in people if x["id"] == bid)
                s = cr.summarize(p, doc=d)
                self.assertEqual(tuple(s["counts"][k] for k in order), want)
                self.assertEqual(len(s["items"]), 5)

    def test_all_twelve_senators_render(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        by_id = {p["id"]: p for p in d["people"]}
        for bid, (path, want) in SENATE_BATCH7.items():
            with self.subTest(bid):
                self.assertEqual(FP(bid), path)
                r = self.c.get(path)
                self.assertEqual(r.status_code, 200)
                h = r.get_data(as_text=True)
                self.assertIn('<link rel="canonical" href="https://weelect.org%s">' % path, h)
                self.assertIn('id="consistency-record"', h)
                s = cr.summarize(by_id[bid], doc=d)
                items = re.findall(r'<details class="bs-details cr-receipt" id="(cr-[^"]+)" data-cr-category="([^"]+)"', h)
                self.assertEqual(len(items), len(s["items"]))
                self.assertEqual(len(items), 5)
                anchors = {a for a, _ in items}
                self.assertEqual(len(anchors), len(items))
                perma = re.findall(r'class="cr-permalink" href="#([^"]+)"', h)
                self.assertEqual(len(perma), 5)
                self.assertTrue(set(perma) <= anchors, (path, set(perma) - anchors))
                for k, n in s["counts"].items():
                    if n > 0:
                        self.assertIn('class="cr-count-btn" data-cr-filter="%s"' % k, h)
                    else:
                        self.assertNotIn('data-cr-filter="%s"' % k, h)
                m = re.search(r'<dl class="cr-counts">(.*?)</dl>', h, re.S)
                shown = tuple(int(x) for x in re.findall(r'class="cr-count-(?:btn|plain)"[^>]*>\s*(\d+)\s*<', m.group(1)))
                self.assertEqual(shown, want, path)
                text = html_mod.unescape(re.sub(r"<[^>]+>", " ", h))
                for bad in ('""', "\u201c\u201c", "\u201d\u201d", '\u201c"', '"\u201d', "\u201c\u201d"):
                    self.assertNotIn(bad, text, (path, bad))
                for q in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S):
                    q = html_mod.unescape(q).strip()
                    self.assertFalse(q[1] in '"\u201c' or q[-2] in '"\u201d', (path, q))



SENATE_BATCH8 = {
    "M001176": ("/official/or/jeff-merkley", (5, 0, 0, 0)),
    "W000779": ("/official/or/ron-wyden", (5, 0, 0, 0)),
    "F000479": ("/official/pa/john-fetterman", (4, 0, 1, 0)),
    "M001243": ("/official/pa/david-mccormick", (5, 0, 0, 0)),
    "R000122": ("/official/ri/jack-reed", (5, 0, 0, 0)),
    "W000802": ("/official/ri/sheldon-whitehouse", (4, 0, 1, 0)),
    "G000608": ("/official/sc/darline-graham", (5, 0, 0, 0)),
    "S001184": ("/official/sc/tim-scott", (5, 0, 0, 0)),
    "R000605": ("/official/sd/mike-rounds", (5, 0, 0, 0)),
    "T000250": ("/official/sd/john-thune", (5, 0, 0, 0)),
    "B001243": ("/official/tn/marsha-blackburn", (5, 0, 0, 0)),
    "H000601": ("/official/tn/bill-hagerty", (5, 0, 0, 0)),
}


class SenateBatch8(Base):
    """Preview-only Senate Batch 8: 12 U.S. Senators (OR, PA, RI, SC, SD, TN), appended after the 85 live entries."""

    def test_ninetyseven_people_unique_ids_slugs_and_commitments(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        people = d["people"][:97]  # the 97 live entries stay first; later preview batches are appended after them
        self.assertGreaterEqual(len(d["people"]), 97)
        self.assertEqual([p["id"] for p in people[85:]], list(SENATE_BATCH8))
        ids = [p["id"] for p in people]
        slugs_ = [p["slug"] for p in people]
        self.assertEqual(len(set(ids)), 97)
        self.assertEqual(len(set(slugs_)), 97)
        cids = [c["id"] for p in people for c in p["commitments"]]
        self.assertEqual(len(cids), 487)
        self.assertEqual(len(set(cids)), 487)
        self.assertEqual(sum(len(p["commitments"]) for p in people[85:]), 60)
        self.assertEqual(d["meta"]["status"], "senate_rollout_live")
        # The 85 live WA + Senate Batch 2-7 entries (and meta) are preserved intact and in order.
        try:
            import subprocess
            raw = subprocess.run(["git", "show", "dfb6ee7:data/integrity.json"], cwd=ROOT,
                                 capture_output=True, text=True, timeout=20)
            live = json.loads(raw.stdout) if raw.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            live = None
        self.assertIsNotNone(live, "could not read dfb6ee7:data/integrity.json for the preservation check")
        live_people = live["people"]
        for _p in live_people:
            if _p.get("party") == "Democrat":
                _p["party"] = "Democratic"  # older entries normalized from Democrat to Democratic
        self.assertEqual(people[:85], live_people)
        self.assertEqual(d["meta"], live["meta"])
        order = ("followed_through", "in_progress_partial", "explained_change", "unexplained_reversal")
        for bid, (path, want) in SENATE_BATCH8.items():
            with self.subTest(bid):
                p = next(x for x in people if x["id"] == bid)
                s = cr.summarize(p, doc=d)
                self.assertEqual(tuple(s["counts"][k] for k in order), want)
                self.assertEqual(len(s["items"]), 5)

    def test_all_twelve_senators_render(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        by_id = {p["id"]: p for p in d["people"]}
        for bid, (path, want) in SENATE_BATCH8.items():
            with self.subTest(bid):
                self.assertEqual(FP(bid), path)
                r = self.c.get(path)
                self.assertEqual(r.status_code, 200)
                h = r.get_data(as_text=True)
                self.assertIn('<link rel="canonical" href="https://weelect.org%s">' % path, h)
                self.assertIn('id="consistency-record"', h)
                s = cr.summarize(by_id[bid], doc=d)
                items = re.findall(r'<details class="bs-details cr-receipt" id="(cr-[^"]+)" data-cr-category="([^"]+)"', h)
                self.assertEqual(len(items), len(s["items"]))
                self.assertEqual(len(items), 5)
                anchors = {a for a, _ in items}
                self.assertEqual(len(anchors), len(items))
                perma = re.findall(r'class="cr-permalink" href="#([^"]+)"', h)
                self.assertEqual(len(perma), 5)
                self.assertTrue(set(perma) <= anchors, (path, set(perma) - anchors))
                for k, n in s["counts"].items():
                    if n > 0:
                        self.assertIn('class="cr-count-btn" data-cr-filter="%s"' % k, h)
                    else:
                        self.assertNotIn('data-cr-filter="%s"' % k, h)
                m = re.search(r'<dl class="cr-counts">(.*?)</dl>', h, re.S)
                shown = tuple(int(x) for x in re.findall(r'class="cr-count-(?:btn|plain)"[^>]*>\s*(\d+)\s*<', m.group(1)))
                self.assertEqual(shown, want, path)
                text = html_mod.unescape(re.sub(r"<[^>]+>", " ", h))
                for bad in ('""', "\u201c\u201c", "\u201d\u201d", '\u201c"', '"\u201d', "\u201c\u201d"):
                    self.assertNotIn(bad, text, (path, bad))
                for q in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S):
                    q = html_mod.unescape(q)


SENATE_BATCH9 = {
    "C001056": ("/official/tx/john-cornyn", (5, 0, 0, 0)),
    "C001098": ("/official/tx/ted-cruz", (5, 0, 0, 0)),
    "C001114": ("/official/ut/john-r-curtis", (5, 0, 0, 0)),
    "L000577": ("/official/ut/mike-lee", (5, 0, 0, 0)),
    "K000384": ("/official/va/tim-kaine", (3, 0, 2, 0)),
    "W000805": ("/official/va/mark-r-warner", (3, 0, 2, 0)),
    "S000033": ("/official/vt/bernard-sanders", (5, 0, 0, 0)),
    "W000800": ("/official/vt/peter-welch", (4, 0, 1, 0)),
    "B001230": ("/official/wi/tammy-baldwin", (4, 0, 1, 0)),
    "J000293": ("/official/wi/ron-johnson", (4, 0, 1, 0)),
    "C001047": ("/official/wv/shelley-moore-capito", (5, 0, 0, 0)),
    "J000312": ("/official/wv/james-c-justice", (5, 0, 0, 0)),
}


class SenateBatch9(Base):
    """Preview-only Senate Batch 9: 12 U.S. Senators (TX, UT, VA, VT, WI, WV), appended after the 97 live entries."""

    def test_onehundrednine_people_unique_ids_slugs_and_commitments(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        people = d["people"][:109]  # the 109 live entries stay first; later preview batches are appended after them
        self.assertGreaterEqual(len(d["people"]), 109)
        self.assertEqual([p["id"] for p in people[97:]], list(SENATE_BATCH9))
        ids = [p["id"] for p in people]
        slugs_ = [p["slug"] for p in people]
        self.assertEqual(len(set(ids)), 109)
        self.assertEqual(len(set(slugs_)), 109)
        cids = [c["id"] for p in people for c in p["commitments"]]
        self.assertEqual(len(cids), 547)
        self.assertEqual(len(set(cids)), 547)
        self.assertEqual(sum(len(p["commitments"]) for p in people[97:]), 60)
        self.assertEqual(d["meta"]["status"], "senate_rollout_live")
        # The 97 live WA + Senate Batch 2-8 entries (and meta) are preserved intact and in order.
        try:
            import subprocess
            raw = subprocess.run(["git", "show", "f8ff0e1:data/integrity.json"], cwd=ROOT,
                                 capture_output=True, text=True, timeout=20)
            live = json.loads(raw.stdout) if raw.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            live = None
        self.assertIsNotNone(live, "could not read f8ff0e1:data/integrity.json for the preservation check")
        live_people = live["people"]
        for _p in live_people:
            if _p.get("party") == "Democrat":
                _p["party"] = "Democratic"  # older entries normalized from Democrat to Democratic
        self.assertEqual(people[:97], live_people)
        self.assertEqual(d["meta"], live["meta"])
        order = ("followed_through", "in_progress_partial", "explained_change", "unexplained_reversal")
        for bid, (path, want) in SENATE_BATCH9.items():
            with self.subTest(bid):
                p = next(x for x in people if x["id"] == bid)
                s = cr.summarize(p, doc=d)
                self.assertEqual(tuple(s["counts"][k] for k in order), want)
                self.assertEqual(len(s["items"]), 5)

    def test_all_twelve_senators_render(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        by_id = {p["id"]: p for p in d["people"]}
        for bid, (path, want) in SENATE_BATCH9.items():
            with self.subTest(bid):
                self.assertEqual(FP(bid), path)
                r = self.c.get(path)
                self.assertEqual(r.status_code, 200)
                h = r.get_data(as_text=True)
                self.assertIn('<link rel="canonical" href="https://weelect.org%s">' % path, h)
                self.assertIn('id="consistency-record"', h)
                s = cr.summarize(by_id[bid], doc=d)
                items = re.findall(r'<details class="bs-details cr-receipt" id="(cr-[^"]+)" data-cr-category="([^"]+)"', h)
                self.assertEqual(len(items), len(s["items"]))
                self.assertEqual(len(items), 5)
                anchors = {a for a, _ in items}
                self.assertEqual(len(anchors), len(items))
                perma = re.findall(r'class="cr-permalink" href="#([^"]+)"', h)
                self.assertEqual(len(perma), 5)
                self.assertTrue(set(perma) <= anchors, (path, set(perma) - anchors))
                for k, n in s["counts"].items():
                    if n > 0:
                        self.assertIn('class="cr-count-btn" data-cr-filter="%s"' % k, h)
                    else:
                        self.assertNotIn('data-cr-filter="%s"' % k, h)
                m = re.search(r'<dl class="cr-counts">(.*?)</dl>', h, re.S)
                shown = tuple(int(x) for x in re.findall(r'class="cr-count-(?:btn|plain)"[^>]*>\s*(\d+)\s*<', m.group(1)))
                self.assertEqual(shown, want, path)
                text = html_mod.unescape(re.sub(r"<[^>]+>", " ", h))
                for bad in ('""', "\u201c\u201c", "\u201d\u201d", '\u201c"', '"\u201d', "\u201c\u201d"):
                    self.assertNotIn(bad, text, (path, bad))
                for q in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S):
                    q = html_mod.unescape(q).strip()
                    self.assertFalse(q[1] in '"\u201c' or q[-2] in '"\u201d', (path, q))



SENATE_BATCH10 = {
    "B001261": ("/official/wy/john-barrasso", (5, 0, 0, 0)),
    "L000571": ("/official/wy/cynthia-m-lummis", (5, 0, 0, 0)),
}


class SenateBatch10(Base):
    """Preview-only Senate Batch 10: 2 U.S. Senators (WY), appended after the 109 live entries, completing 100/100 U.S. Senators."""

    def test_onehundredeleven_people_unique_ids_slugs_and_commitments(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        people = d["people"]
        self.assertEqual(len(people), 111)
        self.assertEqual([p["id"] for p in people[109:]], list(SENATE_BATCH10))
        ids = [p["id"] for p in people]
        slugs_ = [p["slug"] for p in people]
        self.assertEqual(len(set(ids)), 111)
        self.assertEqual(len(set(slugs_)), 111)
        cids = [c["id"] for p in people for c in p["commitments"]]
        self.assertEqual(len(cids), 557)
        self.assertEqual(len(set(cids)), 557)
        self.assertEqual(sum(len(p["commitments"]) for p in people[109:]), 10)
        self.assertEqual(d["meta"]["status"], "senate_rollout_live")
        # The 109 live WA + Senate Batch 2-9 entries (and meta) are preserved intact and in order.
        try:
            import subprocess
            raw = subprocess.run(["git", "show", "1b7d70d:data/integrity.json"], cwd=ROOT,
                                 capture_output=True, text=True, timeout=20)
            live = json.loads(raw.stdout) if raw.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            live = None
        self.assertIsNotNone(live, "could not read 1b7d70d:data/integrity.json for the preservation check")
        live_people = live["people"]
        for _p in live_people:
            if _p.get("party") == "Democrat":
                _p["party"] = "Democratic"  # older entries normalized from Democrat to Democratic
        self.assertEqual(people[:109], live_people)
        self.assertEqual(d["meta"], live["meta"])
        order = ("followed_through", "in_progress_partial", "explained_change", "unexplained_reversal")
        for bid, (path, want) in SENATE_BATCH10.items():
            with self.subTest(bid):
                p = next(x for x in people if x["id"] == bid)
                s = cr.summarize(p, doc=d)
                self.assertEqual(tuple(s["counts"][k] for k in order), want)
                self.assertEqual(len(s["items"]), 5)

    def test_both_wyoming_senators_render(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        by_id = {p["id"]: p for p in d["people"]}
        for bid, (path, want) in SENATE_BATCH10.items():
            with self.subTest(bid):
                self.assertEqual(FP(bid), path)
                r = self.c.get(path)
                self.assertEqual(r.status_code, 200)
                h = r.get_data(as_text=True)
                self.assertIn('<link rel="canonical" href="https://weelect.org%s">' % path, h)
                self.assertIn('id="consistency-record"', h)
                s = cr.summarize(by_id[bid], doc=d)
                items = re.findall(r'<details class="bs-details cr-receipt" id="(cr-[^"]+)" data-cr-category="([^"]+)"', h)
                self.assertEqual(len(items), len(s["items"]))
                self.assertEqual(len(items), 5)
                anchors = {a for a, _ in items}
                self.assertEqual(len(anchors), len(items))
                perma = re.findall(r'class="cr-permalink" href="#([^"]+)"', h)
                self.assertEqual(len(perma), 5)
                self.assertTrue(set(perma) <= anchors, (path, set(perma) - anchors))
                for k, n in s["counts"].items():
                    if n > 0:
                        self.assertIn('class="cr-count-btn" data-cr-filter="%s"' % k, h)
                    else:
                        self.assertNotIn('data-cr-filter="%s"' % k, h)
                m = re.search(r'<dl class="cr-counts">(.*?)</dl>', h, re.S)
                shown = tuple(int(x) for x in re.findall(r'class="cr-count-(?:btn|plain)"[^>]*>\s*(\d+)\s*<', m.group(1)))
                self.assertEqual(shown, want, path)
                text = html_mod.unescape(re.sub(r"<[^>]+>", " ", h))
                for bad in ('""', "\u201c\u201c", "\u201d\u201d", '\u201c"', '"\u201d', "\u201c\u201d"):
                    self.assertNotIn(bad, text, (path, bad))
                for q in re.findall(r"<blockquote[^>]*>(.*?)</blockquote>", h, re.S):
                    q = html_mod.unescape(q).strip()
                    self.assertFalse(q[1] in '"\u201c' or q[-2] in '"\u201d', (path, q))

    def test_all_100_current_us_senators_are_covered(self):
        d = json.load(open(os.path.join(ROOT, "data", "integrity.json")))
        legs = json.load(open(os.path.join(ROOT, "data", "legislators-current.json")))
        current = set()
        for leg in legs:
            terms = leg.get("terms") or []
            if terms and terms[-1].get("type") == "sen":
                current.add(leg["id"]["bioguide"])
        self.assertEqual(len(current), 100)
        have = {p["id"] for p in d["people"] if p.get("office") == "U.S. Senator"}
        self.assertEqual(len(have), 100)
        self.assertEqual(have, current)


if __name__ == "__main__":
    unittest.main()
