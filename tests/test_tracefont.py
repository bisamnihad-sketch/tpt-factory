"""Tracing guides are one centerline, not the two edges of a stroked outline."""
import unittest

import _support  # noqa: F401
import numpy as np
from PIL import Image, ImageDraw

from oakwonder import tracefont as T


def _ink(ch):
    font, origin_y, origin_x, height, width = T._canvas()
    im = Image.new("L", (width, height), 255)
    ImageDraw.Draw(im).text((origin_x, origin_y), ch, font=font, fill=0, anchor="ls")
    return np.asarray(im) < 128, origin_y


class TraceCenterline(unittest.TestCase):
    def test_a_leg_is_one_line_not_two(self):
        ink, _ = _ink("A")
        sk = T._thin(ink)
        ys, xs = np.where(sk)
        mid = int(np.median(ys))
        runs, on = [], None
        for x, v in enumerate(sk[mid]):
            if v and on is None:
                on = x
            elif not v and on is not None:
                runs.append(x - on)
                on = None
        self.assertGreaterEqual(len(runs), 2)
        self.assertTrue(all(w <= 2 for w in runs), runs)

    def test_capitals_are_not_clipped(self):
        _, paths = T._glyph("O")
        ys = []
        for d in paths:
            nums = d.replace("M", " ").replace("L", " ").split()
            ys += [float(nums[i + 1]) for i in range(0, len(nums), 2)]
        self.assertLess(min(ys), -0.55, "top of O was clipped")
        self.assertGreater(max(ys), -0.15, "bottom of O is missing")

    def test_i_keeps_its_dot(self):
        _, paths = T._glyph("i")
        tops, bots = [], []
        for d in paths:
            nums = d.replace("M", " ").replace("L", " ").split()
            ys = [float(nums[i + 1]) for i in range(0, len(nums), 2)]
            tops.append(min(ys))
            bots.append(max(ys))
        self.assertLess(min(tops), -0.55)
        self.assertGreater(max(bots), -0.08)
