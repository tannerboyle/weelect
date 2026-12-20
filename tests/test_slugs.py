"""Readable official URLs: /official/<state>/<slug> registry, collisions, 301 redirects from legacy ID URLs,
canonical/JSON-LD/sitemap/internal links.
Run: python -m pytest -q"""
import os, re, unittest
from unittest import mock

import app as app_mod
import slugs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG = '<script defer src="https://umami.brunnercreative.synology.me/script.js" data-website-id="b326d015-3a40-42ca-b2db-eb3c5cff691b">' + '</' + 'script>'


def client():
    app_mod.app.config["TESTING"] = True
    return app_mod.app.test_client()


class Registry(unittest.TestCase):
    def test_covers_all_and_no_collisions(self):
        n_fed, n_st = len(app_mod.FED_BY_ID), len(app_mod.STATE_BY_ID)
        self.assertEqual((n_fed, n_st), (539, 7732))
        self.assertEqual(slugs.STATS["people"], n_fed + n_st)
        self.assertEqual(len(slugs.BY_KEY), n_fed + n_st)
        self.assertEqual(len(slugs.BY_PATH), n_fed + n_st)
        self.assertEqual(slugs.STATS["unique_paths"], n_fed + n_st)
        paths = [slugs.path_for(k, i) for (k, i) in slugs.BY_KEY]
        self.assertEqual(len(set(paths)), len(paths))
        for p in paths:
            self.assertRegex(p, r"^/official/[a-z]{2}/[a-z0-9]+(-[a-z0-9]+)*$")
            self.assertNotIn(p.split("/")[2], ("fed", "st"))

    def test_slugify(self):
        self.assertEqual(slugs.slugify("Ben Ray Luj\u00e1n"), "ben-ray-lujan")
        self.assertEqual(slugs.slugify('Jes\u00fas G. "Chuy" Garc\u00eda'), "jesus-g-chuy-garcia")
        self.assertEqual(slugs.slugify("Emily Randall"), "emily-randall")

    def test_disambiguation_is_deterministic(self):
        import json
        fed = json.load(open(os.path.join(ROOT, "data", "legislators-current.json")))
        st = json.load(open(os.path.join(ROOT, "data", "state_people.json")))
        a, _, sa = slugs.build(fed, st)
        b, _, sb = slugs.build(list(reversed(fed)), list(reversed(st)))
        self.assertEqual(a, b)
        self.assertEqual(sa, sb)
        self.assertGreaterEqual(sa["colliding_groups"], 1)
        # synthetic: same name, same office -> ID suffix
        f = [{"id": {"bioguide": "X000001"}, "name": {"official_full": "Sam Same"}, "terms": [{"type": "rep", "state": "WA"}]},
             {"id": {"bioguide": "X000002"}, "name": {"official_full": "Sam Same"}, "terms": [{"type": "rep", "state": "WA"}]}]
        m, paths, st2 = slugs.build(f, [])
        self.assertEqual(sorted(v[1] for v in m.values()), ["sam-same-us-house-x000001", "sam-same-us-house-x000002"])
        self.assertEqual(st2["disambiguated_by_id"], 2)


