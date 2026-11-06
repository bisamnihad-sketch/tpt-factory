"""A single asset must render end to end, and the PDF cover must sell the same page as the listing."""
import unittest

import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from oakwonder import marketing_coral as MC      # noqa: E402


def _fixture(tmp: Path):
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "hi").mkdir(exist_ok=True)
    pg = Image.new("RGB", (612, 792), (255, 255, 255))
    d = ImageDraw.Draw(pg)
    d.text((60, 60), "Trace the Numbers", fill=(0, 0, 0))
    for i in range(5):
        d.rectangle([60, 150 + i * 90, 550, 200 + i * 90], outline=(0, 0, 0), width=3)
    pg.save(tmp / "hi" / "p-04.png")
    scene = Image.new("RGB", (1200, 900), (183, 121, 59))
    ImageDraw.Draw(scene).rectangle([300, 80, 900, 820], fill=(250, 248, 244))
    scene.save(tmp / "scene.png")
    corners = [[(300, 80), (900, 80), (900, 820), (300, 820)]]
    return {"name": "cover", "title": "TEST KIT|ACTIVITIES", "sub": "NO PREP KINDERGARTEN PACKET",
            "scene": "scene.png", "pages": ["hi/p-04.png"], "corners": corners, "hand": False}


class BuildTest(unittest.TestCase):
    def test_one_asset_renders_and_records_its_brand(self):
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="build-")); out = tmp / "out"
        a = _fixture(tmp)
        MC.build(a, tmp, "KINDERGARTEN", 28, out)          # must not raise (a broken brand record stopped this)
        self.assertTrue((out / "cover.png").is_file())
        self.assertEqual(a["_hand"], "off")
        import shutil; shutil.rmtree(tmp, ignore_errors=True)

    def test_a_page_cannot_be_dropped_silently(self):
        """One sheet, two pages used to paste only the first and lose the second without a word."""
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="build-")); out = tmp / "out"
        a = _fixture(tmp)
        Image.new("RGB", (612, 792), "white").save(tmp / "hi" / "p-05.png")
        a["pages"] = ["hi/p-04.png", "hi/p-05.png"]
        with self.assertRaises(SystemExit) as e:
            MC.build(a, tmp, "KINDERGARTEN", 28, out)
        self.assertIn("dropped", str(e.exception))

    def test_pdf_cover_sells_the_page_the_listing_cover_shows(self):
        spec = {"assets": [{"name": "cover", "pages": ["hi/p-04.png"]},
                           {"name": "thumb-1", "title": "WHAT'S INCLUDED", "pages": ["hi/p-02.png", "hi/p-14.png"]},
                           {"name": "thumb-3", "title": "ANSWER KEYS", "pages": ["hi/p-15.png", "hi/p-28.png"]}]}
        cp = MC.cover_page_asset(spec, spec["assets"][0])
        self.assertEqual(cp["pages"], ["hi/p-04.png"], "the PDF cover drifted to a different page")
        self.assertNotEqual(cp["pages"], ["hi/p-02.png"], "the PDF cover repeated the contents page")
        spec["cover_page_pages"] = ["hi/p-12.png"]
        self.assertEqual(MC.cover_page_asset(spec, spec["assets"][0])["pages"], ["hi/p-12.png"])


if __name__ == "__main__":
    unittest.main()
