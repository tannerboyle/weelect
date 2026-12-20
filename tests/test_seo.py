"""Technical SEO: canonical base URL, robots.txt, sitemap.xml (+ lastmod), Search Console tag, IndexNow key, JSON-LD.
Run: python -m unittest discover -s tests"""
import datetime, json, re, unittest

import slugs as _slugs


def FP(b):
    return _slugs.path_for("fed", b)


def SP(i):
    return _slugs.path_for("st", i)

from unittest import mock
from xml.etree import ElementTree as ET

import app as app_mod
import measures as ms_mod
import seo
import shop

NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def client():
    app_mod.app.config["TESTING"] = True
    return app_mod.app.test_client()


def jsonld(html):
    return [json.loads(b) for b in LD_RE.findall(html)]


class SiteUrl(unittest.TestCase):
    def test_normalize(self):
        n = seo.normalize_site_url
        self.assertEqual(n("HTTPS://WEELECT.ORG"), "https://weelect.org")
        self.assertEqual(n("HTTPS://WeElect.Org/"), "https://weelect.org")
        self.assertEqual(n("  https://weelect.org/  "), "https://weelect.org")
        self.assertEqual(n(""), "https://weelect.org")
        self.assertEqual(n(None), "https://weelect.org")
        self.assertEqual(n("weelect.org"), "https://weelect.org")
        self.assertEqual(n("https://Staging.Example.com/Sub/"), "https://staging.example.com/Sub")

    def test_mixed_case_value_never_leaks(self):
        with mock.patch.object(app_mod, "SITE_URL", seo.normalize_site_url("HTTPS://WEELECT.ORG")):
            c = client()
            home = c.get("/").get_data(as_text=True)
            self.assertIn('<link rel="canonical" href="https://weelect.org/">', home)
            self.assertIn('<meta property="og:url" content="https://weelect.org/">', home)
            for body in (home, c.get("/robots.txt").get_data(as_text=True), c.get("/sitemap.xml").get_data(as_text=True)):
                self.assertNotIn("HTTPS://", body)
                self.assertNotIn("WEELECT.ORG", body)

    def test_shop_site_url_normalized(self):
        with mock.patch.dict("os.environ", {"SITE_URL": "HTTPS://WEELECT.ORG/"}):
            self.assertEqual(shop.site_url(), "https://weelect.org")   # so the CSRF cookie gets its Secure flag


class Robots(unittest.TestCase):
    def setUp(self):
        self.body = client().get("/robots.txt").get_data(as_text=True)

    def rules(self):
        return [l.split(":", 1)[1].strip() for l in self.body.splitlines() if l.startswith("Disallow:")]

    def test_newsletter_page_allowed_endpoints_blocked(self):
        dis = self.rules()
        self.assertNotIn("/newsletter/", dis)
        self.assertFalse(any("/newsletter".startswith(d) for d in dis), dis)   # the signup page itself is crawlable
        self.assertIn("/newsletter/subscribe", dis)
        self.assertIn("/newsletter/confirm", dis)

    def test_ai_crawlers_allowed(self):
        for ua in ("GPTBot", "ClaudeBot", "PerplexityBot", "Google-Extended", "OAI-SearchBot", "CCBot"):
            self.assertIn(f"User-agent: {ua}\n", self.body)
        # One group only: every named bot shares the "*" rules, and nothing blocks the whole site.
        self.assertEqual(self.body.count("Allow: /\n"), 1)
        self.assertNotIn("Disallow: /\n", self.body)
        group = self.body.split("\n\n")[0].splitlines()
        self.assertTrue(all(l.startswith(("User-agent:", "Allow:", "Disallow:")) for l in group))

    def test_sitemap_line(self):
        self.assertIn("\nSitemap: https://weelect.org/sitemap.xml\n", self.body)


