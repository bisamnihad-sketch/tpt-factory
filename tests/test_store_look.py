"""Store-look extraction must be DETERMINISTIC and must not invent colours.

Vision (Gemini) returned a different palette for the identical input on two consecutive
calls — black/yellow once, grey/green the next — which makes a "clone this store" feature
unusable. The pixel path is the authority; these tests pin the behaviour that matters.
"""
import glob
import unittest

import _support  # noqa: F401  (puts tools/ on sys.path)
from oakwonder import recipe as R

REFS = sorted(glob.glob('/opt/tpt/workspaces/4768052658ce48c1bb4d6e6fc328be8b/brand/reference/*.png'))


class Deterministic(unittest.TestCase):
    def test_measurement_is_stable_across_runs(self):
        # A clone the operator cannot reproduce is worse than no clone: the same
        # thumbnails must yield the same design every time.
        if not REFS:
            self.skipTest('no reference thumbnails')
        a = R.measure(REFS)['layout']
        b = R.measure(REFS)['layout']
        self.assertEqual(a['colors'], b['colors'])
        for k in ('header', 'strip', 'footer', 'content'):
            self.assertAlmostEqual(a[k], b[k], places=3)


class NoInventedColours(unittest.TestCase):
    def test_synthesised_accent_is_flagged(self):
        # _derive_accent makes up a harmonious hue when a source has no strip. That is
        # fine for a fallback, but it must be MARKED, because a vote that counts invented
        # colours let a made-up green outvote the store's real badge yellow.
        if not REFS:
            self.skipTest('no reference thumbnails')
        for p in REFS:
            lay, _ = R.measure_one(p)
            c = lay['colors']
            self.assertIn('accent_measured', c)
            self.assertIsInstance(c['accent_measured'], bool)


class PageIsNotArtwork(unittest.TestCase):
    def test_background_is_the_page_not_the_collage(self):
        # Full-bleed collage covers bleed artwork into the content margins; measuring the
        # page there returned cream for a plainly white cover. These references all have
        # a white page, so every measured background must be near-white.
        if not REFS:
            self.skipTest('no reference thumbnails')
        for p in REFS:
            lay, _ = R.measure_one(p)
            bg = R._hex2rgb(lay['colors']['background'])
            self.assertGreater(min(bg), 200, '%s background %s is not a page colour' % (p, bg))


class AggregateIsCoherent(unittest.TestCase):
    def test_bands_and_content_fill_the_canvas(self):
        # Per-key medians can fail to sum to 1.0 and leave a dead band; content is the
        # residual by definition.
        if not REFS:
            self.skipTest('no reference thumbnails')
        lay = R.measure(REFS)['layout']
        total = lay['header'] + lay['strip'] + lay['footer'] + lay['content']
        self.assertAlmostEqual(total, 1.0, places=2)

    def test_primary_is_not_the_page_colour(self):
        # A primary equal to the page means an invisible brand.
        if not REFS:
            self.skipTest('no reference thumbnails')
        lay = R.measure(REFS)['layout']
        c = lay['colors']
        d = sum(abs(a - b) for a, b in zip(R._hex2rgb(c['primary']), R._hex2rgb(c['background'])))
        self.assertGreater(d, 60, 'primary %s matches background %s' % (c['primary'], c['background']))


if __name__ == '__main__':
    unittest.main()
