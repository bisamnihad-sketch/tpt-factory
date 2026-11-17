"""Re-running autobuild after a small fix must not redo work whose inputs did not change."""
import json, tempfile, unittest
from pathlib import Path

import _support  # noqa: F401

from oakwonder import autobuild as AB, grade as G


def _content():
    return {"title": "T", "grade": "PreK", "slug": "t", "activities": [
        {"type": "color_by_code", "title": "Color", "skill": "numerals 1-3", "standard": "PK.CC.1",
         "why_this_level": "three numerals", "instr": "Color by number.",
         "params": {"art": "turkey", "code": {"1": ["brown", "#7A4A2A"], "2": ["orange", "#F28C28"]},
                    "regions": [[0.5, 0.5, "1"], [0.4, 0.9, "2"]]}}]}


class GradeStaleness(unittest.TestCase):
    def _build(self):
        b = Path(tempfile.mkdtemp(prefix="rerun-"))
        (b / "content.json").write_text(json.dumps(_content()))
        c, m = G._inputs(b)
        (b / "qa").mkdir()
        (b / "qa/grade.json").write_text(json.dumps({
            "label_ok": True, "activities": [{"i": 1, "verdict": "keep"}],
            "content_sha": G._sha(b / "content.json"),
            "prompt_sha": G._prompt_sha(G.build_prompt(c, m))}))
        return b

    def _edit(self, b, fn):
        c = json.loads((b / "content.json").read_text()); fn(c["activities"][0])
        (b / "content.json").write_text(json.dumps(c))

    def test_an_edit_the_reviewer_never_sees_keeps_the_review(self):
        b = self._build()
        self._edit(b, lambda a: a["params"]["regions"][1].__setitem__(1, 0.95))   # label moved onto the toes
        self.assertFalse(G.load(b)["stale"])

    def test_an_edit_the_reviewer_sees_needs_a_new_review(self):
        b = self._build()
        self._edit(b, lambda a: a.__setitem__("instr", "Color each part by its number."))
        self.assertTrue(G.load(b)["stale"])

    def test_a_review_without_prompt_sha_is_judged_by_content(self):
        b = self._build()
        rep = json.loads((b / "qa/grade.json").read_text()); rep.pop("prompt_sha")
        (b / "qa/grade.json").write_text(json.dumps(rep))
        self.assertFalse(G.load(b)["stale"])
        self._edit(b, lambda a: a["params"]["regions"][1].__setitem__(1, 0.95))
        self.assertTrue(G.load(b)["stale"])


class MarketingReuse(unittest.TestCase):
    def _build(self):
        b = Path(tempfile.mkdtemp(prefix="mkt-"))
        (b / "hi").mkdir(); (b / "hi/p-04.png").write_bytes(b"page")
        (b / "scene.png").write_bytes(b"desk")
        spec = {"assets": [{"name": "cover", "pages": ["hi/p-04.png"], "scene": "scene.png"}]}
        (b / "marketing").mkdir()
        for n in ("cover.png", "cover-820.png", "cover-page.png", "_coral.json", "_qa.json"):
            (b / "marketing" / n).write_bytes(b"x")
        return b, spec

    def test_same_inputs_keep_the_render(self):
        b, spec = self._build(); fp = AB._marketing_inputs(b, spec)
        (b / "marketing/_render_inputs.json").write_text(json.dumps({"sha": fp}))
        self.assertTrue(AB._marketing_current(b, spec, AB._marketing_inputs(b, spec)))

    def test_a_changed_page_forces_a_render(self):
        b, spec = self._build(); fp = AB._marketing_inputs(b, spec)
        (b / "marketing/_render_inputs.json").write_text(json.dumps({"sha": fp}))
        (b / "hi/p-04.png").write_bytes(b"page v2")
        self.assertFalse(AB._marketing_current(b, spec, AB._marketing_inputs(b, spec)))

    def test_a_missing_image_forces_a_render(self):
        b, spec = self._build(); fp = AB._marketing_inputs(b, spec)
        (b / "marketing/_render_inputs.json").write_text(json.dumps({"sha": fp}))
        (b / "marketing/cover-820.png").unlink()
        self.assertFalse(AB._marketing_current(b, spec, fp))

    def test_no_record_means_render(self):
        b, spec = self._build()
        self.assertFalse(AB._marketing_current(b, spec, AB._marketing_inputs(b, spec)))


if __name__ == "__main__":
    unittest.main()
