"""Self-hosted Umami analytics tag on every page, and CSP headers that allow it.
Run: python -m pytest -q"""
import os, unittest

import slugs as _slugs


def FP(b):
    return _slugs.path_for("fed", b)


def SP(i):
    return _slugs.path_for("st", i)

from unittest import mock

import app as app_mod

TAG = '<script defer src="https://umami.brunnercreative.synology.me/script.js" data-website-id="b326d015-3a40-42ca-b2db-eb3c5cff691b"></script>'
HOST = "https://umami.brunnercreative.synology.me"


def directives(csp):
    out = {}
    for part in csp.split(";"):
        bits = part.split()
        if bits:
            out[bits[0]] = bits[1:]
    return out


def allows(csp, directive):
    d = directives(csp)
    if directive not in d and "default-src" not in d:
        return True   # directive not restricted
    src = d.get(directive, d.get("default-src", []))
    return HOST in src or "https:" in src or "*" in src


class Umami(unittest.TestCase):
    def setUp(self):
        app_mod.app.config["TESTING"] = True
        self.c = app_mod.app.test_client()

    def test_tag_in_head_on_all_pages(self):
        for path in ("/", "/credits", "/votes", "/measures", "/support", "/consistency-guide",
                     FP("R000621"), "/candidate/teresa-fox-wa06"):
            h = self.c.get(path).get_data(as_text=True)
            self.assertIn(TAG, h, path)
            self.assertLess(h.index(TAG), h.index("</head>"), path)
            self.assertEqual(h.count("umami.brunnercreative.synology.me"), 1, path)

    def test_default_csp_does_not_restrict_scripts(self):
        for path in ("/", "/credits", FP("R000621"), "/consistency-guide"):
            csp = self.c.get(path).headers.get("Content-Security-Policy", "")
            self.assertTrue(allows(csp, "script-src"), (path, csp))
            self.assertTrue(allows(csp, "connect-src"), (path, csp))

    def test_shop_csp_allows_umami(self):
        for path in ("/support", "/shop", "/shop/checkout", "/shop/success"):
            r = self.c.get(path)
            csp = r.headers.get("Content-Security-Policy") or r.headers.get("Content-Security-Policy-Report-Only", "")
            if not csp:
                continue
            self.assertTrue(allows(csp, "script-src"), (path, r.status_code, csp))
            self.assertTrue(allows(csp, "connect-src"), (path, r.status_code, csp))
        r = self.c.get("/support")
        csp = r.headers.get("Content-Security-Policy", "")
        self.assertIn(HOST, csp)

    def test_goatcounter_removed_everywhere(self):
        for path in ("/", "/credits", "/votes", "/measures", "/support", "/consistency-guide",
                     FP("R000621"), "/candidate/teresa-fox-wa06", "/shop/success"):
            r = self.c.get(path)
            h = r.get_data(as_text=True).lower()
            hdrs = " ".join(v for _, v in r.headers).lower()
            for bad in ("goatcounter", "zgo.at"):
                self.assertNotIn(bad, h, (path, bad))
                self.assertNotIn(bad, hdrs, (path, bad))

    def test_goatcounter_removed_from_source(self):
        import subprocess
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        hits = []
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if d not in (".git", "cache", "__pycache__", ".venv", "venv")]
            for fn in fns:
                fp = os.path.join(dp, fn)
                try:
                    txt = open(fp, encoding="utf-8").read().lower()
                except (UnicodeDecodeError, OSError):
                    continue
                if fp.endswith(os.path.join("tests", "test_umami.py")) or fp.endswith(os.path.join("tests", "test_shop.py")):
                    continue   # these tests name GoatCounter only to assert it is gone
                if "goatcounter" in txt or "zgo.at" in txt:
                    hits.append(os.path.relpath(fp, root))
        self.assertEqual(hits, [])
