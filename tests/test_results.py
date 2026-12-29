"""Post-election features: date switch for the Official results box, certified-outcome stamp, officials-elect hook, /results.
Run: python -m unittest discover -s tests
Fake outcomes below are TEST DATA ONLY and are injected in memory; nothing is written to data/."""
import copy, datetime, json, os, re, unittest
from unittest import mock

import app as app_mod
import measures as ms_mod
import results as rs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BEFORE, EDAY, AFTER = datetime.date(2026, 11, 2), datetime.date(2026, 11, 3), datetime.date(2026, 11, 4)
FAKE = {"outcome": "passed", "yes_pct": 54.2, "no_pct": 45.8, "certified_date": "2026-12-05",
        "source_url": "https://example.gov/TEST-DATA-NOT-REAL"}


def _read(path):
    with open(path) as f:
        return f.read()


def first_measure():
    return ms_mod.items()[0]


class DateSwitch(unittest.TestCase):
    def test_phase(self):
        self.assertEqual(rs.phase(datetime.date(2026, 10, 29)), "before")
        self.assertEqual(rs.phase(BEFORE), "before")
        self.assertEqual(rs.phase(EDAY), "election_day")
        self.assertEqual(rs.phase(AFTER), "after")
        self.assertEqual(rs.phase(datetime.date(2027, 1, 20)), "after")

    def test_box_wording(self):
        b = rs.box("ca", BEFORE)
        self.assertEqual(b["text"], "Results will appear on California\u2019s official site after polls close on Nov. 3.")
        self.assertTrue(rs.box("CA", EDAY)["text"].endswith("tonight."))
        a = rs.box("TX", AFTER)
        self.assertIn("official site as counties report", a["text"])
        self.assertIn("unofficial until the state certifies", a["unofficial"])
        self.assertEqual(rs.box("DC", BEFORE)["text"][:47], "Results will appear on the District of Columbia")
        self.assertIsNone(rs.box("PR", AFTER))
        self.assertIsNone(rs.box("", AFTER))

    def test_today_uses_site_clock(self):
        with mock.patch("elections._today", return_value=AFTER):
            self.assertEqual(rs.phase(), "after")


class LinksData(unittest.TestCase):
    def test_all_states_and_dc(self):
        d = json.load(open(os.path.join(ROOT, "data", "official_results.json")))
        self.assertEqual(len(d["states"]), 51)
        self.assertEqual(set(d["states"]), set(rs.STATE_NAMES))
        for code, s in d["states"].items():
            self.assertTrue(s["url"].startswith("https://"), code)
            self.assertIn(s["status"], ("verified", "flagged"), code)
            self.assertTrue(s["agency"], code)
            if s["status"] == "flagged":
                self.assertTrue(s.get("note"), code)


class Stamp(unittest.TestCase):
    def test_outcome_requires_certified_sourced_data(self):
        it = first_measure()
        self.assertIsNone(rs.outcome(ms_mod.get("massachusetts-question-1")))  # Massachusetts is not filled
        self.assertIsNone(rs.outcome(dict(it, outcome="passed")))
        self.assertIsNone(rs.outcome(dict(it, outcome="passed", certified_date="2026-12-05")))
        self.assertIsNone(rs.outcome(dict(it, **dict(FAKE, outcome="won"))))
        self.assertIsNone(rs.outcome(dict(it, **dict(FAKE, source_url="http://insecure.example"))))
        self.assertIsNone(rs.outcome(dict(it, **dict(FAKE, certified_date="soon"))))
        o = rs.outcome(dict(it, **FAKE))
        self.assertEqual((o["label"], o["yes_pct"], o["certified_label"]), ("Passed", 54.2, "Dec. 5, 2026"))
        o = rs.outcome(dict(it, **dict(FAKE, outcome="Failed", yes_pct=150)))
        self.assertEqual(o["label"], "Failed")
        self.assertIsNone(o["yes_pct"])

    def test_ap_dates(self):
        self.assertEqual(rs.ap_date(datetime.date(2027, 1, 3)), "Jan. 3, 2027")
        self.assertEqual(rs.ap_date(datetime.date(2027, 3, 2)), "March 2, 2027")
        self.assertEqual(rs.ap_date(datetime.date(2026, 9, 9)), "Sept. 9, 2026")


