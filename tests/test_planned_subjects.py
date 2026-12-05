"""Subject areas come from the blueprint planning's top competitors, never from our own activities."""
import json
import tempfile
import unittest
from pathlib import Path

from tools.oakwonder import competitors as CP


class PlannedSubjectsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "control-center/data/blueprints").mkdir(parents=True)
        (self.tmp / "cache").mkdir()
        self._root, self._cache = CP.ROOT, CP.CACHE
        CP.ROOT, CP.CACHE = self.tmp, self.tmp / "cache"

    def tearDown(self):
        CP.ROOT, CP.CACHE = self._root, self._cache

    def bp(self, oid, **kw):
        (self.tmp / f"control-center/data/blueprints/{oid}.json").write_text(json.dumps(kw))

    def test_blueprint_subject_areas_win_and_keep_off_domain_leaf(self):
        self.bp("o1", term="december math", grade="PreK",
                market={"summary": {"subject_areas": ["Numbers", "Alphabet", "Geometry"]}})
        r = CP.planned_subjects("o1", valid={"Numbers", "Alphabet", "Geometry"})
        self.assertEqual(r["subjects"], ["Numbers", "Alphabet", "Geometry"])
        self.assertEqual(r["source"], "blueprint:o1")

    def test_old_blueprint_falls_back_to_cache_for_same_term(self):
        self.bp("o2", term="winter fun", grade="K", market={"summary": {}})
        (self.tmp / "cache" / (CP._key("winter fun", "K") + ".json")).write_text(
            json.dumps({"summary": {"subject_areas": ["Writing", "Reading", "Creative Writing"]}}))
        r = CP.planned_subjects("o2")
        self.assertEqual(r["subjects"], ["Writing", "Reading", "Creative Writing"])
        self.assertTrue(r["source"].startswith("competitor-cache:"))

    def test_no_data_is_empty_not_invented(self):
        self.bp("o3", term="x", grade="K", market={"summary": {}})
        self.assertEqual(CP.planned_subjects("o3")["subjects"], [])

    def test_invalid_leaf_is_topped_up_from_next_competitor_subject(self):
        self.bp("o4", market={"summary": {"subject_areas": ["Math", "Numbers", "Geometry"],
                                          "subjects": {"Math": 9, "Numbers": 5, "Geometry": 4, "Graphing": 2}}})
        r = CP.planned_subjects("o4", valid={"Numbers", "Geometry", "Graphing"})
        self.assertEqual(r["subjects"], ["Numbers", "Geometry", "Graphing"])

    def test_old_cache_without_subject_areas_is_recomputed_from_rival_tags(self):
        self.bp("o5", term="december math", grade="1st", market={"summary": {}, "top": [{"title": "x"}]})
        prods = [{"tags": ["basic-operations", "numbers"]}, {"tags": ["basic-operations", "writing"]},
                 {"tags": ["basic-operations", "place-value", "numbers"]}]
        (self.tmp / "cache" / (CP._key("december math", "1st") + ".json")).write_text(
            json.dumps({"term": "december math", "grade": "1st", "summary": {"skills": {}}, "products": prods}))
        r = CP.planned_subjects("o5")
        self.assertEqual(r["subjects"], ["Basic Operations", "Numbers", "Place Value"])
        self.assertTrue(r["source"].startswith("competitor-cache:"))

    def test_same_search_with_grade_spelled_differently_matches_but_other_grade_does_not(self):
        prods = [{"tags": ["reading", "writing", "vocabulary"]}]
        (self.tmp / "cache" / "thanksgiving-activities-kindergarten.json").write_text(json.dumps(
            {"term": "thanksgiving activities", "grade": "kindergarten",
             "query": "thanksgiving activities kindergarten", "summary": {}, "products": prods}))
        (self.tmp / "cache" / "thanksgiving-math-games-1st.json").write_text(json.dumps(
            {"term": "thanksgiving math games", "grade": "1st", "summary": {"subject_areas": ["Numbers"]}}))
        self.assertEqual(CP.planned_subjects(None, "thanksgiving activities kindergarten", "K")["subjects"],
                         ["Reading", "Writing", "Vocabulary"])
        self.assertEqual(CP.planned_subjects(None, "thanksgiving math games kindergarten", "K")["subjects"], [])

    def test_order_file_gives_term_when_there_is_no_blueprint(self):
        (self.tmp / "orders").mkdir()
        (self.tmp / "orders" / "o6.json").write_text(json.dumps({"term": "veterans day", "grades": ["K"]}))
        (self.tmp / "cache" / (CP._key("veterans day", "K") + ".json")).write_text(
            json.dumps({"summary": {"subject_areas": ["Reading", "Vocabulary", "Informational Text"]}}))
        self.assertEqual(CP.planned_subjects("o6", "something else", "PreK")["subjects"],
                         ["Reading", "Vocabulary", "Informational Text"])

    def test_world_language_rival_is_skipped_and_ties_prefer_leading_group(self):
        prods = ([{"tags": ["writing"]}] * 3 + [{"tags": ["writing", "creative-writing"]}] * 2
                 + [{"tags": ["french", "calculus"]}, {"tags": ["reading"]}])
        (self.tmp / "cache" / (CP._key("gingerbread house writing", "K") + ".json")).write_text(
            json.dumps({"summary": {}, "products": prods}))
        r = CP.planned_subjects(None, "gingerbread house writing", "K")
        self.assertEqual(r["subjects"], ["Writing", "Creative Writing", "Reading"])


if __name__ == "__main__":
    unittest.main()
