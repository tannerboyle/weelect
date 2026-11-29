"""Trivium P3: analytics disclosure on /credits, softer home-page heading, no outdated Ko-fi line.
Run: python -m unittest discover -s tests"""
import re, unittest

import app as app_mod


class CreditsHome(unittest.TestCase):
    def setUp(self):
        self.c = app_mod.app.test_client()

    def test_credits_discloses_goatcounter(self):
        h = self.c.get("/credits").get_data(as_text=True)
        self.assertIn('id="analytics"', h)
        self.assertIn("https://www.goatcounter.com/help/privacy", h)
        self.assertIn("sets no cookies", h)
        # the script the disclosure describes is really on every page
        self.assertIn("weelect.goatcounter.com/count", h)

    def test_credits_drops_kofi_until_paypal_line(self):
        h = self.c.get("/credits").get_data(as_text=True)
        self.assertNotIn("ko-fi.com", h.lower())
        self.assertNotIn("until those are switched on", h)

    def test_home_voice_heading(self):
        h = self.c.get("/").get_data(as_text=True)
        self.assertIn('<h2 id="voice-h">Want a say in local decisions?</h2>', h)
        self.assertNotIn("Is your voice not being heard?", h)


if __name__ == "__main__":
    unittest.main()