class CertifiedMeasures(unittest.TestCase):
    """data/official_results.json 'certified': real outcomes copied from state certified results."""
    def test_entries_are_sourced_and_consistent(self):
        c = rs.links()["certified"]
        self.assertTrue(c["measures"])
        for mid, m in c["measures"].items():
            it = ms_mod.get(mid)
            self.assertIsNotNone(it, mid)
            self.assertIn(it["state"], c["states"], mid)
            self.assertEqual(m["certified_date"], c["states"][it["state"]]["certified_date"], mid)
            self.assertTrue(m["source_url"].startswith("https://"), mid)
            y, n = m["yes_votes"], m["no_votes"]
            self.assertAlmostEqual(m["yes_pct"], round(100 * y / (y + n), 2), places=2, msg=mid)
            self.assertAlmostEqual(m["yes_pct"] + m["no_pct"], 100, delta=0.02, msg=mid)
            need = 60 if it["state"] == "FL" else 50   # Florida amendments need 60%
            self.assertEqual(m["outcome"], "passed" if m["yes_pct"] > need else "failed", mid)
            o = rs.outcome(it)
            if rs.held_state(it["state"]):
                self.assertIsNone(o, mid)   # held states show nothing until the flag is switched on
            else:
                self.assertEqual(o["outcome"], m["outcome"], mid)
        for st in c["not_yet"]:
            self.assertNotIn(st, c["states"])
            self.assertFalse([mid for mid in c["measures"] if ms_mod.get(mid)["state"] == st], st)


class PastTense(unittest.TestCase):
    LEG = [{"name": {"official_full": "Test Rep", "first": "Test", "last": "Rep"}, "id": {"bioguide": "X1"},
            "terms": [{"type": "rep", "state": "AZ", "district": 1, "end": "2027-01-03", "party": "Democrat"}]}]

    def test_federal_office_strings(self):
        import elections
        before = elections._fed_up(self.LEG, "AZ", BEFORE)[0]["detail"]
        after = elections._fed_up(self.LEG, "AZ", AFTER, past=True)[0]["detail"]
        self.assertEqual(before, "All 435 House seats are on the ballot every two years. Seat now held by Test Rep (D).")
        self.assertEqual(after, "All 435 House seats were on the Nov. 3, 2026 ballot. Seat now held by Test Rep (D).")

    def test_results_template_order(self):
        src = _read(os.path.join(ROOT, "templates", "results.html"))
        self.assertLess(src.index("<h2>Federal</h2>"), src.index('{% include "_elections.html" %}'))
        self.assertLess(src.index("<h2>Local</h2>"), src.index('{% include "_elections.html" %}'))
        el = _read(os.path.join(ROOT, "templates", "_elections.html"))
        self.assertIn("Nov. 3, 2026 election", el)
        self.assertIn("What was on the ballot at your address", el)


