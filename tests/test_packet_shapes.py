"""Content shapes the packet renderer must accept.

Build bf1f5fa3 died at packet assembly with
    AttributeError: 'str' object has no attribute 'get'
because trace_sentences carried ["I see a door.", ...] instead of [{sentence: ...}].
A flat list of strings is a legitimate authored shape and must render.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import packet as PK      # noqa: E402


class DummyArt:
    def img(self, x, y, w, h, name):
        return ""


class TraceSentencesShapeTest(unittest.TestCase):
    def _render(self, params):
        fn = PK.act_trace_sentences(DummyArt(), params)
        body, key = fn(0)
        return body, key

    def test_flat_strings_render(self):
        body, key = self._render({"sentences": ["I see a door.", "It is a door."], "art": "door"})
        self.assertIn("I see a door.", key)
        self.assertIn("It is a door.", key)

    def test_flat_items_render(self):
        body, key = self._render({"items": ["I see a roof."]})
        self.assertIn("I see a roof.", key)

    def test_dict_sentences_still_render(self):
        body, key = self._render({"sentences": [{"sentence": "I see a hen.", "art": "hen"}]})
        self.assertIn("I see a hen.", key)

    def test_copy_variant_accepts_strings(self):
        body, key = self._render({"sentences": ["We see a house."], "copy": True})
        self.assertIn("We see a house.", key)


if __name__ == "__main__":
    unittest.main()
