"""Regression tests for the five defects found on 2026-12-28.

1. reading yes/no questions render Yes/No and unanswerable questions block QA
2. skill badges are never cut mid-phrase
3. What's Included never truncates with an ellipsis
4. blueprints only plan page types the curriculum gate accepts for the grade
5. a fresh order gets a non-colliding output slug
"""
from __future__ import annotations

import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

import _support  # noqa: F401

from oakwonder import answerability as ANS
from oakwonder import autobuild as AB
from oakwonder import blueprints as BPL
from oakwonder import curriculum as CU
from oakwonder import draft as DR
from oakwonder import packet as PK
from oakwonder import pagecheck as PC
from oakwonder import planner as PL
from oakwonder import preflight as PF
from oakwonder import rulebook as RB
from oakwonder import skill_labels as SL
from oakwonder import slugs as SLG


class _Art:
    def img(self, *a, **k):
        return ""


def _reading(qs=None):
    return {"type": "reading_comprehension", "title": "Read and Answer: The Bed Story",
            "instr": "Circle the answer to each question.", "skill": "Answer questions about key details",
            "params": {"passage": ["Nora set up a doll bed.", "Sam put a doll on it.", "Nora set a quilt on the doll."],
                       "questions": qs if qs is not None else [
                           {"q": "What did Sam put on the bed?", "choices": ["a hat", "a book", "a doll"], "answer": "a doll"},
                           {"q": "What did Nora set on the doll?", "choices": ["a sock", "a quilt", "a bag"], "answer": "a quilt"},
                           {"q": "Sam put a frog on the bed.", "yes": False}]}}


def _texts(svg):
    return [t["s"] for t in ANS.svg_texts(svg)]


class ReadingYesNo(unittest.TestCase):
    def test_yes_no_choices_render_and_key_marks_the_answer(self):
        a = _reading()
        fn = PK.act_reading_comprehension(_Art(), a["params"])
        body, _ = fn(False)
        self.assertIn("Yes", _texts(body))
        self.assertIn("No", _texts(body))
        kb, ov = fn(True)
        self.assertEqual(ov.count("<ellipse"), 3)
        self.assertEqual(ANS.page_problems(body, a, False), [])
        self.assertEqual(ANS.page_problems(kb + ov, a, True), [])

    def test_variants_normalise(self):
        q = ANS.reading_question({"q": "The tree is red.", "choices": ["yes", "no"], "answer": False, "yes": False})
        self.assertEqual((q["kind"], q["choices"], q["answer"]), ("yes_no", ["Yes", "No"], 1))
        q = ANS.reading_question({"q": "Sam has a hat.", "yes": True})
        self.assertEqual(q["answer"], 0)
        q = ANS.reading_question({"question": "Who?", "choices": ["Mia", "Tom"], "answer": 1})
        self.assertEqual((q["q"], q["answer"]), ("Who?", 1))

    def test_missing_choices_and_missing_key_mark_are_blocking(self):
        a = _reading()
        kb, ov = PK.act_reading_comprehension(_Art(), a["params"])(True)
        stripped = re.sub(r"<text[^>]*>(Yes|No)</text>", "", kb)
        self.assertTrue(any("'Yes' is not drawn" in p for p in ANS.page_problems(stripped, a, False)))
        last = ov.rindex("<ellipse")
        self.assertTrue(any("does not mark the answer 'No'" in p for p in ANS.page_problems(kb + ov[:last], a, True)))

        meta = {"DIV": 5, "KEYMAP": {4: 6}, "TOC": [[4, a["title"], a["skill"], ""]]}
        checks = PC.layout_text_checks(6, PK.svg(kb + ov[:last], 6), meta, {4: a})
        hit = [c for c in checks if c["check"] == PC.ANSWERABLE_CHECK]
        self.assertTrue(hit and not hit[0]["ok"])

    def test_unanswerable_content_is_refused_before_rendering(self):
        bad = _reading([{"q": "Why?", "choices": ["a", "b", "c"]}, {"q": "Retell it.", "answer": "x"}])
        C = {"slug": "t", "activities": [bad]}
        with mock.patch.object(PK, "page_style", return_value="legacy"):
            probs = PK.preflight(C)
            rep = PF.preflight_check(dict(C, page_style="legacy"), plan_pages=False)
        self.assertTrue(any("cannot mark it" in p for p in probs), probs)
        self.assertTrue(any("0 answer choice" in p for p in probs), probs)
        self.assertTrue(any(p.startswith("answerability:") for p in rep["problems"]))

    def test_final_pdf_text_check(self):
        a = _reading()
        good = "a hat a book a doll a sock a quilt a bag Yes No"
        self.assertEqual(ANS.pdf_text_problems(good, a), [])
        self.assertTrue(ANS.pdf_text_problems(good.replace("Yes No", ""), a))

    def test_vision_complaint_about_missing_choices_stays_blocking(self):
        b = Path(_support.tmpdir("look"))
        (b / "qa").mkdir()
        a = _reading()
        (b / "content.json").write_text(json.dumps({"activities": [a]}))
        (b / "meta.json").write_text(json.dumps({"TOC": [[4, a["title"], "", ""]], "KEYMAP": {"4": 6}}))
        (b / "qa" / "pages.json").write_text(json.dumps({"pages": [{"n": 4, "kind": "activity"}]}))
        out = AB._advisory(b, "page look", [(4, "fail", "Item 3 has a large blank box with no answer choices")])
        self.assertEqual(out[0][1], "fail")
        self.assertTrue(out[0][2].startswith("blocking:"))
        out = AB._advisory(b, "page look", [(4, "fail", "the pictures look a little small")])
        self.assertEqual(out[0][1], "pass")