class Pages(unittest.TestCase):
    def setUp(self):
        self.c = app_mod.app.test_client()

    def get(self, path, day):
        with mock.patch("results.today", return_value=day), mock.patch("elections._today", return_value=day):
            r = self.c.get(path)
        return r, r.get_data(as_text=True)

    def test_measure_page_box_switches_by_date(self):
        it = ms_mod.get("massachusetts-question-1")  # still uncertified; California's first measure is now certified
        r, html = self.get(f"/measures/{it['id']}", BEFORE)
        self.assertEqual(r.status_code, 200)
        self.assertIn('class="offres"', html)
        self.assertIn("after polls close on Nov. 3", html)
        self.assertIn(rs.links()["states"][it["state"]]["url"], html)
        self.assertNotIn("ms-stamp", html)  # no outcome yet: no stamp
        r, html = self.get(f"/measures/{it['id']}", AFTER)
        self.assertIn("as counties report them", html)
        self.assertIn("Counts are unofficial until the state certifies them.", html)
        self.assertNotIn("after polls close on Nov. 3", html)

    def test_stamp_renders_with_fake_data(self):
        it = first_measure()
        fake = dict(copy.deepcopy(it), **FAKE)
        with mock.patch.object(ms_mod, "get", return_value=fake), mock.patch.object(ms_mod, "items", return_value=[fake]):
            r, html = self.get(f"/measures/{it['id']}", AFTER)
        self.assertEqual(r.status_code, 200)
        self.assertIn('aria-label="Certified result: Passed"', html)
        self.assertIn("Yes 54.2% &middot; No 45.8%", html)
        self.assertIn("Certified Dec. 5, 2026", html)
        self.assertIn(FAKE["source_url"], html)

    def no_certified_data(self):
        """Hide the real certified data (official_results.json 'certified', officials_elect.json) to test the empty state."""
        def load(p):
            with open(p) as f:
                d = json.load(f)
            if p == rs.ELECT_PATH:
                return {"entries": []}
            if p == rs.LINKS_PATH:
                d.pop("certified", None)
            return d
        return mock.patch("results._load", side_effect=load)

    def test_results_route_hidden_until_data(self):
        with self.no_certified_data():
            self._hidden_until_data()

    def test_results_route_publishes_with_real_certified_data(self):
        r, html = self.get("/results", AFTER)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Arizona", html)
        self.assertIn("Certified result: Passed", html)
        self.assertIn("/results</loc>", self.c.get("/sitemap.xml").get_data(as_text=True))
        _, idx = self.get("/measures", AFTER)
        self.assertIn('href="/results"', idx)

    def test_measure_pages_past_tense_after_election(self):
        it = first_measure()
        _, before = self.get(f"/measures/{it['id']}", BEFORE)
        self.assertIn("On the ballot Nov. 3, 2026", before)
        self.assertIn("If you vote yes", before)
        _, after = self.get(f"/measures/{it['id']}", AFTER)
        self.assertIn("Was on the Nov. 3, 2026 ballot", after)
        self.assertIn("A yes vote meant", after)
        self.assertIn("A no vote meant", after)
        self.assertNotIn("If you vote yes", after)
        # the Official results box now sits below "What it does"
        self.assertLess(after.index('class="bs-summary"'), after.index('class="offres"'))
        _, idx = self.get("/measures", AFTER)
        self.assertIn("that were on the Nov. 3, 2026 ballot", idx)

    def test_certified_state_box_wording(self):
        self.assertIsNone(rs.outcome(ms_mod.get("ohio-issue-3")))
        _, oh = self.get("/measures/ohio-issue-3", AFTER)
        self.assertIn("Ohio certified its results on Dec. 5, 2026.", oh)
        self.assertNotIn("ms-stamp", oh)
        _, html = self.get("/measures/arizona-proposition-318", AFTER)
        self.assertIn("Arizona certified its results on Nov. 23, 2026.", html)
        self.assertNotIn("Counts are unofficial until the state certifies them.", html)
        self.assertIn('aria-label="Certified result: Passed"', html)
        self.assertIn("Yes 58.7% &middot; No 41.3%", html)

    def test_held_state_shows_nothing(self):
        """Florida is held until its official page says certified (Bob, Nov. 29): no outcome, stamp or Official results box."""
        self.assertIsNone(rs.certified_state("FL"))
        self.assertIsNotNone(rs.held_state("FL"))
        self.assertIsNone(rs.box("FL", AFTER))
        for st in ("AZ", "CO", "MI", "NC", "CA", "MO", "NV", "OH", "VA", "WA"):
            self.assertIsNotNone(rs.certified_state(st), st)
            self.assertIsNone(rs.held_state(st), st)
        _, html = self.get("/measures/florida-amendment-3", AFTER)
        for frag in ('class="ms-stamp', 'class="offres"', "Certified", "not confirmed", "certification", "Official results"):
            self.assertNotIn(frag, html)
        self.assertIn("What it proposed.", html)
        _, recap = self.get("/results", AFTER)
        self.assertNotIn("Florida", recap)
        self.assertIn("17 passed · 11 failed", recap)
        self.assertIn("California", recap)
        self.assertIn("Nevada", recap)
        self.assertNotIn("Require photo ID to vote", recap)  # Ohio Issue 3 totals were not in the official canvass file

    def test_held_state_switches_on_with_one_flag(self):
        doc = json.loads(_read(rs.LINKS_PATH))
        doc["certified"]["states"]["FL"]["source_says_certified"] = True
        with mock.patch("results._load", side_effect=lambda p: doc if p == rs.LINKS_PATH else json.loads(_read(p))):
            self.assertIsNotNone(rs.certified_state("FL"))
            self.assertEqual(rs.outcome(ms_mod.get("florida-amendment-3"))["outcome"], "passed")
            b = rs.box("FL", AFTER)
            self.assertEqual(b["text"], "Florida certified its results on Nov. 17, 2026.")
            self.assertEqual(b["url"], "https://floridaelectionwatch.gov/Amendments")   # not the myflorida frameset

    def test_stamp_sits_with_summary_and_past_labels(self):
        _, html = self.get("/measures/arizona-proposition-318", AFTER)
        self.assertIn("What it proposed.", html)
        self.assertNotIn("What it does.", html)
        self.assertLess(html.index('class="bs-summary"'), html.index('class="ms-stamp'))
        self.assertLess(html.index('class="ms-stamp'), html.index('class="offres"'))
        _, before = self.get("/measures/arizona-proposition-318", BEFORE)
        self.assertIn("What it does.", before)

    def test_elections_panel_measure_links_past_tense(self):
        tpl = _read(os.path.join(ROOT, "templates", "_elections.html"))
        self.assertIn("What yes and no {% if E.past %}meant{% else %}do{% endif %}, and both sides", tpl)
        self.assertIn("Ballotpedia {% if E.past %}listed{% else %}lists{% endif %} no statewide measures", tpl)

    def _hidden_until_data(self):
        r, _ = self.get("/results", AFTER)
        self.assertEqual(r.status_code, 404)
        self.assertNotIn("/results<", self.c.get("/sitemap.xml").get_data(as_text=True))
        _, idx = self.get("/measures", AFTER)
        self.assertNotIn('href="/results"', idx)
        it = first_measure()
        fake = dict(copy.deepcopy(it), **dict(FAKE, outcome="failed"))
        with mock.patch.object(ms_mod, "items", return_value=[fake]):
            r, html = self.get("/results", AFTER)
            sm = self.c.get("/sitemap.xml").get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("0 passed · 1 failed", html)
        self.assertIn("Certified result: Failed", html)
        self.assertIn("/results</loc>", sm)


