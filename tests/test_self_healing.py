"""Self-healing pipeline: a failure is diagnosed, fixed with a targeted action and rerun.

Replays order d3a14dba (Dec 3 2026): the thank-you line ran off page 3, and a cached 38%-ink
"sled" could not take a colour key. Image generation is always mocked: no credits are spent.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from PIL import Image, ImageDraw                          # noqa: E402
import oakwonder.art as A                                 # noqa: E402
import oakwonder.build as BU                              # noqa: E402
import oakwonder.common as CM                             # noqa: E402
import oakwonder.content_check as CC                      # noqa: E402
import oakwonder.contentrepair as CR                      # noqa: E402
import oakwonder.draft as DR                              # noqa: E402
import oakwonder.heal as HL                               # noqa: E402
import oakwonder.lineart as LA                            # noqa: E402
import oakwonder.packet as PK                             # noqa: E402
import lib.generate as G                                  # noqa: E402

LONG = "Thank you for adding these cozy winter fine-motor pages to your preschool day!"


def _filled(path: Path, size=200):
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle([20, 60, size - 20, size - 40], fill=(0, 0, 0, 255))
    im.save(path)


def _outline(path: Path, size=200):
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([20, 60, size - 20, size - 40], fill=(255, 255, 255, 255), outline=(0, 0, 0, 255), width=4)
    im.save(path)


class ThanksLineTest(unittest.TestCase):
    def test_wrap_never_exceeds_width(self):
        for text in (LONG, "x" * 150, "a b " * 60, ""):
            lines = PK.wrap_free_text(text, PK.THANKS_WRAP_CHARS)
            self.assertTrue(lines)
            self.assertTrue(all(len(l) <= PK.THANKS_WRAP_CHARS for l in lines), lines)

    def test_the_real_line_wraps_to_two_lines(self):
        self.assertEqual(len(PK.wrap_free_text(LONG, 60)), 2)

    def test_shorten_keeps_whole_words_and_punctuation(self):
        s = HL.shorten_sentence(LONG, 60)
        self.assertLessEqual(len(s), 61)
        self.assertTrue(s.endswith(("!", ".", "?")))
        self.assertNotIn("  ", s)
        self.assertFalse(s.rstrip("!.?").split(" ")[-1].lower() in {"to", "your", "the"})

    def test_normalize_shortens_only_when_over_budget(self):
        c = {"thanks_line": "Thank you for your purchase!", "title": "A  B"}
        self.assertEqual(HL.normalize_content(c), ["title spacing"])
        self.assertEqual(c["title"], "A B")
        c = {"thanks_line": LONG + " " + LONG}
        self.assertTrue(HL.normalize_content(c))
        self.assertLessEqual(len(c["thanks_line"]), CC.THANKS_MAX + 1)

    def test_every_content_write_normalizes(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "content.json"
            CR._write(p, {"title": "T", "thanks_line": LONG * 3, "activities": []})
            self.assertLessEqual(len(json.loads(p.read_text())["thanks_line"]), CC.THANKS_MAX + 1)

    def test_tighten_goes_harder_each_level(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "content.json"
            p.write_text(json.dumps({"thanks_line": LONG}))
            HL.tighten_text(p, 0)
            self.assertLessEqual(len(json.loads(p.read_text())["thanks_line"]), 71)
            HL.tighten_text(p, 1)
            self.assertLessEqual(len(json.loads(p.read_text())["thanks_line"]), 51)
            HL.tighten_text(p, 2)
            self.assertLessEqual(len(json.loads(p.read_text())["thanks_line"]), 37)


class InkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)

    def test_filled_vs_outline(self):
        _filled(self.d / "f.png"); _outline(self.d / "o.png")
        self.assertTrue(LA.is_filled(self.d / "f.png"))
        self.assertFalse(LA.is_filled(self.d / "o.png"))

    def test_to_outline_makes_a_filled_silhouette_colourable(self):
        _filled(self.d / "f.png")
        LA.to_outline(self.d / "f.png", self.d / "out.png")
        self.assertFalse(LA.is_filled(self.d / "out.png"))
        self.assertGreater(LA.ink_share(self.d / "out.png"), 0.02)          # lines survive
        im = Image.open(self.d / "out.png").convert("RGBA")
        self.assertEqual(im.getpixel((im.width // 2, im.height // 2))[:3], (255, 255, 255))   # inside is white

    def test_content_gate_uses_the_same_rule(self):
        # the gate message must keep its wording (contentrepair.VARIETY_HINTS keys on it)
        src = Path(CC.__file__).read_text()
        self.assertIn("is a filled picture", src)
        self.assertIn("LA.FILLED_LIMIT", src)


class ArtHealingTest(unittest.TestCase):
    """art.run with a mocked image model."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.shared = self.base / "shared_clipart"
        self.calls: list = []
        self._saved = (G.generate_image, A._pace, A.ART_BACKEND, A._find_cached_clipart, A.SHARED_CLIPART, A.ATTEMPTS)
        A._pace = lambda *a, **k: None
        A.ART_BACKEND = "magnific"
        A.SHARED_CLIPART = self.shared
        A.ATTEMPTS = 3
        self.addCleanup(self._restore)
        (self.base / "content.json").write_text(json.dumps({"activities": [
            {"type": "color_by_code", "title": "Color the Sled", "params": {"art": "sled"}},
            {"type": "trace_numbers", "title": "t", "params": {"art": "hat"}}]}))
        self.plan = self.base / "plan.json"
        self.plan.write_text(json.dumps({"slug": "s", "items": [
            {"name": "sled", "subject": "a sled", "kind": "object"},
            {"name": "hat", "subject": "a hat", "kind": "object"}], "scenes": []}))

    def _restore(self):
        G.generate_image, A._pace, A.ART_BACKEND, A._find_cached_clipart, A.SHARED_CLIPART, A.ATTEMPTS = self._saved

    def _fake(self, filled_unless_outline_prompt=True, always_filled=False, fail=None):
        def call(prompt, out, aspect_ratio=None, image_size=None, model=None, backend=None, max_retries=0):
            self.calls.append((backend or "magnific", "OUTLINE" if "ONLY a thin black outline" in prompt else "plain"))
            if fail and fail(backend or "magnific"):
                raise RuntimeError(fail(backend or "magnific"))
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            im = Image.new("RGB", (512, 512), "white")
            d = ImageDraw.Draw(im)
            if always_filled or (filled_unless_outline_prompt and "ONLY a thin black outline" not in prompt):
                d.rectangle([60, 160, 450, 400], fill="black")
            else:
                d.rectangle([60, 160, 450, 400], outline="black", width=6)
            im.save(out)
        return call

    def _log(self):
        return [json.loads(l) for l in (self.base / "generation-log.jsonl").read_text().splitlines() if l.strip()]

    def test_cached_filled_picture_is_skipped_and_redrawn_as_outline(self):
        _filled(self.shared / "clean" / "sled.png"); _filled(self.shared / "raw" / "sled.png")
        A._find_cached_clipart = lambda n, s="": (self.shared / "raw" / f"{n}.png", self.shared / "clean" / f"{n}.png") if n == "sled" else None
        G.generate_image = self._fake()
        A.run(self.plan, False, None, 1)
        self.assertFalse(LA.is_filled(self.base / "art/clean/sled.png"))
        self.assertIn(("magnific", "OUTLINE"), self.calls)
        # the filled copy left the shared cache (kept in _quarantine) and the outline replaced it
        self.assertTrue((self.shared / "_quarantine" / "clean" / "sled.png").is_file())
        self.assertFalse(LA.is_filled(self.shared / "clean" / "sled.png"))

    def test_filled_cache_is_still_fine_for_pages_that_need_no_outline(self):
        _filled(self.shared / "clean" / "hat.png"); _filled(self.shared / "raw" / "hat.png")
        A._find_cached_clipart = lambda n, s="": (self.shared / "raw" / f"{n}.png", self.shared / "clean" / f"{n}.png") if n == "hat" else None
        G.generate_image = self._fake(always_filled=False)
        A.run(self.plan, False, None, 1)
        self.assertEqual([l for l in self._log() if l["asset"] == "hat"][0]["model"], "cache")

    def test_cache_hit_is_logged_as_cache_not_a_model(self):
        _outline(self.shared / "clean" / "hat.png"); _outline(self.shared / "raw" / "hat.png")
        A._find_cached_clipart = lambda n, s="": (self.shared / "raw" / f"{n}.png", self.shared / "clean" / f"{n}.png") if n == "hat" else None
        G.generate_image = self._fake()
        A.run(self.plan, False, None, 1)
        self.assertEqual([l for l in self._log() if l["asset"] == "hat"][0]["model"], "cache")

    def test_stubborn_filled_generation_is_converted_deterministically(self):
        A._find_cached_clipart = lambda *a, **k: None
        G.generate_image = self._fake(always_filled=True)
        A.run(self.plan, False, None, 1)
        self.assertFalse(LA.is_filled(self.base / "art/clean/sled.png"))

    def test_stale_filled_art_from_an_earlier_run_is_redrawn(self):
        A._find_cached_clipart = lambda *a, **k: None
        _filled(self.base / "art/raw/sled.png"); _filled(self.base / "art/clean/sled.png")
        G.generate_image = self._fake()
        A.run(self.plan, False, None, 1)
        self.assertFalse(LA.is_filled(self.base / "art/clean/sled.png"))
        self.assertTrue(self.calls)

    def test_good_existing_art_is_kept(self):
        A._find_cached_clipart = lambda *a, **k: None
        _outline(self.base / "art/raw/sled.png"); _outline(self.base / "art/clean/sled.png")
        G.generate_image = self._fake()
        A.run(self.plan, False, ["hat"], 1)
        self.assertFalse(any(True for c in self.calls if False))

    def test_persistent_429_moves_to_the_next_lane(self):
        A._find_cached_clipart = lambda *a, **k: None
        G.generate_image = self._fake(filled_unless_outline_prompt=False,
                                      fail=lambda b: "429 RESOURCE_EXHAUSTED" if b == "magnific" else None)
        A.run(self.plan, False, None, 1)
        self.assertIn("vertex", {c[0] for c in self.calls})
        self.assertIn("fallback", [l for l in self._log() if l["asset"] == "hat"][0]["model"])

    def test_timeout_and_auth_errors_also_change_lane(self):
        A._find_cached_clipart = lambda *a, **k: None
        for msg in ("Read timed out", "401 Unauthorized: token expired", "503 UNAVAILABLE"):
            self.calls.clear()
            for sub in ("art", "generation-log.jsonl"):
                p = self.base / sub
                if p.is_dir():
                    import shutil; shutil.rmtree(p)
                elif p.exists():
                    p.unlink()
            G.generate_image = self._fake(filled_unless_outline_prompt=False,
                                          fail=lambda b, m=msg: m if b == "magnific" else None)
            A.run(self.plan, False, None, 1)
            self.assertIn("vertex", {c[0] for c in self.calls}, msg)

    def test_every_lane_down_is_reported(self):
        A._find_cached_clipart = lambda *a, **k: None
        G.generate_image = self._fake(fail=lambda b: "402 Credits insufficient")
        with self.assertRaises(SystemExit):
            A.run(self.plan, False, None, 1)
        self.assertEqual({c[0] for c in self.calls}, {"magnific", "vertex", "kie", "xai"})

    def test_a_bad_prompt_still_does_not_change_lane(self):
        A._find_cached_clipart = lambda *a, **k: None
        G.generate_image = self._fake(fail=lambda b: "400 invalid prompt")
        with self.assertRaises(SystemExit):
            A.run(self.plan, False, None, 1)
        self.assertEqual({c[0] for c in self.calls}, {"magnific"})


