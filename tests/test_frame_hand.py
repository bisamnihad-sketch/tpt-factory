import sys, json, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from PIL import Image, ImageDraw
from oakwonder import marketing_coral as MC, art

class FrameHand(unittest.TestCase):
    def test_frame_check(self):
        self.assertEqual(MC.frame_check([[(10,10),(110,10),(110,110),(10,110)]], 200, 200), [0.0])
        self.assertGreater(MC.frame_check([[(150,10),(250,10),(250,110),(150,110)]], 200, 200)[0], 0.4)
        # band covers top 50px
        self.assertGreater(MC.frame_check([[(10,10),(110,10),(110,110),(10,110)]], 200, 200, (0,50,200,200))[0], 0.3)

    def test_two_sheets_stay_in_frame(self):
        sc = Image.new("RGB", (1600, 1200), (150, 100, 60)); d = ImageDraw.Draw(sc)
        qa = [(120,200),(720,220),(700,1000),(100,980)]; qb = [(860,180),(1480,200),(1470,990),(850,970)]
        d.polygon(qa, fill="white"); d.polygon(qb, fill="white")
        oh = 1600 - 120 - 410
        _, q2 = MC.photo_area(sc, [qa, qb], oh)
        self.assertTrue(all(v <= 0.02 for v in MC.frame_check(q2, MC.W, oh)), MC.frame_check(q2, MC.W, oh))

    def test_scene_template_hand(self):
        self.assertEqual(art.scene_template({"template": "desk_scene_coral_two"}, {"hand": True}), ("desk_scene_coral_hand_two", True))
        self.assertEqual(art.scene_template({"template": "desk_scene_single"}, {}), ("desk_scene_coral_hand_single", True))
        self.assertEqual(art.scene_template({"template": "desk_scene_coral_two"}, {"hand": False})[1], False)
        self.assertEqual(art.scene_template({"template": "desk_scene_coral_two", "hand": False}, {"hand": True})[1], False)
        p = art.prompt(art.scene_template({"template": "desk_scene_coral_single"}, {})[0], props="x", hand_side="left", pose="writing", mat="mint")
        self.assertIn("hand", p.lower())

    def test_hand_status_honest(self):
        with tempfile.TemporaryDirectory() as t:
            b = Path(t); (b/"scenes").mkdir()
            a = {"scene": "scenes/s.png"}
            self.assertEqual(MC.hand_status(b, a, True, True), "expected-unverified")   # no metadata: never claim on
            (b/"scenes/s.meta.json").write_text(json.dumps({"hand": False}))
            self.assertEqual(MC.hand_status(b, a, True, True), "expected-missing")      # mask hit pencils, scene has no hand
            (b/"scenes/s.meta.json").write_text(json.dumps({"hand": True}))
            self.assertEqual(MC.hand_status(b, a, True, True), "on")
            self.assertEqual(MC.hand_status(b, a, False, True), "off")

if __name__ == "__main__": unittest.main()