class OfficialsElect(unittest.TestCase):
    ENTRY = {"kind": "fed", "id": "X000001", "seat": "U.S. House, Test district", "elected_name": "Test Person",
             "takes_office": "2027-01-03", "certified_date": "2026-12-05", "source_url": "https://example.gov/TEST-DATA-NOT-REAL"}

    def entries(self, *es):
        return mock.patch("results._load", side_effect=lambda p: {"entries": list(es)} if p == rs.ELECT_PATH else json.load(open(p)))

    def test_unknown_official_has_no_note(self):
        self.assertIsNone(rs.elect_note("fed", "X000001"))

    def test_real_entries_are_complete_and_match_certified_states(self):
        raw = json.loads(_read(rs.ELECT_PATH))["entries"]
        valid = rs.elect_entries()
        self.assertEqual(len(valid), len(raw))  # nothing silently dropped
        fed = {l["id"]["bioguide"]: l for l in json.loads(_read(os.path.join(ROOT, "data", "legislators-current.json")))}
        states = rs.links()["certified"]["states"]
        for e in valid:
            self.assertEqual(e["kind"], "fed")
            self.assertIn(e["id"], fed, e["seat"])
            st = fed[e["id"]]["terms"][-1]["state"]
            self.assertIn(st, states, e["seat"])
            self.assertEqual(e["certified_date"], states[st]["certified_date"], e["seat"])
            self.assertIs(states[st].get("source_says_certified"), True, e["seat"])
            self.assertTrue(e["source_url"].startswith("https://"), e["seat"])
        with mock.patch("results.today", return_value=AFTER):
            n = rs.elect_note("fed", "S001183", "David Schweikert")
            self.assertEqual(n["text"], "Amish Shah was elected to this seat on Nov. 3, 2026 and takes office Jan. 3, 2027.")
            self.assertTrue(rs.elect_note("fed", "G000565", "Paul A. Gosar")["reelected"])
            self.assertTrue(rs.elect_note("fed", "W000805", "Mark R. Warner")["reelected"])
            self.assertEqual(rs.elect_note("fed", "W000804", "Robert J. Wittman")["elected_name"], "Shannon L. Taylor")
            self.assertIsNone(rs.elect_note("fed", "H001104", "Jon Husted"))  # Ohio Senate take-office date not confirmed
            self.assertIsNone(rs.elect_note("fed", "K000401", "Kevin Kiley"))  # CA district number does not match the 2026 contest

    def test_note_wording_and_expiry(self):
        with self.entries(self.ENTRY), mock.patch("results.today", return_value=AFTER):
            n = rs.elect_note("fed", "X000001", "Someone Else")
            self.assertEqual(n["text"], "Test Person was elected to this seat on Nov. 3, 2026 and takes office Jan. 3, 2027.")
            self.assertTrue(rs.elect_note("fed", "X000001", "test person")["reelected"])
        with self.entries(self.ENTRY), mock.patch("results.today", return_value=datetime.date(2027, 1, 3)):
            self.assertIsNone(rs.elect_note("fed", "X000001"))

    def test_incomplete_entry_ignored(self):
        bad = dict(self.ENTRY); bad.pop("source_url")
        with self.entries(bad):
            self.assertEqual(rs.elect_entries(), [])


if __name__ == "__main__":
    unittest.main()
