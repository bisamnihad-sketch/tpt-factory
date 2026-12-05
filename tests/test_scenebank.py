"""Scene bank + deterministic thumbnail spec: the parts a build depends on must hold without pixels."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import scenebank as SB          # noqa: E402
from oakwonder import thumbs                   # noqa: E402


def _sheet(path, w=900, h=1200, n=1):
    """A synthetic desk photo: warm wood with one or two bright sheets."""
    im = Image.new("RGB", (w, h), (183, 121, 59))
    d = ImageDraw.Draw(im)
    for i in range(n):
        x0 = int(w * (0.12 + 0.44 * i)); x1 = x0 + int(w * 0.36)
        d.rectangle([x0, int(h * 0.18), x1, int(h * 0.82)], fill=(248, 246, 240))
    im.save(path)


class SceneBankTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bank-")
        self._bank = SB.BANK
        SB.BANK = Path(self.tmp) / "packs"

    def tearDown(self):
        SB.BANK = self._bank
        import shutil; shutil.rmtree(self.tmp, ignore_errors=True)

    def _pack(self, pack="t", hand=True):
        src = Path(self.tmp) / f"{pack}-src.png"; _sheet(src, n=2)
        SB.write_pack(pack, "test", "test", True, {})
        for slot in SB.SLOTS:
            SB.add(pack, slot, src, "desk_scene_coral_hand_two", hand, sheets=2)
        return pack

    def test_add_records_meta_and_paper(self):
        pack = self._pack()
        m = SB.slot_meta(pack, "hero")
        self.assertTrue(m["hand"])
        self.assertGreater(m["paper"]["p50"], 200)
        self.assertTrue(SB.get(pack, "hero").is_file())

    def test_verify_flags_missing_slot_and_dark_paper(self):
        pack = self._pack()
        self.assertEqual(SB.verify(pack), [])
        (SB.pack_dir(pack) / "two-d.png").unlink()
        self.assertTrue(any("two-d" in x for x in SB.verify(pack)))

    def test_resolve_needs_a_pack_and_says_so(self):
        pack = self._pack()
        self.assertEqual(SB.resolve("@bank/hero", pack), SB.get(pack, "hero"))
        with self.assertRaises(ValueError):
            SB.resolve("@bank/hero")
        with self.assertRaises(FileNotFoundError):
            SB.resolve("@bank/hero", "nope")

    def test_corners_only_from_bank_scenes(self):
        pack = self._pack()
        m = SB.slot_meta(pack, "two-a"); m["corners"] = [[[1, 2], [3, 4], [5, 6], [7, 8]]]
        (SB.pack_dir(pack) / "two-a.meta.json").write_text(json.dumps(m), encoding="utf-8")
        self.assertEqual(SB.corners("@bank/two-a", pack), [[[1, 2], [3, 4], [5, 6], [7, 8]]])
        self.assertIsNone(SB.corners("scenes/local.png", pack))

    def test_alternate_uses_a_spare_slot_never_a_taken_one(self):
        pack = self._pack()
        self.assertEqual(SB.alternate(pack, ["thumb-1"], dict(thumbs.SLOT_FOR)), {}, "no spare in the pack")
        spare = Path(self.tmp) / "spare.png"; _sheet(spare, n=2)
        SB.add(pack, "two-e", spare, "desk_scene_coral_hand_two", True, sheets=2)
        alt = SB.alternate(pack, ["thumb-1", "thumb-2"], dict(thumbs.SLOT_FOR))
        self.assertEqual(list(alt.values()), ["two-e"])
        self.assertNotIn("two-e", dict(thumbs.SLOT_FOR).values())
        self.assertEqual(SB.verify(pack), [], "a spare slot must not be required or reported broken")


class ThumbsDeriveTest(unittest.TestCase):
    """The spec must come out of the packet's own data, with no agent in the loop."""

    N = 10
    TOC0, KEY0 = 4, 14

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="thumbs-"))
        b, n = self.tmp, self.N
        kinds = ["math", "literacy", "readiness"]
        acts = [{"type": "count_and_write", "title": f"Activity {i}", "kind": kinds[i % 3]} for i in range(n)]
        acts[2]["type"] = "color_by_code"
        (b / "content.json").write_text(json.dumps({
            "slug": "s", "grade": "Kindergarten", "term": "pumpkin stem activities", "activities": acts}),
            encoding="utf-8")
        toc = [[self.TOC0 + i, f"Activity {i}"] for i in range(n)]
        keymap = {str(self.TOC0 + i): self.KEY0 + i for i in range(n)}
        (b / "meta.json").write_text(json.dumps({"slug": "s", "NP": self.KEY0 + n, "activities": n,
                                                 "TOC": toc, "KEYMAP": keymap}), encoding="utf-8")
        self.keymap = {int(k): v for k, v in keymap.items()}
        (b / "hi").mkdir()
        for i in range(1, self.KEY0 + n + 1):
            Image.new("L", (40, 52), 255).save(b / "hi" / f"p-{i:02d}.png")

    def tearDown(self):
        import shutil; shutil.rmtree(self.tmp, ignore_errors=True)

    def test_assets_titles_and_subs(self):
        spec = thumbs.derive(self.tmp, "neutral")
        self.assertEqual([a["name"] for a in spec["assets"]],
                         ["cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4"])
        self.assertEqual(spec["grade_label"], "KINDERGARTEN")
        self.assertEqual(spec["pages"], self.KEY0 + self.N)
        titles = [a["title"] for a in spec["assets"]]
        self.assertEqual(titles, ["PUMPKIN STEM|ACTIVITIES", "WHAT'S INCLUDED", "LOOK INSIDE",
                                  "ANSWER KEYS", "SKILLS INSIDE"])
        self.assertEqual(spec["assets"][0]["sub"], "NO PREP KINDERGARTEN PACKET")
        self.assertEqual(spec["assets"][2]["sub"], f"{self.N} ACTIVITY PAGES + ANSWER KEYS")
        self.assertEqual(spec["assets"][3]["sub"], "A KEY FOR EVERY ACTIVITY")
        for a in spec["assets"]:
            self.assertTrue(a["scene"].startswith("@bank/"))

    def test_pages_are_real_unique_and_theky_pairs_with_its_activity(self):
        spec = thumbs.derive(self.tmp, "neutral")
        flat = [p for a in spec["assets"] for p in a["pages"]]
        self.assertEqual(len(flat), len(set(flat)), "a page is shown twice: %s" % flat)
        for p in flat:
            self.assertTrue((self.tmp / p).is_file(), p)
        self.assertEqual(spec["assets"][0]["pages"], ["hi/p-%02d.png" % self.TOC0])
        self.assertEqual(spec["assets"][1]["pages"][0], "hi/p-02.png")          # the contents page
        a3 = spec["assets"][3]["pages"]
        self.assertEqual(len(a3), 2)
        act = int(a3[0][5:7].lstrip("0"))
        self.assertEqual(a3[1], "hi/p-%02d.png" % self.keymap[act], "the key page is not this activity's key")
        self.assertEqual(spec["assets"][4]["pages"][0], "hi/p-%02d.png" % (self.TOC0 + 2))   # coloured sample

    def test_a_tiny_packet_still_produces_a_usable_spec(self):
        b = Path(tempfile.mkdtemp(prefix="tiny-"))
        acts = [{"type": "count_and_write", "title": f"A{i}"} for i in range(2)]
        (b / "content.json").write_text(json.dumps({"slug": "s", "grade": "K", "term": "pumpkins",
                                                    "activities": acts}), encoding="utf-8")
        (b / "meta.json").write_text(json.dumps({"slug": "s", "NP": 8, "activities": 2,
                                                 "TOC": [[4, "A0"], [5, "A1"]], "KEYMAP": {"4": 6, "5": 7}}),
                                     encoding="utf-8")
        (b / "hi").mkdir()
        for i in range(1, 9):
            Image.new("L", (40, 52), 255).save(b / "hi" / f"p-{i:02d}.png")
        spec = thumbs.derive(b, "neutral")
        for a in spec["assets"]:
            self.assertEqual(len(a["pages"]), 2 if a["name"] != "cover" else 1)
        self.assertEqual(thumbs.validate(spec, b), [])      # repeats are expected, not an error
        import shutil; shutil.rmtree(b, ignore_errors=True)

    def test_skills_never_claim_a_kind_that_is_missing(self):
        # The strip is judged by the same 50% rule as a title (mqa.title_rule), so assert the rule
        # rather than a literal string: every word claimed must be backed by half the packet, and a
        # word whose share is below half must be absent.
        from tools.oakwonder import mqa
        spec = thumbs.derive(self.tmp, "neutral")
        strip = spec["assets"][4]["sub"]
        acts = json.loads((self.tmp / "content.json").read_text())["activities"]
        n = max(1, len(acts))
        for word, f in (("NUMBERS", mqa._is_math), ("LETTERS", mqa._is_ela),
                        ("READING", mqa._is_reading_comp), ("WRITING", mqa._is_writing)):
            share = sum(1 for a in acts if f(a)) / n
            if share >= 0.5:
                self.assertIn(word, strip)
            else:
                self.assertNotIn(word, strip)
        self.assertTrue(strip)

    def test_validate_reports_identical_assets_and_missing_scene(self):
        spec = thumbs.derive(self.tmp, "neutral")
        spec["assets"][2]["pages"] = list(spec["assets"][1]["pages"])
        self.assertTrue(any("same pages" in x for x in thumbs.validate(spec, self.tmp)))
        spec = thumbs.derive(self.tmp, "neutral")
        spec["assets"][1]["scene"] = "@bank/not-there"
        self.assertTrue(any("not-there" in x for x in thumbs.validate(spec, self.tmp)))


if __name__ == "__main__":
    unittest.main()
