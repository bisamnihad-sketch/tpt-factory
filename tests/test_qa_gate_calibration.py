"""Calibration: a QA rule must not fire on pages the studio already ships.

text_overflow shipped without this guard and immediately blocked a real order (6af23a72):
it measured escaped SVG text, so the fixed "© Oak & Wonder Studio" bullet read 22px too wide
and page 3 of every 1st-grade packet failed an AUTO check. The rule was right; the ruler was
wrong. Any subjective-looking gate needs a baseline run over real, human-accepted pages.

This test renders activity pages from every local build that still has art and asserts the
structural checks come back clean. A new or retuned rule that trips the shipped catalog fails
here, in the suite, not in a customer's build.

Skips (never fails) on a machine with no build/ catalog.
"""
import glob
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import _support  # noqa: F401

from oakwonder import packet, pagecheck

ROOT = Path(os.environ.get("OAK_ROOT") or Path(__file__).resolve().parents[1])
MAX_PAGES = int(os.environ.get("OAK_CALIBRATION_PAGES", "60"))


class ShippedPagesStayClean(unittest.TestCase):
    def test_the_catalog_does_not_trip_the_structural_gates(self):
        rendered, offenders = 0, []
        tmp = tempfile.mkdtemp(prefix="calib-", dir=str(ROOT / "build") if (ROOT / "build").is_dir() else None)
        for prod in sorted(glob.glob(str(ROOT / "products" / "*")))[:40]:
            slug = os.path.basename(prod)
            content = os.path.join(prod, "content.json")
            art_dir = ROOT / "build" / slug / "art" / "clean"
            if not (os.path.exists(content) and art_dir.is_dir()):
                continue
            try:
                C = json.loads(Path(content).read_text(encoding="utf-8"))
            except Exception:
                continue
            art = packet.Art(art_dir)
            for a in C.get("activities") or []:
                if rendered >= MAX_PAGES:
                    break
                maker = packet.TYPES.get(a.get("type"))
                if not maker:
                    continue
                try:
                    fn = maker(art, a.get("params") or {}, Path(tmp)) if a.get("type") == "color_by_code" \
                        else maker(art, a.get("params") or {})
                    inner = fn(False)[0]
                except Exception:
                    continue                      # a content problem, not a gate problem
                svg = packet.svg(packet.hdr(a.get("title", ""), a.get("instr", "")) + inner, 99)
                rendered += 1
                bad = pagecheck.text_overflow(svg) + pagecheck.collisions(svg)
                if bad:
                    offenders.append(f"{slug}/{a.get('type')}: {bad[:2]}")
        if not rendered:
            self.skipTest("no local build catalog to calibrate against")
        self.assertEqual(offenders, [], "a shipped page trips a structural gate:\n" + "\n".join(offenders[:10]))


if __name__ == "__main__":
    unittest.main()