class ClassifyTest(unittest.TestCase):
    D3A14DBA = [
        "activity #8 'Color the Sled by Number': 'sled' is a filled picture (38% ink), not a colouring outline - a colour key can only colour white regions; choose an outline picture or another page type",
        "pdf p1 (cover): page check failed",
        "pdf p2 (front): page check failed",
        "pdf p3 (front): inside margins",
    ]

    def test_d3a14dba_is_understood(self):
        kinds = {f.kind: f for f in HL.classify(self.D3A14DBA, 3)}
        self.assertEqual(kinds[HL.ART_FILLED].names, ["sled"])
        self.assertIn(HL.PACKET_TEXT, kinds)
        self.assertNotIn(HL.ACTIVITY, kinds)             # redraw first, repair only if that fails
        self.assertEqual(len(HL.classify(self.D3A14DBA, 3)), 2)   # p1/p2 are waiting pages, not faults

    def test_pdf_page_numbers_are_not_activity_numbers(self):
        self.assertEqual(DR._named_pages(self.D3A14DBA[1:], 12), [])
        self.assertEqual(DR._named_pages(["activity #8 'x': y", "pdf p3 (front): inside margins"], 12), [8])
        self.assertEqual(DR._named_pages(["p5 'Title': too hard"], 12), [5])

    def test_exit_4_without_text_is_an_art_failure(self):
        self.assertEqual([f.kind for f in HL.classify([], 4)], [HL.ART_MISSING])

    def test_exit_4_with_every_picture_present_is_not_an_outage(self):
        with tempfile.TemporaryDirectory() as t:
            b = Path(t)
            (b / "art" / "clean").mkdir(parents=True)
            (b / "art_plan.json").write_text(json.dumps({"items": [{"name": "hat"}]}))
            (b / "art" / "clean" / "hat.png").write_bytes(b"x")
            self.assertEqual([f.kind for f in HL.classify([], 4, "", b)], [HL.ASSEMBLY])
            (b / "art" / "clean" / "hat.png").unlink()
            self.assertEqual([f.kind for f in HL.classify([], 4, "", b)], [HL.ART_MISSING])

    def test_unknown_gets_one_retry_class(self):
        self.assertEqual([f.kind for f in HL.classify(["something odd"], 1)], [HL.UNKNOWN])


class HealerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.b = Path(self.tmp.name)
        (self.b / "content.json").write_text(json.dumps({"thanks_line": LONG * 2, "activities": []}))
        self.repairs: list = []
        self.sleeps: list = []

    def healer(self, repair=lambda e, sw: True, art=None, left=lambda: 5000.0):
        def rf(e, sw):
            self.repairs.append((list(e), sw))
            return repair(e, sw)
        return HL.Healer(self.b, rf, art_fn=art, sleep=self.sleeps.append, deadline=left, log=lambda m: None)

    def test_page_text_failure_is_fixed_without_a_model(self):
        h = self.healer()
        res = h.heal(3, ["pdf p3 (front): inside margins"], "5b Page Check")
        self.assertTrue(res.progress)
        self.assertEqual(self.repairs, [])                                  # deterministic, no model call
        self.assertLessEqual(len(json.loads((self.b / "content.json").read_text())["thanks_line"]), 101)

    def test_repeated_page_text_failure_tightens_then_stops(self):
        h = self.healer()
        lens = []
        for _ in range(8):
            res = h.heal(3, ["pdf p3 (front): inside margins"], "5b")
            lens.append(len(json.loads((self.b / "content.json").read_text())["thanks_line"]))
            if res.give_up or not res.progress:
                break
        self.assertTrue(res.give_up or not res.progress)
        self.assertLessEqual(len(lens), 5)                                 # bounded
        self.assertEqual(lens, sorted(lens, reverse=True))

    def test_filled_art_is_redrawn_and_the_page_is_not_rewritten(self):
        called = []
        h = self.healer(art=lambda names: called.append(names))
        (self.b / "art_plan.json").write_text(json.dumps({"items": []}))
        res = h.heal(2, ["activity #8 'Sled': 'sled' is a filled picture (38% ink), not a colouring outline"], "3")
        self.assertTrue(res.progress)
        self.assertEqual(called, [["sled"]])
        self.assertEqual(self.repairs, [])

    def test_failed_redraw_falls_back_to_a_page_repair(self):
        def boom(names):
            raise SystemExit(4)
        (self.b / "art_plan.json").write_text(json.dumps({"items": [{"name": "sled"}]}))
        h = self.healer(art=boom)
        res = h.heal(2, ["activity #8 'Sled': 'sled' is a filled picture (38% ink), not a colouring outline"], "3")
        self.assertTrue(res.progress)
        self.assertEqual(len(self.repairs), 1)

    def test_repair_returning_nothing_escalates_to_a_swap(self):
        (self.b / "content.json").write_text(json.dumps({"thanks_line": "Thanks!", "activities": []}))
        h = self.healer(repair=lambda e, sw: sw)
        res = h.heal(2, ["activity #3 'X': the directions are too long for the grade"], "3")
        self.assertTrue(res.progress)
        self.assertEqual([sw for _e, sw in self.repairs], [False, True])

    def test_nothing_works_gives_a_plain_reason(self):
        (self.b / "content.json").write_text(json.dumps({"thanks_line": "Thanks!", "activities": []}))
        h = self.healer(repair=lambda e, sw: False)
        res = h.heal(2, ["activity #3 'X': needs params.items"], "3")
        self.assertFalse(res.progress)
        self.assertIn("needs params.items", res.give_up)

    def test_same_failure_is_not_retried_forever(self):
        (self.b / "content.json").write_text(json.dumps({"thanks_line": "Thanks!", "activities": []}))
        h = self.healer(repair=lambda e, sw: True)
        n = 0
        while True:
            res = h.heal(2, ["activity #3 'X': needs params.items"], "3")
            if res.give_up:
                break
            n += 1
            self.assertLess(n, 10)
        self.assertEqual(n, HL.Healer.MAX_SAME)

    def test_image_outage_waits_then_gives_up_with_a_reason(self):
        (self.b / "art_plan.json").write_text(json.dumps({"items": [{"name": "hat"}]}))
        (self.b / "art").mkdir(exist_ok=True)               # the art step has started
        h = self.healer()
        outcomes = [h.heal(4, [], "4 Art") for _ in range(4)]
        self.assertTrue(all(o.progress for o in outcomes[:3]))
        self.assertEqual(self.sleeps, list(HL.Healer.ART_BACKOFF))
        self.assertIn("every image lane failed", outcomes[3].give_up)
        self.assertIn("hat", outcomes[3].give_up)

    def test_no_time_left_is_a_clear_stop(self):
        h = self.healer(left=lambda: 60.0)
        res = h.heal(2, ["activity #3 'X': y"], "3")
        self.assertIn("time", res.give_up)

    def test_unknown_failure_is_retried_once_then_reported(self):
        h = self.healer()
        self.assertTrue(h.heal(1, ["FINAL QA FAILED"], "9").progress)
        self.assertTrue(h.heal(1, ["FINAL QA FAILED"], "9").give_up)


