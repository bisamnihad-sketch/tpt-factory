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


if __name__ == "__main__":
    unittest.main()
