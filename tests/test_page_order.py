"""Trivium P2: 'What the bill did' before the roll calls, measure H1s lead with the official ballot title,
and a neutral 'Weigh it yourself' close on vote, measure and profile pages.
Run: python -m unittest discover -s tests"""
import html as htmlmod, re, unittest

import app as app_mod
import bothsides as bs_mod
import measures as ms_mod


class PageOrder(unittest.TestCase):
    def setUp(self):
        self.c = app_mod.app.test_client()

    def page(self, path):
        r = self.c.get(path)
        self.assertEqual(r.status_code, 200, path)
        return r.get_data(as_text=True)

    def weigh(self, h):
        i = h.index('class="weigh"')
        block = h[i:h.index("</section>", i)]
        self.assertIn("Weigh it yourself", block)
        self.assertIn("Read the official text:", block)
        self.assertIn("Contact", block)
        self.assertIn("We don&rsquo;t suggest a position.", block)
        for word in ("should vote", "vote yes", "vote no", "support", "oppose", "urge"):
            self.assertNotIn(word, block.lower())
        return block

    def test_vote_page_summary_before_roll_calls(self):
        for it in bs_mod.items():
            h = self.page(f"/votes/{it['id']}")
            self.assertLess(h.index("What the bill did."), h.index("How Congress voted"), it["id"])
            self.assertEqual(h.count("What the bill did."), 1, it["id"])
            self.assertIn(it["bill"]["url"], self.weigh(h))

    def test_measure_h1_leads_with_ballot_title(self):
        for it in ms_mod.items():
            h = self.page(f"/measures/{it['id']}")
            h1 = htmlmod.unescape(re.sub(r"<[^>]+>", "", re.search(r"<h1[^>]*>(.*?)</h1>", h, re.S).group(1))).strip()
            self.assertEqual(h1, it["ballot_title"].strip(), it["id"])
            self.assertNotIn("Official ballot question.", h)
            self.assertIn(it["official_url"].replace("&", "&amp;"), self.weigh(h))

    def test_profiles_close_with_weigh(self):
        self.weigh(self.page("/official/fed/S001183"))
        pid = sorted(app_mod.STATE_BY_ID)[0]
        self.weigh(self.page(f"/official/st/{pid}"))

    def test_loaded_titles_rewritten(self):
        titles = {i["id"]: i["title"] for i in ms_mod.items()}
        self.assertEqual(titles["arizona-proposition-318"], "Designate school sports teams and private spaces by sex recorded at birth")
        self.assertFalse([k for k, t in titles.items() if t.startswith(("Restrict girls", "Restore and expand", "Further ban"))])

    def test_ballot_titles_full_and_summaries_neutral(self):
        items = {i["id"]: i for i in ms_mod.items()}
        for k, it in items.items():
            self.assertNotIn("abridged", it["ballot_title"], k)   # H1s carry the full official title
        co = items["colorado-amendment-87"]["ballot_title"]
        self.assertTrue(co.startswith("Shall state taxes be increased $2.7 billion annually"))
        self.assertTrue(co.endswith("early child care and education programs?"))
        self.assertIn("all taxable net income to be taxed at one rate with no added tax on income", co)
        self.assertTrue(items["arizona-proposition-318"]["summary"].startswith("Proposition 318 would require"))
        self.assertNotIn("Protect Girls", items["arizona-proposition-318"]["summary"])


if __name__ == "__main__":
    unittest.main()