class Sitemap(unittest.TestCase):
    def fetch(self, newsletter=True):
        with mock.patch.object(app_mod.nl_mod, "enabled", return_value=newsletter):
            r = client().get("/sitemap.xml")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/xml")
        root = ET.fromstring(r.get_data())
        return {u.find("sm:loc", NS).text: (u.find("sm:lastmod", NS).text if u.find("sm:lastmod", NS) is not None else None)
                for u in root.findall("sm:url", NS)}

    def test_well_formed_and_lowercase(self):
        urls = self.fetch()
        self.assertGreater(len(urls), 500)
        for loc in urls:
            self.assertTrue(loc.startswith("https://weelect.org/"), loc)

    def test_newsletter_agrees_with_robots(self):
        urls = self.fetch(newsletter=True)
        self.assertIn("https://weelect.org/newsletter", urls)
        robots = client().get("/robots.txt").get_data(as_text=True)
        dis = [l.split(":", 1)[1].strip() for l in robots.splitlines() if l.startswith("Disallow:")]
        for loc in urls:   # nothing in the sitemap is disallowed by robots.txt
            path = loc[len("https://weelect.org"):]
            self.assertFalse(any(d and path.startswith(d) for d in dis), path)

    def test_lastmod_real_dates_not_static(self):
        urls = self.fetch()
        dates = [d for d in urls.values()]
        self.assertTrue(all(dates), [u for u, d in urls.items() if not d][:5])
        for d in dates:
            datetime.date.fromisoformat(d)
            self.assertLessEqual(d, datetime.date.today().isoformat())
        self.assertGreater(len(set(dates)), 2)   # per-URL dates, not one date for everything
        # A measure refreshed later than the rest (MA Question 3 finance, Nov 29) carries the later date.
        ma3 = urls["https://weelect.org/measures/massachusetts-question-3"]
        self.assertGreaterEqual(ma3, "2026-11-29")
        self.assertGreaterEqual(urls["https://weelect.org/measures"], ma3)

    def test_lastmod_uses_data_dates_without_git_file(self):
        with mock.patch.object(seo, "_LASTMOD", {}):
            urls = self.fetch()
        self.assertEqual(urls["https://weelect.org/votes"], app_mod.bs_mod.meta()["last_reviewed"])
        self.assertIsNone(urls["https://weelect.org/credits"])


class SearchConsole(unittest.TestCase):
    def test_code_parsing(self):
        g = seo.google_site_verification
        self.assertEqual(g(""), "")
        self.assertEqual(g("abcDEF123_-xyz789"), "abcDEF123_-xyz789")
        self.assertEqual(g('<meta name="google-site-verification" content="abcDEF123_-xyz789" />'), "abcDEF123_-xyz789")
        self.assertEqual(g('"><script>alert(1)</script>'), "")

    def test_meta_rendered_only_when_set(self):
        self.assertNotIn("google-site-verification", client().get("/").get_data(as_text=True))
        with mock.patch.object(app_mod, "GOOGLE_SITE_VERIFICATION", "abcDEF123_-xyz789"):
            html = client().get("/").get_data(as_text=True)
        self.assertIn('<meta name="google-site-verification" content="abcDEF123_-xyz789">', html)


class IndexNow(unittest.TestCase):
    def test_key_file(self):
        key = app_mod.INDEXNOW_KEY
        self.assertRegex(key, r"^[A-Za-z0-9\-]{8,128}$")
        r = client().get(f"/{key}.txt")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "text/plain")
        self.assertEqual(r.get_data(as_text=True), key)
        self.assertEqual(client().get("/notthekey123.txt").status_code, 404)

    def test_env_override_and_validation(self):
        self.assertEqual(seo.indexnow_key("abcd-1234-efgh"), "abcd-1234-efgh")
        self.assertEqual(seo.indexnow_key("bad key!"), seo.DEFAULT_INDEXNOW_KEY)
        self.assertEqual(seo.indexnow_key(""), seo.DEFAULT_INDEXNOW_KEY)

    def test_ping_script_refuses_other_hosts(self):
        import importlib.util, os
        spec = importlib.util.spec_from_file_location("ping", os.path.join(seo.ROOT, "scripts", "indexnow_ping.py"))
        ping = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ping)
        with mock.patch.object(ping, "fetch") as f, self.assertRaises(SystemExit):
            ping.main(["https://weelect-preview.onrender.com/measures"])
        f.assert_not_called()   # nothing fetched, nothing sent
        # Key file not live yet (e.g. before deploy): refuse, and never call the IndexNow endpoint.
        with mock.patch.object(ping, "fetch", side_effect=OSError("404")) as f, self.assertRaises(SystemExit):
            ping.main(["/measures"])
        self.assertTrue(all(ping.ENDPOINT not in str(c) for c in f.call_args_list))


class UnicameralOfficeTitles(unittest.TestCase):
    def test_nebraska_and_dc_titles(self):
        ne = [p for p in app_mod.STATE_BY_ID.values() if p["state"] == "NE" and p["roles"][0]["type"] == "legislature"]
        dc = [p for p in app_mod.STATE_BY_ID.values() if p["state"] == "DC" and p["roles"][0]["type"] == "legislature"]
        self.assertTrue(ne and dc)
        for p in ne:
            self.assertEqual(app_mod.state_summary(p, p["roles"][0])["office"], "State Senator")
        for p in dc:
            self.assertEqual(app_mod.state_summary(p, p["roles"][0])["office"], "Councilmember")
        for p in app_mod.STATE_BY_ID.values():
            self.assertNotEqual(app_mod.state_summary(p, p["roles"][0])["office"], "legislature")

    def test_profile_pages_show_titles(self):
        for state, title in (("NE", "State Senator"), ("DC", "Councilmember")):
            p = next(p for p in app_mod.STATE_BY_ID.values() if p["state"] == state and p["roles"][0]["type"] == "legislature")
            html = client().get(SP(p["id"])).get_data(as_text=True)
            self.assertIn(f"<p>{title} &middot;", html)
            self.assertNotIn("<p>legislature &middot;", html)
            self.assertEqual(jsonld(html)[0]["jobTitle"], title)