SKILLS = [("Retell events in sequence", "story_retell"), ("Complete a counting sequence", "missing_numbers"),
          ("Track a spatial path in number order", "maze"), ("Answer questions about key details", "reading_comprehension"),
          ("Trace numerals and connect them to quantities", "trace_numbers"),
          ("Count each picture in the scene, color one box per picture in the graph, circle which has the most", "picture_graph")]


class SkillBadges(unittest.TestCase):
    def test_every_page_type_has_a_complete_label(self):
        for t in PK.TYPES:
            self.assertIn(t, SL.TYPE_LABELS, t)
            self.assertTrue(SL.is_complete(SL.TYPE_LABELS[t]), t)
            self.assertTrue(SL.type_label(t, 16), t)

    def test_concise_labels_are_complete(self):
        for s, t in SKILLS:
            for n in (16, 24, 26):
                for at in (t, ""):
                    lbl = SL.concise(s, n, atype=at)
                    self.assertLessEqual(len(lbl), n)
                    self.assertTrue(SL.is_complete(lbl), lbl)
        for frag in ("Retell events in", "Track a spatial path in", "Answer questions about", "Count…"):
            self.assertFalse(SL.is_complete(frag), frag)

    def test_badge_layout_keeps_the_whole_label(self):
        for s, t in SKILLS:
            label, size, lines = SL.badge(s, 236, 19, 12, 2, 0.58, atype=t)
            self.assertEqual(" ".join(lines), label)
            self.assertTrue(SL.is_complete(label))
            self.assertTrue(all(len(x) * size * 0.58 <= 236 for x in lines))
        self.assertEqual(SL.badge("Retell events in sequence", 236)[0], "Retell events in sequence")

    def test_site_badge_renderer(self):
        try:
            from oakwonder import activity_templates as AT
        except ImportError:
            AT = None
        if AT is not None:
            for style in ("left_badge", "bubble_ribbon", "branded_ribbon_dashed"):
                for s, t in SKILLS:
                    hdr = AT.render_header({"header_style": style}, "Title", "Do it.", skill=s, atype=t)
                    g = re.search(r"<g class='skill-badge'>(.*?)</g>", hdr, re.S)
                    self.assertIsNotNone(g, style)
                    label = " ".join(_texts(g.group(1)))
                    self.assertTrue(SL.is_complete(label), (style, label))
                    self.assertNotIn("...", label)
                    self.assertEqual(PC.collisions(hdr), [], (style, s))
                    meta = {"DIV": None, "KEYMAP": {}, "TOC": []}
                    chk = [c for c in PC.layout_text_checks(4, PK.svg(hdr, 4), meta, {}) if c["check"] == PC.LABEL_CHECK]
                    self.assertTrue(chk and chk[0]["ok"])
        else:
            from oakwonder import marketing_convert_v2v3 as MC
            for s, t in SKILLS:
                for n in (16, 26):
                    lbl = MC._clean_skill_label(s, n, t)
                    self.assertTrue(SL.is_complete(lbl) and len(lbl) <= n, lbl)

    def test_clipped_badge_fails_the_page_check(self):
        svg = PK.svg("<g class='skill-badge'>" + PK.T(600, 120, "Retell events in", 16) + "</g>", 4)
        chk = PC.layout_text_checks(4, svg, {"DIV": None, "KEYMAP": {}, "TOC": []}, {})
        self.assertTrue(any(c["check"] == PC.LABEL_CHECK and not c["ok"] for c in chk))