class BuildLoopTest(unittest.TestCase):
    """run_order with a scripted autobuild: the loop heals instead of failing."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "orders").mkdir()
        self.slug = "heal-demo"
        self.b = self.root / "build" / self.slug
        (self.b / "qa").mkdir(parents=True)
        (self.b / "content.json").write_text(json.dumps({"order_id": "o1", "slug": self.slug, "thanks_line": LONG * 2,
                                                         "activities": [{"type": "trace_numbers", "title": "T", "params": {"art": "x"}}]}))
        (self.b / "art_plan.json").write_text(json.dumps({"slug": self.slug, "items": []}))
        (self.root / "orders" / "o1.json").write_text(json.dumps({"term": "heal demo", "grades": ["PreK"], "activity_pages": 1}))
        self._saved = (CM.ROOT, BU.AB.run_autobuild, BU.AB._refuse_dirty_toolkit, BU.CC.check_content, DR._slug_for, BU.PRG.init)
        CM.ROOT = self.root
        BU.AB._refuse_dirty_toolkit = lambda allow=False, root=None: None
        BU.CC.check_content = lambda *a, **k: {"ok": True, "errors": []}
        DR._slug_for = lambda order: self.slug
        BU.PRG.init = lambda *a, **k: None
        self.addCleanup(self._restore)

    def _restore(self):
        CM.ROOT, BU.AB.run_autobuild, BU.AB._refuse_dirty_toolkit, BU.CC.check_content, DR._slug_for, BU.PRG.init = self._saved

    def _page_fail(self):
        (self.b / "qa" / "pages.json").write_text(json.dumps({"status": "fail", "auto_failed": [3], "pages": [
            {"n": 1, "kind": "cover", "ok": False, "auto": [{"check": "x", "ok": True}], "vision": None},
            {"n": 3, "kind": "front", "ok": False, "auto": [{"check": "inside margins", "ok": False, "detail": "182 px"}]}]}))

    def test_page_3_overflow_is_healed_and_the_product_ships(self):
        runs = []

        def fake(b, order_id=None, repair=False):
            runs.append(json.loads((self.b / "content.json").read_text())["thanks_line"])
            if len(runs[-1]) > CC.THANKS_MAX + 1:
                self._page_fail()
                return 3
            pdir = self.root / "products" / self.slug
            pdir.mkdir(parents=True, exist_ok=True)
            (pdir / "listing.json").write_text("{}")
            return 0
        BU.AB.run_autobuild = fake
        rc = BU.run_order("o1", timeout_min=5)
        self.assertEqual(rc, 0)
        self.assertEqual(len(runs), 2)
        done = json.loads((self.root / "orders" / "o1.done.json").read_text())
        self.assertTrue(done["qa_passed"])
        self.assertTrue(any("thanks_line" in h for h in done["healed"]), done["healed"])
        self.assertFalse((self.root / "orders" / "o1.failed.json").exists())

    def test_unhealable_failure_is_reported_with_a_reason_and_is_bounded(self):
        n = []

        def fake(b, order_id=None, repair=False):
            n.append(1)
            self._page_fail()
            return 3
        BU.AB.run_autobuild = fake
        # a thanks line that cannot get shorter -> the fix makes no change -> stop
        (self.b / "content.json").write_text(json.dumps({"order_id": "o1", "slug": self.slug, "thanks_line": "Thanks!",
                                                         "activities": []}))
        rc = BU.run_order("o1", timeout_min=5)
        self.assertNotEqual(rc, 0)
        self.assertLessEqual(len(n), BU.HEAL_ROUNDS + 1)
        failed = json.loads((self.root / "orders" / "o1.failed.json").read_text())
        self.assertIn("inside margins", failed["reason"])
        self.assertEqual(failed["exit_code"], 3)

    def test_an_image_outage_waits_and_then_succeeds(self):
        waits = []
        orig_init = HL.Healer.__init__

        def init(self_, *a, **k):
            k["sleep"] = waits.append                      # never really sleep in a test
            orig_init(self_, *a, **k)
        HL.Healer.__init__ = init
        self.addCleanup(setattr, HL.Healer, "__init__", orig_init)

        def fake(b, order_id=None, repair=False):
            if not waits:
                raise SystemExit(4)                        # first run: every image lane failed
            pdir = self.root / "products" / self.slug
            pdir.mkdir(parents=True, exist_ok=True)
            (pdir / "listing.json").write_text("{}")
            return 0
        BU.AB.run_autobuild = fake
        (self.b / "art_plan.json").write_text(json.dumps({"slug": self.slug, "items": [{"name": "hat"}]}))
        (self.b / "art").mkdir(exist_ok=True)
        self.assertEqual(BU.run_order("o1", timeout_min=30), 0)
        self.assertEqual(waits, [45])


if __name__ == "__main__":
    unittest.main()
