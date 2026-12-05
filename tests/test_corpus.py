"""The catalogue spans every account: same-term warnings and page repeats across workspaces."""
import json, os, tempfile, unittest
from pathlib import Path

import _support  # noqa: F401

from oakwonder import corpus as CO


def _packet(root: Path, where: str, slug: str, grade: str, term: str, pages):
    d = root / where / slug
    d.mkdir(parents=True, exist_ok=True)
    (d / "content.json").write_text(json.dumps({
        "slug": slug, "grade": grade, "grades": [grade], "term": term,
        "activities": [{"type": t, "title": ti, "params": {"items": [{"art": art, "count": 3}]}}
                       for t, ti, art in pages]}))
    return d


class Catalogue(unittest.TestCase):
    def setUp(self):
        self.a = Path(tempfile.mkdtemp(prefix="corpA-")); self.b = Path(tempfile.mkdtemp(prefix="corpB-"))
        self._env = os.environ.get("TPT_CORPUS_ROOTS")
        os.environ["TPT_CORPUS_ROOTS"] = os.pathsep.join([str(self.a), str(self.b)])
        _packet(self.a, "products", "thanksgiving-prek", "PreK", "thanksgiving activities preschool",
                [("count_and_circle", "Count the Pies", "pie"), ("pattern_ab", "Turkey Patterns", "turkey"),
                 ("match_same", "Find the Match", "leaf")])
        # another account, built from the same term
        _packet(self.b, "project/build", "thanksgiving-activities-prek", "PreK", "Thanksgiving Activities PreK",
                [("color_by_code", "Color the Turkey", "turkey")])

    def tearDown(self):
        os.environ["TPT_CORPUS_ROOTS"] = self._env or ""

    def test_same_term_is_found_in_every_account(self):
        hits = CO.for_term("thanksgiving activities preschool", ["PreK"])
        self.assertEqual(sorted(h["slug"] for h in hits), ["thanksgiving-activities-prek", "thanksgiving-prek"])

    def test_other_grade_and_other_term_do_not_match(self):
        self.assertEqual(CO.for_term("thanksgiving activities", ["2nd"]), [])
        self.assertEqual(CO.for_term("winter activities preschool", ["PreK"]), [])

    def test_a_build_and_its_shipped_copy_count_once(self):
        _packet(self.a, "build", "thanksgiving-prek", "PreK", "thanksgiving activities preschool", [])
        self.assertEqual(len(CO.for_term("thanksgiving preschool", ["PreK"])), 2)

    def test_repeated_title_is_an_error_even_reworded(self):
        new = {"slug": "new", "grade": "PreK", "activities": [
            {"type": "count_and_circle", "title": "Count Pie", "params": {"items": [{"art": "apple"}]}}]}
        res = CO.check(new)
        self.assertEqual(len(res["errors"]), 1); self.assertIn("thanksgiving-prek", res["errors"][0])

    def test_another_stores_product_is_not_named(self):
        new = {"slug": "new", "grade": "PreK", "activities": [
            {"type": "match_same", "title": "Color the Turkey", "params": {}}]}
        self.assertIn("(another store)", CO.check(new)["errors"][0])

    def test_type_and_picture_repeats_fail_only_past_the_cap(self):
        acts = [{"type": "count_and_circle", "title": f"Page {i}", "params": {"items": [{"art": "pie"}]}}
                for i in range(CO.MAX_TYPE_ART_REPEATS)]
        self.assertEqual(CO.check({"slug": "n", "grade": "PreK", "activities": acts})["errors"], [])
        acts.append({"type": "pattern_ab", "title": "Odd One", "params": {"items": [{"art": "turkey"}]}})
        self.assertEqual(len(CO.check({"slug": "n", "grade": "PreK", "activities": acts})["errors"]),
                         CO.MAX_TYPE_ART_REPEATS + 1)

    def test_a_rebuild_only_warns_and_never_matches_itself(self):
        new = {"slug": "thanksgiving-prek-v2", "rebuild_of": "thanksgiving-prek", "grade": "PreK", "activities": [
            {"type": "count_and_circle", "title": "Count the Pies", "params": {"items": [{"art": "pie"}]}}]}
        res = CO.check(new)
        self.assertEqual(res["errors"], []); self.assertEqual(res["repeats"], [])

    def test_term_normalisation(self):
        self.assertEqual(CO.norm_term("Thanksgiving Activities Preschool No Prep"), "thanksgiving")
        self.assertEqual(CO.norm_title("Count the Pies!"), CO.norm_title("count pie"))


if __name__ == "__main__":
    unittest.main()
