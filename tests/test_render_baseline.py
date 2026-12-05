"""Stage 0 regression net: a no-look brand must render exactly like today.

The goldens are generated on first run and compared on every later run.
"""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock

import _support

from oakwonder import brand_profile as BP
from oakwonder import common
from oakwonder import packet

CONTENT = os.path.join(_support.FIXTURES, "content.json")


def _stub_pdf(html, pdf):
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(b"%PDF-fixture")
    return pdf


def _normalise(text: str, out_dir: str) -> str:
    text = text.replace(str(common.ROOT), "<ROOT>")
    text = text.replace(os.path.abspath(out_dir), "<OUT>")
    return text


def _mask_draft_cover(html: str) -> str:
    """Replace page 1 (the draft placeholder) with a fixed marker before comparing.

    Page 1 in a draft render is a throwaway: marketing draws the real cover and the step
    7.6 swap_page1 splice replaces it wholesale, so its markup is free to change whenever
    the stub is improved (it was re-wrapped to stop a long title running off the page).
    Comparing its bytes against a golden made every one of those improvements look like a
    regression in pages 2..N, which are the pages that actually ship. Page 1 has its own
    coverage in test_build_regressions.CoverPlaceholderAndSplice.
    """
    head, _, rest = html.partition("<body>")
    pages = rest.split("<svg ")
    if len(pages) < 2:
        return html
    return head + "<body><svg [draft page 1]/>" + "".join("<svg " + p for p in pages[2:])


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _golden(name, produced):
    path = os.path.join(_support.GOLDEN, name)
    os.makedirs(_support.GOLDEN, exist_ok=True)
    if not os.path.isfile(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(produced)
        return produced
    return _read(path)


class RenderBaseline(unittest.TestCase):
    def test_packet_matches_golden(self):
        out = _support.tmpdir("packet")
        with mock.patch.object(packet, "html_to_pdf", _stub_pdf):
            meta = packet.build(Path(CONTENT), Path(out), gate=False)
        self.assertEqual(meta["NP"], 8)
        self.assertEqual(meta["activities"], 3)
        self.assertEqual(meta["KEYMAP"], {6: 8})
        self.assertEqual(meta["DIV"], 7)
        raw = _read(os.path.join(out, "packet.html"))
        self.assertEqual(raw.count("ANSWER KEY"), 1)

        html = _normalise(_read(os.path.join(out, "packet.html")), out)
        html = _mask_draft_cover(html)
        self.assertEqual(html, _golden("packet.html", html), "packet.html drifted from the baseline")

        meta_json = _normalise(_read(os.path.join(out, "meta.json")), out)
        self.assertEqual(meta_json, _golden("meta.json", meta_json), "meta.json drifted from the baseline")

    def test_brand_without_look_is_defaults(self):
        produced = json.dumps(BP.normalise({}), indent=1, sort_keys=True)
        self.assertEqual(produced, _golden("brand_default.json", produced),
                         "brand_profile.normalise({}) drifted from the baseline")
        self.assertNotIn("look", BP.normalise({}))
        self.assertNotIn("references", BP.normalise({}))


if __name__ == "__main__":
    unittest.main()