class WhatsIncluded(unittest.TestCase):
    def _toc(self, n, long=False):
        rows = []
        for i in range(n):
            title = "Fish Picture Graph: Count, Color, and Compare" if i % 2 else "A Sunny Story: Retell It in Order"
            skill = SKILLS[i % len(SKILLS)][0] if long else SKILLS[i % 5][0]
            rows.append((4 + i, title, skill, "math"))
        return rows

    def test_full_text_without_ellipsis(self):
        for n, long in ((6, False), (12, False), (12, True), (20, False), (20, True), (30, False)):
            toc = self._toc(n, long)
            last = 3 + n
            km = {p: last + 2 + i for i, (p, *_) in enumerate(toc)}
            svg = PK.svg(PK.toc_page("Spring Math and Literacy", last + 1 + n, toc, km, last, last + 1, True), 2)
            joined = " ".join(_texts(svg))
            self.assertNotIn("…", joined)
            self.assertNotIn("...", joined)
            self.assertEqual(PC.toc_problems(svg, toc), [], n)
            self.assertEqual(PC.collisions(svg), [], (n, long))
            self.assertEqual(PC.text_overflow(svg), [], (n, long))
            low = max(t["y"] for t in ANS.svg_texts(svg) if t["y"] < 1010)
            self.assertLess(low, 990, (n, long))

    def test_truncated_table_fails_the_page_check(self):
        toc = [(4, "A Sunny Story: Retell It in Order", "Retell events in sequence", "")]
        svg = PK.svg(PK.T(124, 200, "A Sunny Story: Retell It in Or…", 17, "start"), 2)
        chk = PC.layout_text_checks(2, svg, {"TOC": toc}, {})
        self.assertFalse(chk[0]["ok"])


