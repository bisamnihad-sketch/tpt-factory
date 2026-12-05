"""Competitor scan: parse TpT's search page, read skills/formats, find crowded skills and gaps."""
import json, os, tempfile, unittest

import _support  # noqa: F401

from oakwonder import competitors as CP


def _page(items):
    o = {"ROOT_QUERY": {'searchResources({"q":"x"})': {"totalCount": 999, "resources": []}}}
    for i, (title, snip, price, rev) in enumerate(items):
        ref = f"Resource:{i}"
        o["ROOT_QUERY"]['searchResources({"q":"x"})']["resources"].append({"__ref": ref})
        o[ref] = {"title": title, "descriptionSnippet": snip, "totalEvaluations": rev,
                  "canonicalSlug": f"P-{i}", "taxonomyTags": [{"__ref": "ResourceTaxonomyTag:kindergarten"}],
                  "pricing": {"nonTransferableLicenses": {"price": price}}}
    return "<script>window.__APOLLO_STATE__ = " + json.dumps(o) + ";</script>"


ITEMS = [("Turkey Craft for Kindergarten", "Trace the numbers to 10, color, cut and glue the turkey.", 2.0, 70),
         ("Thanksgiving Writing Prompts", "No prep writing prompts and sentence starters. 20 pages.", 4.5, 700),
         ("Thanksgiving Math Centers", "Ten frames, counting and addition task cards for centers.", 6.0, 300),
         ("Thanksgiving Bingo", "Bingo game with Google Slides.", 3.0, 290)]


class Scan(unittest.TestCase):
    def test_parse_reads_title_price_reviews_and_skills(self):
        total, ps = CP.parse_search(_page(ITEMS))
        self.assertEqual(total, 999); self.assertEqual(len(ps), 4)
        self.assertIn("number tracing", ps[0]["skills"]); self.assertIn("cut and paste", ps[0]["formats"])
        self.assertEqual(ps[1]["pages"], 20); self.assertIn("no prep", ps[1]["formats"])
        self.assertIn("ten frames", ps[2]["skills"]); self.assertIn("digital", ps[3]["formats"])

    def test_summary_finds_crowded_skills_and_gaps(self):
        _, ps = CP.parse_search(_page(ITEMS))
        s = CP.summarise(ps, "K")
        self.assertIn("writing", s["crowded"])
        self.assertIn("shapes", s["gaps"]); self.assertNotIn("ten frames", s["gaps"])
        self.assertNotIn("money", s["gaps"])                  # not a K skill
        self.assertEqual(s["not_no_prep"], 3)

    def test_scan_caches_and_brief_reads_well(self):
        calls = []
        def fetch(url):
            calls.append(url); return _page(ITEMS)
        d = CP.scan("thanksgiving activities", "K", fetch=fetch)
        self.assertIn("thanksgiving%20activities%20K", calls[0])
        self.assertFalse(d["cached"])
        self.assertTrue(CP.scan("thanksgiving activities", "K", fetch=fetch)["cached"])
        self.assertEqual(len(calls), 1)
        self.assertIn("Crowded", CP.brief(d))

    def test_blocked_page_raises(self):
        with self.assertRaises(ValueError):
            CP.parse_search("<html>Just a moment...</html>")


if __name__ == "__main__":
    unittest.main()