class Pages(unittest.TestCase):
    def setUp(self):
        self.c = client()

    def test_randall_slug_page(self):
        r = self.c.get("/official/wa/emily-randall")
        self.assertEqual(r.status_code, 200)
        h = r.get_data(as_text=True)
        self.assertIn('<link rel="canonical" href="https://weelect.org/official/wa/emily-randall">', h)
        self.assertIn('<meta property="og:url" content="https://weelect.org/official/wa/emily-randall">', h)
        self.assertIn('id="consistency-record"', h)
        self.assertIn(TAG, h[:h.index("</head>")])
        self.assertIn('"url": "https://weelect.org/official/wa/emily-randall"', h.replace('"url":"', '"url": "'))

    def test_legacy_fed_redirect(self):
        r = self.c.get("/official/fed/R000621")
        self.assertEqual(r.status_code, 301)
        self.assertTrue(r.headers["Location"].endswith("/official/wa/emily-randall"), r.headers["Location"])
        r = self.c.get("/official/fed/R000621?utm_source=x&a=1")
        self.assertEqual(r.status_code, 301)
        self.assertTrue(r.headers["Location"].endswith("/official/wa/emily-randall?utm_source=x&a=1"), r.headers["Location"])
        self.assertEqual(self.c.get("/official/fed/Z999999").status_code, 404)

    def test_legacy_state_redirect(self):
        pid = sorted(app_mod.STATE_BY_ID)[0]
        r = self.c.get("/official/st/" + pid)
        self.assertEqual(r.status_code, 301)
        self.assertTrue(r.headers["Location"].endswith(slugs.path_for("st", pid)), r.headers["Location"])
        r = self.c.get("/official/st/" + pid + "?x=2")
        self.assertTrue(r.headers["Location"].endswith(slugs.path_for("st", pid) + "?x=2"))
        page = self.c.get(slugs.path_for("st", pid))
        self.assertEqual(page.status_code, 200)
        self.assertIn('href="https://weelect.org%s"' % slugs.path_for("st", pid), page.get_data(as_text=True))
        self.assertEqual(self.c.get("/official/st/not-a-real-id").status_code, 404)

    def test_uppercase_redirect_and_unknown_404(self):
        r = self.c.get("/official/WA/emily-randall")
        self.assertEqual(r.status_code, 301)
        self.assertTrue(r.headers["Location"].endswith("/official/wa/emily-randall"))
        r = self.c.get("/official/WA/Emily-Randall?y=1")
        self.assertTrue(r.headers["Location"].endswith("/official/wa/emily-randall?y=1"))
        for u in ("/official/wa/nobody-here", "/official/zz/emily-randall", "/official/wa/", "/official/fed", "/official/st"):
            self.assertEqual(self.c.get(u).status_code, 404, u)

    def test_every_legacy_url_redirects_to_a_working_page(self):
        # sample across the registry: every 50th entry resolves and renders
        keys = sorted(slugs.BY_KEY)
        for kind, pid in keys[::50]:
            legacy = f"/official/{kind}/{pid}"
            r = self.c.get(legacy)
            self.assertEqual(r.status_code, 301, legacy)
            self.assertTrue(r.headers["Location"].endswith(slugs.path_for(kind, pid)))
        for kind, pid in keys[::250]:
            self.assertEqual(self.c.get(slugs.path_for(kind, pid)).status_code, 200)


class SeoSurfaces(unittest.TestCase):
    def setUp(self):
        self.c = client()

    def test_sitemap(self):
        xml = self.c.get("/sitemap.xml").get_data(as_text=True)
        self.assertIn("<loc>https://weelect.org/official/wa/emily-randall</loc>", xml)
        self.assertNotIn("/official/fed/", xml)
        self.assertNotIn("/official/st/", xml)
        locs = re.findall(r"<loc>https://weelect.org(/official/[^<]+)</loc>", xml)
        self.assertEqual(len(locs), 539)
        self.assertEqual(len(set(locs)), 539)

    def test_sitemap_state_when_enabled(self):
        with mock.patch.object(app_mod, "SITEMAP_INCLUDE_STATE", True):
            xml = self.c.get("/sitemap.xml").get_data(as_text=True)
        locs = re.findall(r"<loc>https://weelect.org(/official/[^<]+)</loc>", xml)
        self.assertEqual(len(locs), 539 + 7732)
        self.assertNotIn("/official/st/", xml)

    def test_internal_links(self):
        import integrity as cr
        self.assertEqual(cr.profile_url({"id": "R000621", "id_type": "bioguide"}), "/official/wa/emily-randall")
        h = self.c.get("/candidate/emily-randall-wa06").get_data(as_text=True)
        self.assertIn('href="/official/wa/emily-randall"', h)
        src = open(os.path.join(ROOT, "templates", "results.html")).read()
        self.assertIn('href="{{ official_path(o.kind, o.id) }}"', src)
        self.assertNotIn('href="/official/{{ o.kind }}/{{ o.id }}"', src)
