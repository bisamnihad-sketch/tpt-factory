"""marketing_bold v3: season config, sticker, props, crayon colouring and determinism, without a real build."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import marketing_bold as MB      # noqa: E402
from oakwonder import cover_color as CC         # noqa: E402


def _page(path, key=False, fill=None, digit=False, size=(1275, 1651)):
    """Worksheet-like page: header text bar, one clipart-like ring (enclosed white region) and an answer box."""
    im = Image.new("RGB", size, "white"); d = ImageDraw.Draw(im)
    d.rectangle([60, 60, 600, 100], fill="black")
    d.ellipse([400, 600, 760, 960], outline="black", width=14)
    if fill: d.ellipse([416, 616, 744, 944], fill=fill)
    d.rounded_rectangle([200, 1200, 900, 1500], radius=30, outline="black", width=8)
    if digit: d.text((520, 1300), "7", fill=(214, 40, 40), font=None)
    if digit:
        d.rectangle([500, 1290, 560, 1370], fill=(214, 40, 40))
    im.save(path)


def _build(tmp, acts=None, np_=12, term="december morning work kindergarten", grade="K", theme="December Counting", keys=True):
    b = Path(tmp) / "slug"; (b / "hi").mkdir(parents=True)
    acts = acts or [{"type": "color_by_code", "kind": "math"}, {"type": "ten_frames", "kind": "math"},
                    {"type": "reading_comprehension", "kind": "reading"}, {"type": "dot_to_dot", "kind": "math"}]
    n = len(acts)
    for p in range(1, np_ + 1):
        im = Image.new("RGB", (510, 660), "white"); d = ImageDraw.Draw(im)
        for i in range(p % 4 + 1): d.ellipse([60 + i * 90, 200, 140 + i * 90, 300], outline="black", width=5)
        im.save(b / "hi" / ("p-%02d.png" % p))
    (b / "content.json").write_text(json.dumps({"title": "x", "term": term, "theme": theme, "grade": grade, "slug": "slug", "activities": acts}))
    km = {str(4 + i): 4 + n + i for i in range(n)} if keys else {}
    (b / "meta.json").write_text(json.dumps({"NP": np_, "activities": n, "TOC": [[4 + i, "t", "s", "math"] for i in range(n)], "KEYMAP": km}))
    return b


class Season(unittest.TestCase):
    def setUp(self): self.cfg = MB.load_config()

    def test_seasons_from_product_text(self):
        pick = lambda term, theme="": MB.pick_season({"term": term, "theme": theme}, "x", self.cfg)
        self.assertEqual(pick("december math activities 1st grade", "December Gingerbread"), "december")
        self.assertEqual(pick("winter activities kindergarten"), "winter")
        self.assertEqual(pick("thanksgiving reading comprehension", "thanksgiving / fall"), "thanksgiving")
        self.assertEqual(pick("valentines day math"), "valentine")
        self.assertEqual(pick("fractions practice"), "default")

    def test_december_keeps_the_approved_orange_red_and_lime(self):
        p = MB.palette_for("december", self.cfg)
        self.assertEqual(p["band"], (255, 67, 22)); self.assertEqual(p["pill"], (230, 255, 46))

    def test_pill_falls_back_to_white_when_it_does_not_contrast(self):
        cfg = json.loads(json.dumps(self.cfg)); cfg["seasons"]["winter"].update(band="#E6FF2E", pill="#E8FF40")
        p = MB.palette_for("winter", cfg)
        self.assertEqual(p["pill"], MB.WHITE)
        self.assertEqual(p["title"], (38, 24, 18))                      # white title on a pale band would not read

    def test_every_configured_prop_exists(self):
        for s in list(self.cfg["seasons"].values()) + [self.cfg["default"]]:
            for n in s["props"] + s["accents"]:
                self.assertIsNotNone(MB.load_prop(n), n)

    def test_badge_priority_uses_real_data_only(self):
        acts = [{"type": "ten_frames"}] * 5
        self.assertEqual(MB.badge_lines(5, 5, acts, self.cfg)[1], "answer_keys")
        self.assertEqual(MB.badge_lines(2, 5, acts, self.cfg)[1], "activities")
        self.assertEqual(MB.badge_lines(0, 5, acts + [{"type": "color_by_code"}], self.cfg)[1], "color_by_code")
        self.assertEqual(MB.badge_lines(0, 5, acts, self.cfg)[0][0][0], "5")


class Derive(unittest.TestCase):
    def test_text_matches_the_coral_cover(self):
        with tempfile.TemporaryDirectory() as t:
            s = MB.derive(_build(t))
        self.assertEqual(s["title"], "DECEMBER MORNING WORK|ACTIVITIES"); self.assertEqual(s["sub"], "NO PREP K PACKET")
        self.assertEqual(s["footer_right"], "K \u2022 12 PAGES"); self.assertEqual(s["season"], "december")

    def test_long_theme_is_split_not_suffixed(self):
        self.assertEqual(MB.cover_title({"term": "thanksgiving reading comprehension 2nd grade"}), "THANKSGIVING READING|COMPREHENSION")

    def test_three_distinct_real_pages_with_keys(self):
        with tempfile.TemporaryDirectory() as t:
            s = MB.derive(_build(t))
        self.assertEqual(len(set(s["show_page_numbers"])), 3)
        self.assertTrue(all(4 <= p < 8 for p in s["show_page_numbers"]))
        self.assertTrue(all(i["key"] for i in s["page_info"]))

    def test_fit_raises_instead_of_overflowing(self):
        with self.assertRaises(MB.FitError):
            MB.fit_title(["SUPERCALIFRAGILISTICEXPIALIDOCIOUS" * 3, "X"], 400, 100, floor=200)


class Colouring(unittest.TestCase):
    def test_generic_page_gets_crayon_fill_and_keeps_its_ink(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "p.png"; _page(p)
            out = np.asarray(CC.colourize(p, amount=1.0, seed=3)).astype(int)
        inside = out[700:860, 480:680].reshape(-1, 3)
        sat = (inside.max(1) - inside.min(1))
        self.assertGreater(float((sat > 40).mean()), 0.4)
        self.assertTrue((out[610:614, 570:590].mean(2) < 60).any())      # the ring outline is still black
        self.assertGreater(out[1300:1400, 300:800].min(), 200)           # the answer box (a rectangle) stays blank

    def test_colour_by_code_copies_the_keys_own_colour_onto_some_regions(self):
        with tempfile.TemporaryDirectory() as t:
            p, k = Path(t) / "p.png", Path(t) / "k.png"; _page(p); _page(k, fill=(240, 60, 40))
            out = np.asarray(CC.colourize(p, k, "color_by_code", amount=1.0, seed=1)).astype(int)
        px = out[700:860, 480:680].reshape(-1, 3)
        self.assertGreater(float(((px[:, 0] > 150) & (px[:, 1] < 140)).mean()), 0.3)   # key's red, not a palette guess

    def test_untouched_when_amount_zero(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "p.png"; _page(p)
            a = np.asarray(CC.colourize(p, amount=0, answers=0)); b = np.asarray(Image.open(p).convert("RGB"))
        self.assertTrue((a == b).all())

    def test_answers_are_copied_as_pencil_grey(self):
        with tempfile.TemporaryDirectory() as t:
            p, k = Path(t) / "p.png", Path(t) / "k.png"; _page(p); _page(k, digit=True)
            out = np.asarray(CC.colourize(p, k, amount=0, answers=1.0, seed=2)).astype(int)
        box = out[1285:1375, 495:565].reshape(-1, 3)
        dark = box[box.sum(1) < 600]
        self.assertGreater(len(dark), 200)
        self.assertLess(float(np.abs(dark[:, 0] - dark[:, 2]).mean()), 40)   # grey, not the key's red


class Placement(unittest.TestCase):
    def test_badge_never_touches_page_ink(self):
        panel = Image.new("RGB", (1190, 1250), (200, 160, 110)); ink = Image.new("L", panel.size, 0)
        ImageDraw.Draw(ink).rectangle([150, 90, 950, 1150], fill=255)
        pal = MB.palette_for("december", MB.load_config())
        got = MB.place_badge(panel, lambda R: MB.make_badge([("ANSWER", 1.0), ("KEYS", 1.3), ("INCLUDED", 0.78)], R, pal), 140, ink)
        self.assertIsNotNone(got)
        cx, cy, R = got
        self.assertGreater(cx - R, 950 - 4)                                  # fully right of the ink

    def test_props_stay_off_the_page(self):
        panel = Image.new("RGB", (800, 620), (200, 160, 110)); mask = Image.new("L", panel.size, 0)
        ImageDraw.Draw(mask).rectangle([220, 40, 580, 580], fill=255)
        before = np.asarray(panel).copy()
        spr = MB.rot_sprite(MB._fit_side(MB.load_prop("star"), 150), 20)
        MB.scatter_props(panel, [spr], mask, np.random.default_rng(1), min_vis=[0.97])
        changed = (np.asarray(panel).astype(int) != before.astype(int)).any(2)
        self.assertGreater(changed.sum(), 1000)                              # it was placed
        self.assertLess(changed[60:560, 240:560].mean(), 0.06)               # and left the page interior alone


class Render(unittest.TestCase):
    def test_render_deterministic_square_and_seasonal(self):
        with tempfile.TemporaryDirectory() as t:
            b = _build(t)
            a = MB.render(b, Path(t) / "o1", size=800)[0]; c = MB.render(b, Path(t) / "o2", size=800)[0]
            with Image.open(a) as x, Image.open(c) as y:
                self.assertEqual(x.size, (800, 800)); self.assertEqual(x.tobytes(), y.tobytes())
                px = x.getpixel((60, 120))
            self.assertEqual(px[0] > 200 and px[2] < 80, True)               # december band is orange-red
            spec = json.loads((Path(t) / "o1" / "_bold.json").read_text())
            self.assertEqual(spec["season"], "december"); self.assertEqual(spec["badge_reason"], "answer_keys")


if __name__ == "__main__":
    unittest.main()