class GradeValidBlueprints(unittest.TestCase):
    def test_allowed_types_match_the_curriculum_gate(self):
        for band in RB.BANDS:
            for t in RB.allowed_types(band):
                errs = CU.grade_errors({"grade": band, "activities": [{"type": t, "standard": RB.standard_for(t, band)}]})
                self.assertEqual(errs, [], (band, t))

    def test_prek_sequencing_uses_a_prek_skill(self):
        code = CU.infer_code({"type": "sequence_123", "standard": RB.standard_for("sequence_123", "prek")}, "prek")
        self.assertNotEqual(code, "comp.sequence_story")
        self.assertIn("prek", CU.grades_for(code))
        self.assertNotIn("prek", CU.grades_for("comp.sequence_story"))

    def test_off_grade_type_is_never_offered(self):
        with mock.patch.object(CU, "type_on_grade", side_effect=lambda t, g: t != "sequence_123"):
            self.assertNotIn("sequence_123", RB.allowed_types("prek"))
            bp = {"activities": [{"type": "sequence_123", "title": "Boat Story", "kind": "readiness"}]}
            BPL.fix_types(bp, "prek")
            self.assertNotEqual(bp["activities"][0]["type"], "sequence_123")

    def test_prek_plans_have_no_curriculum_errors(self):
        for term in ("shapes geometry preschool", "patterns measurement preschool",
                     "letter recognition tracing preschool", "counting number sense preschool",
                     "winter science preschool", "december writing activities preschool"):
            for bp in PL.skeletons(term, "PreK", 12):
                c = BPL._content(bp, term, "PreK", 12)
                self.assertEqual(CU.grade_errors(c), [], term)
                self.assertTrue(all(a["type"] in RB.allowed_types("prek", term) for a in bp["activities"]), term)

    def test_explicit_off_grade_code_is_corrected(self):
        c = {"grade": "PreK", "activities": [{"type": "sequence_123", "skill_code": "comp.sequence_story"}]}
        self.assertTrue(CU.grade_errors(c))
        self.assertTrue(CU.fix_skill_codes(c))
        self.assertEqual(CU.grade_errors(c), [])
        bp = {"name": "x", "activities": [{"type": "sequence_123", "title": "Boat First, Next, Last", "skill": "order",
                                           "kind": "readiness", "standard": "PK.RL.2", "why_this_level": "y",
                                           "skill_code": "comp.sequence_story"}]}
        self.assertTrue(any(e.startswith("curriculum") for e in BPL.validate(bp, "boats", "PreK", 1)))
        BPL.settle(bp, "boats", "PreK", 1)
        self.assertIn("prek", CU.grades_for(bp["activities"][0]["skill_code"]))


def _write(p: Path, d: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d))