class JsonLd(unittest.TestCase):
    def check_common(self, obj):
        self.assertEqual(obj["@context"], "https://schema.org")
        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    self.assertNotIn(v, (None, "", [], {}), k)
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(obj)

    def test_home_organization_website(self):
        blocks = jsonld(client().get("/").get_data(as_text=True))
        self.assertEqual(len(blocks), 1)
        types = [g["@type"] for g in blocks[0]["@graph"]]
        self.assertEqual(types, ["Organization", "WebSite"])
        self.check_common(blocks[0])
        self.assertEqual(jsonld(client().get("/credits").get_data(as_text=True)), [])

    def test_federal_person(self):
        bio = "C000127"   # Maria Cantwell
        leg = app_mod.FED_BY_ID[bio]
        blocks = jsonld(client().get(FP(bio)).get_data(as_text=True))
        self.assertEqual(len(blocks), 1)
        p = blocks[0]
        self.check_common(p)
        self.assertEqual(p["@type"], "Person")
        self.assertEqual(p["name"], leg["name"]["official_full"])
        self.assertEqual(p["jobTitle"], "U.S. Senator")
        self.assertEqual(p["url"], f"https://weelect.org{FP(bio)}")
        self.assertEqual(p["memberOf"]["@type"], "GovernmentOrganization")
        self.assertEqual(p["memberOf"]["name"], "United States Senate")
        self.assertIn(leg["terms"][-1]["url"], p["sameAs"])
        self.assertTrue(all(u.startswith("https://") for u in p["sameAs"]))

    def test_every_federal_person_valid(self):
        for bio, leg in app_mod.FED_BY_ID.items():
            p = seo.fed_person_jsonld("https://weelect.org", leg, app_mod.fed_summary(leg), app_mod.SOCIAL.get(bio, {}))
            json.loads(seo.jsonld_script(p))
            self.check_common(p)
            self.assertIn(p["memberOf"]["name"], ("United States Senate", "United States House of Representatives"))

    def test_every_state_person_valid(self):
        for pid, person in app_mod.STATE_BY_ID.items():
            p = seo.state_person_jsonld("https://weelect.org", person, app_mod.state_summary(person, person["roles"][0]))
            self.check_common(p)
            self.assertEqual(p["name"], person["name"])
            if person["roles"][0]["type"] in ("upper", "lower", "legislature"):
                self.assertEqual(p["memberOf"]["name"], seo.LEGISLATURES[person["state"]])
            else:
                self.assertNotIn("memberOf", p)
            self.assertNotEqual(p.get("jobTitle"), "legislature")
            for u in p.get("sameAs", []):
                self.assertTrue(u.startswith("https://"))

    def test_state_person_page(self):
        pid = next(pid for pid, p in app_mod.STATE_BY_ID.items() if p["state"] == "WA" and p["roles"][0]["type"] == "upper")
        blocks = jsonld(client().get(SP(pid)).get_data(as_text=True))
        self.assertEqual(blocks[0]["memberOf"]["name"], "Washington State Legislature")
        self.assertEqual(blocks[0]["jobTitle"], "State Senator")

    def test_measure_faq_from_visible_data(self):
        it = ms_mod.get("washington-initiative-645")
        html = client().get("/measures/washington-initiative-645").get_data(as_text=True)
        blocks = jsonld(html)
        self.assertEqual(len(blocks), 1)
        faq = blocks[0]
        self.check_common(faq)
        self.assertEqual(faq["@type"], "FAQPage")
        answers = [q["acceptedAnswer"]["text"] for q in faq["mainEntity"]]
        self.assertIn(it["yes"], answers)
        self.assertIn(it["no"], answers)
        from markupsafe import escape
        for a in answers:   # every answer is text the page already shows
            self.assertIn(str(escape(a)), html)

    def test_every_measure_faq_valid(self):
        for it in ms_mod.items():
            faq = seo.measure_faq_jsonld("https://weelect.org", it)
            self.assertIsNotNone(faq, it["id"])
            json.loads(seo.jsonld_script(faq))
            self.check_common(faq)

    def test_script_escaping(self):
        s = seo.jsonld_script({"name": "</script><b>&"})
        self.assertNotIn("</script>", s)
        self.assertEqual(json.loads(s)["name"], "</script><b>&")


if __name__ == "__main__":
    unittest.main()