class SlugAllocation(unittest.TestCase):
    def setUp(self):
        self.root = Path(_support.tmpdir("slug"))
        self.order = {"term": "ten frames math preschool", "grades": ["PreK"]}
        self.base = "ten-frames-math-preschool-prek"
        self.bpA = {"key": "A", "activities": [{"type": "pattern_ab"}, {"type": "maze"}]}
        self.bpB = {"key": "B", "activities": [{"type": "bigger_smaller"}, {"type": "maze"}]}

    def test_free_default_is_kept(self):
        al = SLG.allocate(self.root, self.order, "o1", self.bpA)
        self.assertEqual((al["slug"], al["allocated"]), (self.base, False))

    def test_existing_product_or_other_plan_moves_to_a_new_slug(self):
        _write(self.root / "products" / self.base / "content.json", {"order_id": "old"})
        _write(self.root / "build" / f"{self.base}-2" / "content.json", {"order_id": "other"})
        al = SLG.allocate(self.root, self.order, "o1", self.bpA)
        self.assertEqual(al["slug"], f"{self.base}-3")
        self.assertTrue(al["allocated"])
        held = dict(self.order, output_slug=al["slug"], slug_allocated=True)
        self.assertEqual(SLG.allocate(self.root, held, "o1", self.bpA)["slug"], al["slug"])
        self.assertFalse(SLG.is_rebuild(held))
        self.assertTrue(SLG.is_rebuild({"output_slug": "x-v2", "rebuild_of": "x"}))

    def test_same_order_with_a_different_blueprint_gets_a_new_slug(self):
        c = {"order_id": "o1", "activities": self.bpA["activities"]}
        _write(self.root / "build" / self.base / "content.json", c)
        _write(self.root / "products" / self.base / "content.json", c)
        self.assertEqual(SLG.allocate(self.root, self.order, "o1", self.bpA)["slug"], self.base)
        self.assertEqual(SLG.allocate(self.root, self.order, "o1", self.bpB)["slug"], f"{self.base}-2")

    def test_in_flight_order_reserves_its_slug(self):
        _write(self.root / "orders" / "o0.json", {"order_id": "o0", "build_slug": self.base})
        self.assertEqual(SLG.allocate(self.root, self.order, "o1")["slug"], f"{self.base}-2")
        _write(self.root / "orders" / "o0.done.json", {})
        self.assertEqual(SLG.allocate(self.root, self.order, "o1")["slug"], self.base)

    def test_delivery_never_overwrites_another_orders_product(self):
        _write(self.root / "products" / self.base / "content.json", {"order_id": "old"})
        self.assertTrue(SLG.delivery_conflict(self.root, self.base, {"order_id": "new"}))
        self.assertEqual(SLG.delivery_conflict(self.root, self.base, {"order_id": "old"}), "")

    def test_draft_moves_off_a_taken_slug_and_stamps_it(self):
        _write(self.root / "build" / self.base / "content.json", {"order_id": "old", "keep": True})
        _write(self.root / "orders" / "o1.json", dict(self.order, order_id="o1", activity_pages=1))
        seen = {}

        def fake_prompt(order, bp, ex):
            seen["slug"] = order.get("output_slug")
            raise RuntimeError("stop")
        with mock.patch.object(DR, "ORDER_DIR", self.root / "orders"), \
                mock.patch.object(DR, "BUILD_DIR", self.root / "build"), \
                mock.patch.object(DR, "_prompt", fake_prompt), mock.patch.object(DR, "_example", return_value=None), \
                mock.patch.object(DR, "_blueprint", return_value=""):
            with self.assertRaises(RuntimeError):
                DR.draft("o1", force=True)
        self.assertEqual(seen["slug"], f"{self.base}-2")
        saved = json.loads((self.root / "orders" / "o1.json").read_text())
        self.assertEqual(DR._slug_for(saved), f"{self.base}-2")
        self.assertTrue(json.loads((self.root / "build" / self.base / "content.json").read_text())["keep"])
        content, plan = DR._assemble(saved, "o1", f"{self.base}-2", {"content": {"slug": self.base, "activities": []}})
        self.assertEqual(content["slug"], f"{self.base}-2")
        self.assertEqual(plan["slug"], f"{self.base}-2")

    def test_control_center_passes_the_allocated_slug_through(self):
        import server
        from saas import workspaces as WS
        u = _support.make_user("slug-%d@example.com" % os.getpid(), "Slug Store")
        WS.ensure(u)
        proj = Path(WS.project_root(u))
        (proj / "HERMES_PLAYBOOK.md").write_text("# playbook\n") if not (proj / "HERMES_PLAYBOOK.md").exists() else None
        _write(proj / "products" / self.base / "content.json", {"order_id": "old"})
        o = {"id": "5a1e0001", "term": self.order["term"], "grades": ["PreK"], "pages": 12, "notes": "",
             "created": "2026-12-28T10:00:00", "chosen_blueprint": "A"}
        cfg = dict(server.hcfg())
        cfg.update({"build_runner": "hermes", "bin": sys.executable,
                    "args": ["chat", "--in", "{project}", "--query-file", "{prompt_file}"]})
        with mock.patch.object(server, "hcfg", return_value=cfg), \
                mock.patch.object(server.subprocess, "Popen", return_value=mock.Mock(pid=424243)):
            res = server.hermes_start(o, u)
        self.assertTrue(res["ok"], res)
        written = json.loads((proj / "orders" / "5a1e0001.json").read_text())
        self.assertEqual(written["output_slug"], f"{self.base}-2")
        self.assertTrue(written["slug_allocated"])
        self.assertNotIn("rebuild_of", written)
        prompt = (proj / "orders" / "5a1e0001.prompt.txt").read_text()
        self.assertIn(f"build/{self.base}-2", prompt)
        self.assertNotIn("If the order has output_slug, it is a rebuild", prompt)
        self.assertTrue(server.bp_required({"output_slug": "x-2", "slug_allocated": True, "created": "2026-12-28"}))
        self.assertFalse(server.bp_required({"output_slug": "x-v2", "rebuild_of": "x", "created": "2026-12-28"}))


if __name__ == "__main__":
    unittest.main()
